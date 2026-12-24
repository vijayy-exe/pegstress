"""A pure numpy implementation of exactly the model in the C++ core.

This exists for two reasons. It cross checks the core: the two are run on the
same parameters and their distributions must agree within Monte Carlo error. And
it gives the benchmark something honest to quote a speedup against.

It is written to be read, not to be fast. Where the core and this file differ in
structure the core is the one that was changed to match, and any behaviour
change in the core must be mirrored here in the same commit.

The two do not produce identical paths. They use different generators, so they
agree in distribution, not path by path.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EPS = 1e-6


@dataclass
class RefBucket:
    name: str
    notional: float
    haircut: float
    lag_days: int
    impact_k: float
    reflexive: float = 0.0
    at_risk: bool = False


@dataclass
class RefConfig:
    circulation: float
    redemption_window_days: float
    horizon_days: float
    step_days: float
    arrival_model: str  # "poisson", "hawkes" or "schedule"
    baseline_intensity: float
    excitation: float
    decay: float
    front_load: float
    schedule_amounts: tuple[float, ...]
    size_mu: float
    size_sigma: float
    buckets: list[RefBucket]
    impact: str  # "sqrt" or "linear"
    seed: int
    paths: int
    size_empirical: tuple[float, ...] = ()
    driver: str = "coverage_book"  # coverage_book or peg_deviation
    lag_days: float = 0.0
    coverage_sensitivity: float = 0.0
    reference_coverage: float = 0.0
    depletion: float = 0.0
    direct_share: float = 1.0
    market_required_return_pa: float = 0.0
    market_writedown: float = 0.0
    market_fear_premium: float = 0.0
    depeg_threshold: float = 0.99
    market_doubt_until_day: float = 0.0
    business_days: bool = False
    start_weekday: int = 0
    holidays: tuple[int, ...] = ()
    impact_half_life_days: float = 0.0


def from_core(cfg, paths: int | None = None) -> RefConfig:
    """Build a reference configuration from a core SimConfig, so a test cannot
    accidentally compare two different scenarios."""
    from pegstress import _core as core

    return RefConfig(
        circulation=cfg.circulation,
        redemption_window_days=cfg.redemption_window_days,
        horizon_days=cfg.horizon_days,
        step_days=cfg.step_days,
        arrival_model=(
            "hawkes"
            if cfg.arrival_model == core.ArrivalModel.Hawkes
            else "schedule"
            if cfg.arrival_model == core.ArrivalModel.Schedule
            else "poisson"
        ),
        baseline_intensity=cfg.arrivals.baseline_intensity,
        excitation=cfg.arrivals.excitation,
        decay=cfg.arrivals.decay,
        front_load=cfg.arrivals.front_load,
        schedule_amounts=tuple(cfg.arrivals.schedule_amounts),
        size_mu=cfg.size.mu,
        size_sigma=cfg.size.sigma,
        size_empirical=tuple(cfg.size.empirical),
        buckets=[
            RefBucket(
                b.name, b.notional, b.haircut, b.lag_days, b.impact_k, b.reflexive, b.at_risk
            )
            for b in cfg.buckets
        ],
        impact="linear" if cfg.impact == core.ImpactModel.Linear else "sqrt",
        impact_half_life_days=cfg.impact_half_life_days,
        seed=cfg.seed,
        paths=paths if paths is not None else cfg.paths,
        driver=(
            "peg_deviation"
            if cfg.feedback.driver == core.FeedbackDriver.PegDeviation
            else "market_price"
            if cfg.feedback.driver == core.FeedbackDriver.MarketPrice
            else "coverage_book"
        ),
        lag_days=cfg.feedback.lag_days,
        coverage_sensitivity=cfg.feedback.coverage_sensitivity,
        reference_coverage=cfg.feedback.reference_coverage,
        depletion=cfg.feedback.depletion,
        direct_share=cfg.holders.direct_share,
        market_required_return_pa=cfg.market.required_return_pa,
        market_writedown=cfg.market.writedown,
        market_fear_premium=cfg.market.fear_premium,
        depeg_threshold=cfg.depeg_threshold,
        market_doubt_until_day=cfg.market.doubt_until_day,
        business_days=cfg.calendar.business_days,
        start_weekday=cfg.calendar.start_weekday,
        holidays=tuple(cfg.calendar.holidays),
    )


class _Stream:
    """The reference arrival process, lazy for the same reason the core's is.

    An intensity that responds to par coverage cannot be generated before the
    path runs, because coverage depends on payments that have not happened. So
    arrivals come out one advance at a time, with the multiplier that holds over
    that advance supplied by the caller.

    This mirrors `ArrivalStream` in `core/src/arrivals.cpp` step for step. It
    does not mirror it draw for draw: this draws from numpy's generator and the
    core draws from its own, so the two agree in distribution and are compared
    statistically in `tests/test_reference_agreement.py`.
    """

    def __init__(self, cfg: RefConfig, rng: np.random.Generator) -> None:
        self.cfg = cfg
        self.rng = rng
        self.feedback_on = cfg.coverage_sensitivity > 0.0 or cfg.depletion > 0.0
        # The coverage multiplier tops out at one plus the sensitivity. Depletion
        # only ever reduces intensity, so it does not raise the ceiling.
        self.max_multiplier = 1.0 + max(0.0, cfg.coverage_sensitivity)
        self.thin = self.feedback_on or cfg.arrival_model == "hawkes"
        self.t = 0.0
        self.excitation = 0.0
        self.pending = False
        self.pending_bound = 0.0
        self.done = False
        # Schedule only: per day shares, the total they divide, and how far
        # through the horizon the stream has walked.
        self.shares: list[float] = []
        self.total = 0.0
        self.day = 0

    def _draw_size(self) -> float:
        if self.cfg.size_empirical:
            table = np.asarray(self.cfg.size_empirical, dtype=float)
            return float(table[self.rng.integers(0, table.size)])
        return float(self.rng.lognormal(self.cfg.size_mu, self.cfg.size_sigma))

    def _mean_size(self) -> float:
        if self.cfg.size_empirical:
            return sum(self.cfg.size_empirical) / len(self.cfg.size_empirical)
        return math.exp(self.cfg.size_mu + 0.5 * self.cfg.size_sigma**2)

    def advance(self, until: float, multiplier: float) -> list[tuple[float, float]]:
        cfg = self.cfg
        if cfg.arrival_model == "schedule":
            # Deterministic, so no draw is taken. Mirrors ArrivalStream.
            days = math.ceil(cfg.horizon_days - 1e-12)
            if days <= 0:
                self.done = True
                return []
            if not self.shares:
                if cfg.schedule_amounts:
                    amounts = [
                        max(0.0, cfg.schedule_amounts[d]) if d < len(cfg.schedule_amounts) else 0.0
                        for d in range(days)
                    ]
                    self.total = sum(amounts)
                    self.shares = (
                        [a / self.total for a in amounts] if self.total > 0 else amounts
                    )
                else:
                    decay = 1.0 - min(0.95, max(0.0, cfg.front_load))
                    weights = [decay**d for d in range(days)]
                    total_weight = sum(weights)
                    self.shares = [w / total_weight for w in weights]
                    self.total = cfg.baseline_intensity * cfg.horizon_days * self._mean_size()
            out: list[tuple[float, float]] = []
            while self.day < days:
                when = self.day + 0.5
                if when > until:
                    return out
                amount = self.total * self.shares[self.day] * multiplier
                # A day with nothing redeemed is not an arrival. Mirrors the core.
                if amount > 0.0:
                    out.append((when, amount))
                self.day += 1
            self.done = True
            return out

        mu = cfg.baseline_intensity
        alpha = cfg.excitation if cfg.arrival_model == "hawkes" else 0.0
        beta = cfg.decay
        out: list[tuple[float, float]] = []

        while not self.done:
            if not self.pending:
                bound = (mu + self.excitation) * self.max_multiplier if self.thin else mu
                if bound <= 1e-12:
                    self.done = True
                    return out
                wait = float(self.rng.exponential(1.0 / bound))
                candidate = self.t + wait
                if candidate >= cfg.horizon_days:
                    self.done = True
                    return out
                self.excitation *= math.exp(-beta * wait)
                self.t = candidate
                self.pending_bound = bound
                self.pending = True

            if self.t > until:
                return out  # a later advance owns it, under a multiplier not yet known

            if not self.thin:
                out.append((self.t, self._draw_size()))
                self.pending = False
                continue

            intensity = (mu + self.excitation) * multiplier
            if float(self.rng.random()) * self.pending_bound <= intensity:
                out.append((self.t, self._draw_size()))
                self.excitation += alpha
            self.pending = False
        return out


def _haircut_for(bucket: RefBucket, stress: float) -> float:
    """The haircut at the current stress level, mirroring Waterfall::haircut_for.

    Capped just below one, because at one the bucket raises nothing and the
    turning point below would divide by a zero headroom.
    """
    return min(0.999999, bucket.haircut + bucket.reflexive * stress)


def _proceeds(
    cfg: RefConfig, bucket: RefBucket, face: float, stress: float = 0.0, pressure: float = 0.0
) -> float:
    """The whole sale is priced at the impact of recent pressure plus its own size."""
    if face <= 0.0 or bucket.notional <= 0.0:
        return 0.0
    fraction = pressure + face / bucket.notional
    impact = (
        bucket.impact_k * math.sqrt(fraction)
        if cfg.impact == "sqrt"
        else bucket.impact_k * fraction
    )
    unit = 1.0 - _haircut_for(bucket, stress) - impact
    return face * unit if unit > 0.0 else 0.0


def _max_useful_face(
    cfg: RefConfig, bucket: RefBucket, remaining: float, stress: float = 0.0,
    pressure: float = 0.0,
) -> float:
    """Past this face, selling more raises less. Found here by golden section search
    on the proceeds, not by the closed form the core uses, so the two are
    independent."""
    if bucket.impact_k <= 0.0:
        return remaining
    if pressure <= 0.0:
        headroom = 1.0 - _haircut_for(bucket, stress)
        if cfg.impact == "sqrt":
            turning = bucket.notional * (2.0 * headroom / (3.0 * bucket.impact_k)) ** 2
        else:
            turning = bucket.notional * headroom / (2.0 * bucket.impact_k)
        return min(remaining, turning)
    lo, hi = 0.0, bucket.notional * 4.0
    g = (math.sqrt(5.0) - 1.0) / 2.0
    for _ in range(200):
        a = hi - g * (hi - lo)
        b = lo + g * (hi - lo)
        if _proceeds(cfg, bucket, a, stress, pressure) < _proceeds(cfg, bucket, b, stress, pressure):
            lo = a
        else:
            hi = b
    return min(remaining, 0.5 * (lo + hi))


def _size_sale(
    cfg: RefConfig, bucket: RefBucket, remaining: float, target: float, stress: float = 0.0,
    pressure: float = 0.0,
):
    cap = _max_useful_face(cfg, bucket, remaining, stress, pressure)
    if cap <= EPS or target <= 0.0:
        return 0.0, 0.0
    cap_proceeds = _proceeds(cfg, bucket, cap, stress, pressure)
    if cap_proceeds <= target:
        return cap, cap_proceeds
    lo, hi = 0.0, cap
    tolerance = 1e-12 * max(target, 1.0)
    for _ in range(80):
        if hi - lo <= tolerance:
            break
        mid = 0.5 * (lo + hi)
        if _proceeds(cfg, bucket, mid, stress, pressure) < target:
            lo = mid
        else:
            hi = mid
    return hi, _proceeds(cfg, bucket, hi, stress, pressure)


def _is_open(cfg: RefConfig, day: int) -> bool:
    if not cfg.business_days:
        return True
    return (cfg.start_weekday + day - 1) % 7 < 5 and day not in cfg.holidays


def _days_after(cfg: RefConfig, day: float, count: float) -> float:
    """`count` days after `day`, counting open days only when the calendar is on."""
    if not cfg.business_days:
        return day + count
    reached = math.ceil(day - EPS)
    left = round(count)
    while left > 0:
        reached += 1
        if _is_open(cfg, reached):
            left -= 1
    return float(reached)


def run_path(cfg: RefConfig, path_index: int) -> dict:
    rng = np.random.default_rng([cfg.seed, path_index])
    stream = _Stream(cfg, rng)

    remaining = [b.notional for b in cfg.buckets]
    impact_pressure = [0.0 for _ in cfg.buckets]  # recent share sold, see impact_half_life_days
    pending: list[tuple[float, float]] = []  # amount, settles at
    cash = 0.0
    liquidation_cost = 0.0

    queue: list[list[float]] = []  # deadline, outstanding
    total_demand = 0.0
    total_paid = 0.0
    peak_unmet = 0.0
    admitted = 0.0
    breached = False
    breach_time = float("nan")
    arrivals_admitted = 0
    arrivals_seen = 0
    peak_multiplier = 1.0
    min_market_price = 1.0
    days_below_peg = 0.0
    peak_overdue = 0.0
    # Carried between steps, as Waterfall holds it in the core: the market price
    # at the start of a step is read with the stress set at the end of the last.
    stress = 0.0
    pressure_history: list[float] = []
    lag_steps = max(0, int(math.floor(cfg.lag_days / cfg.step_days + 1e-9)))

    redeemable = cfg.circulation * cfg.direct_share
    opening_coverage = (
        sum(b.notional for b in cfg.buckets) / cfg.circulation if cfg.circulation > EPS else 1.0
    )
    # What the whole book would fetch if dumped at once. This sits below par
    # from the first step purely because of price impact, so it is a reference
    # to measure deterioration against, not a level to compare with par. The
    # core does the same and says why.
    opening_realisable = (
        sum(
            _proceeds(cfg, b, min(b.notional, _max_useful_face(cfg, b, b.notional)))
            for b in cfg.buckets
        )
        / cfg.circulation
        if cfg.circulation > EPS
        else 1.0
    )
    reference_coverage = (
        cfg.reference_coverage if cfg.reference_coverage > 0.0 else opening_coverage
    )
    reference_realisable = (
        cfg.reference_coverage if cfg.reference_coverage > 0.0 else opening_realisable
    )

    run_to = _days_after(cfg, cfg.horizon_days, cfg.redemption_window_days)
    steps = math.ceil(run_to / cfg.step_days - EPS)

    for step in range(steps):
        now = min((step + 1) * cfg.step_days, run_to)
        is_open = _is_open(cfg, round(now))
        # Impact fades every simulated day, open or not, as in the core.
        if step > 0 and cfg.impact_half_life_days > 0.0:
            keep = 0.5 ** (cfg.step_days / cfg.impact_half_life_days)
            impact_pressure = [p * keep for p in impact_pressure]

        still_pending = []
        for amount, settles_at in pending:
            if settles_at <= now + EPS:
                cash += amount
            else:
                still_pending.append((amount, settles_at))
        pending = still_pending

        # Pressure read from the issuer at the start of the step, before this
        # step's arrivals, and held constant across it. Same convention as the
        # core, and the reason thinning stays valid.
        # The secondary market price, as a holder who cannot redeem directly
        # would see it. Before this step's arrivals, so a holder acts on what was
        # quoted. Mirrors the core.
        in_flight_now = sum(amount for amount, _ in pending)
        market_price = 1.0
        liabilities_for_price = cfg.circulation - total_paid
        if liabilities_for_price > EPS:
            # Book value with the market's doubt applied, matching
            # Waterfall::assets_at_market_value. Not forced sale value: a holder
            # redeeming a modest amount is paid par.
            doubted = (
                cfg.market_doubt_until_day <= 0.0 or now <= cfg.market_doubt_until_day + EPS
            )
            keep = 1.0 - (min(1.0, max(0.0, cfg.market_writedown)) if doubted else 0.0)
            realisable = cash + in_flight_now
            for i, b in enumerate(cfg.buckets):
                realisable += remaining[i] * keep if b.at_risk else remaining[i]
            recovery = realisable / liabilities_for_price
            market_price = min(1.0, recovery)
            waiting = (
                cfg.redemption_window_days
                if not queue
                else max(0.0, queue[0][0] - now)
            )
            if cfg.market_required_return_pa > 0.0:
                market_price /= 1.0 + cfg.market_required_return_pa * waiting / 365.0
            # The tolerance matters; see the note in the core. Paying at par
            # leaves recovery at one minus a rounding error, not at one.
            if cfg.market_fear_premium > 0.0 and (queue or recovery < 1.0 - 1e-9):
                market_price -= cfg.market_fear_premium
            market_price = min(1.0, max(0.0, market_price))
        min_market_price = min(min_market_price, market_price)
        if market_price < cfg.depeg_threshold:
            days_below_peg += cfg.step_days

        # Stress on the asset side, from par coverage at book. Book value on
        # purpose: liquidation value already depends on the haircut, so driving
        # stress from it would make the haircut depend on itself. Mirrors the
        # core.
        in_flight = sum(amount for amount, _ in pending)
        stress = 0.0
        if reference_coverage > EPS:
            liabilities_for_stress = cfg.circulation - total_paid
            coverage_now = (
                (cash + in_flight + sum(remaining)) / liabilities_for_stress
                if liabilities_for_stress > EPS
                else reference_coverage
            )
            stress = min(1.0, max(0.0, 1.0 - coverage_now / reference_coverage))

        multiplier = 1.0
        if cfg.coverage_sensitivity > 0.0:
            liabilities_now = cfg.circulation - total_paid
            pressure = 0.0
            if cfg.driver == "peg_deviation":
                if reference_realisable > EPS:
                    # Liquidation value, matching
                    # Waterfall::assets_at_liquidation_value.
                    realisable_assets = (
                        cash
                        + in_flight
                        + sum(
                            _proceeds(
                                cfg,
                                b,
                                min(
                                    remaining[i],
                                    _max_useful_face(cfg, b, remaining[i], stress, impact_pressure[i]),
                                ),
                                stress,
                                impact_pressure[i],
                            )
                            for i, b in enumerate(cfg.buckets)
                        )
                    )
                    realisable = (
                        realisable_assets / liabilities_now
                        if liabilities_now > EPS
                        else reference_realisable
                    )
                    deviation = max(0.0, 1.0 - min(1.0, realisable / reference_realisable))
                    pressure = deviation * deviation
            elif cfg.driver == "market_price":
                pressure = max(0.0, 1.0 - market_price)
            elif reference_coverage > EPS:
                # Book value, matching Waterfall::assets_at_book: cash, proceeds
                # sold but not yet settled, and unsold face value. No haircut is
                # taken here, because nothing has been sold yet.
                assets_now = cash + in_flight + sum(remaining)
                coverage = assets_now / liabilities_now if liabilities_now > EPS else 1.0
                pressure = max(0.0, 1.0 - coverage / reference_coverage)
            # Recorded every step so a lagged reading has a history to look
            # back through. Only reached when feedback is on, which is the only
            # time the history is read. Mirrors the core.
            pressure_history.append(min(1.0, pressure))
            index = (
                len(pressure_history) - 1 - lag_steps
                if len(pressure_history) > lag_steps
                else 0
            )
            multiplier *= 1.0 + cfg.coverage_sensitivity * pressure_history[index]
        if cfg.depletion > 0.0 and redeemable > EPS:
            share_left = max(0.0, (redeemable - admitted) / redeemable)
            multiplier *= 1.0 - cfg.depletion * (1.0 - share_left)
        peak_multiplier = max(peak_multiplier, multiplier)

        for arrived_at, raw_size in stream.advance(now + EPS, multiplier):
            arrivals_seen += 1
            size = min(float(raw_size), redeemable - admitted)
            if size <= EPS:
                continue
            admitted += size
            total_demand += size
            arrivals_admitted += 1
            queue.append([_days_after(cfg, float(arrived_at), cfg.redemption_window_days), size])

        demand = sum(item[1] for item in queue)

        # Proceeds already in flight count, or the same amount is sold again every
        # day until the first sale settles.
        covered = cash + sum(amount for amount, _ in pending)
        if is_open and demand > covered + EPS:
            want = demand - covered
            sold = [False for _ in cfg.buckets]  # each asset once a raise, as in the core
            while want > EPS:
                best = None
                best_cost = float("inf")
                best_sale = (0.0, 0.0)
                for i, bucket in enumerate(cfg.buckets):
                    if remaining[i] <= EPS or sold[i]:
                        continue
                    face, proceeds = _size_sale(
                        cfg, bucket, remaining[i], want, stress, impact_pressure[i]
                    )
                    if proceeds <= EPS:
                        continue
                    unit_cost = (face - proceeds) / face
                    shorter_lag = (
                        best is not None
                        and abs(unit_cost - best_cost) <= 1e-12
                        and bucket.lag_days < cfg.buckets[best].lag_days
                    )
                    if unit_cost < best_cost - 1e-12 or shorter_lag:
                        best, best_cost, best_sale = i, unit_cost, (face, proceeds)
                if best is None:
                    break
                sold[best] = True
                face, proceeds = best_sale
                # Pressure builds within one raise even with no memory between
                # days, as in Waterfall::raise.
                if cfg.buckets[best].notional > 0.0:
                    impact_pressure[best] += face / cfg.buckets[best].notional
                remaining[best] -= face
                if remaining[best] < EPS:
                    remaining[best] = 0.0
                liquidation_cost += face - proceeds
                want -= proceeds
                if cfg.buckets[best].lag_days == 0:
                    cash += proceeds
                else:
                    pending.append((proceeds, _days_after(cfg, now, cfg.buckets[best].lag_days)))
            if cfg.impact_half_life_days <= 0.0:
                impact_pressure = [0.0 for _ in cfg.buckets]

        payable = min(demand, cash) if is_open else 0.0
        if payable > EPS:
            cash -= payable
            total_paid += payable
            left = payable
            while left > EPS and queue:
                take = min(left, queue[0][1])
                queue[0][1] -= take
                left -= take
                if queue[0][1] <= EPS:
                    queue.pop(0)

        unmet = sum(item[1] for item in queue)
        peak_unmet = max(peak_unmet, unmet)

        # A millionth of a dollar left by rounding is not a missed deadline.
        dust = 1e-9 * cfg.circulation
        overdue, missed_deadline = 0.0, -1.0
        for deadline, amount in queue:
            if now < deadline - EPS:
                break
            if overdue <= dust:
                missed_deadline = deadline
            overdue += amount
        if overdue > dust:
            if not breached:
                breached, breach_time = True, missed_deadline
            peak_overdue = max(peak_overdue, overdue)

    liabilities = cfg.circulation - total_paid
    assets = cash + sum(amount for amount, _ in pending) + sum(remaining)
    coverage = assets / liabilities if liabilities > EPS else 1.0

    return {
        "breached": breached,
        "time_to_first_breach": breach_time,
        "peak_unmet": peak_unmet,
        "terminal_par_coverage": coverage,
        "liquidation_cost": liquidation_cost,
        "total_demand": total_demand,
        "total_paid": total_paid,
        "arrivals": arrivals_seen,
        "arrivals_admitted": arrivals_admitted,
        "peak_intensity_multiplier": peak_multiplier,
        "min_market_price": min_market_price,
        "days_below_peg": days_below_peg,
        "peak_overdue": peak_overdue,
    }


def run_paths_arrays(cfg: RefConfig) -> dict:
    """Same shape of output as the core's run_paths_arrays, so metrics code and
    tests can take either without knowing which."""
    results = [run_path(cfg, i) for i in range(cfg.paths)]
    out = {
        "breached": np.array([r["breached"] for r in results], dtype=bool),
        "arrivals": np.array([r["arrivals"] for r in results], dtype=np.uint64),
        "peak_intensity_multiplier": np.array(
            [r["peak_intensity_multiplier"] for r in results], dtype=float
        ),
        "min_market_price": np.array([r["min_market_price"] for r in results], dtype=float),
        "days_below_peg": np.array([r["days_below_peg"] for r in results], dtype=float),
        "peak_overdue": np.array([r["peak_overdue"] for r in results], dtype=float),
        "arrivals_admitted": np.array(
            [r["arrivals_admitted"] for r in results], dtype=np.uint64
        ),
    }
    for key in (
        "time_to_first_breach",
        "peak_unmet",
        "terminal_par_coverage",
        "liquidation_cost",
        "total_demand",
        "total_paid",
    ):
        out[key] = np.array([r[key] for r in results], dtype=float)
    return out
