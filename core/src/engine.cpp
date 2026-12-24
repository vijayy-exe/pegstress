#include <exception>
#include <string>
#include "pegstress/engine.hpp"

#include <algorithm>
#include <cmath>
#include <deque>
#include <stdexcept>
#include <thread>
#include <vector>

#include "pegstress/arrivals.hpp"
#include "pegstress/rng.hpp"
#include "pegstress/waterfall.hpp"

namespace pegstress {
namespace {

constexpr double kEps = 1e-6;

struct Request {
  double deadline = 0.0;
  double outstanding = 0.0;
};

}  // namespace

void validate(const SimConfig& cfg) {
  // NaN passes every comparison below and infinity makes loops that never end,
  // so every number is checked for being finite first.
  const auto finite = [](double v, const char* what) {
    if (!std::isfinite(v)) throw std::invalid_argument(std::string(what) + " must be a finite number");
  };
  finite(cfg.circulation, "circulation");
  finite(cfg.horizon_days, "horizon_days");
  finite(cfg.step_days, "step_days");
  finite(cfg.redemption_window_days, "redemption_window_days");
  finite(cfg.arrivals.baseline_intensity, "baseline_intensity");
  finite(cfg.arrivals.excitation, "excitation");
  finite(cfg.arrivals.decay, "decay");
  finite(cfg.arrivals.front_load, "front_load");
  for (double v : cfg.arrivals.schedule_amounts) finite(v, "schedule amount");
  finite(cfg.size.mu, "size mu");
  finite(cfg.size.sigma, "size sigma");
  for (double v : cfg.size.empirical) finite(v, "empirical redemption size");
  for (const Bucket& b : cfg.buckets) {
    finite(b.notional, "bucket notional");
    finite(b.haircut, "bucket haircut");
    finite(b.impact_k, "bucket impact_k");
    finite(b.reflexive, "bucket reflexive");
    if (b.notional < 0.0) throw std::invalid_argument("bucket notional must not be negative");
    if (b.lag_days < 0) throw std::invalid_argument("bucket lag_days must not be negative");
  }
  finite(cfg.feedback.lag_days, "feedback lag_days");
  finite(cfg.feedback.coverage_sensitivity, "coverage_sensitivity");
  finite(cfg.feedback.reference_coverage, "reference_coverage");
  finite(cfg.feedback.depletion, "depletion");
  finite(cfg.impact_half_life_days, "impact_half_life_days");
  finite(cfg.market.required_return_pa, "market required_return_pa");
  finite(cfg.market.writedown, "market writedown");
  finite(cfg.market.fear_premium, "market fear_premium");
  finite(cfg.market.doubt_until_day, "market doubt_until_day");
  finite(cfg.depeg_threshold, "depeg_threshold");
  finite(cfg.holders.direct_share, "direct_share");
  // A path is simulated day by day, so absurd spans are refused rather than run.
  if (cfg.horizon_days > 36500.0) throw std::invalid_argument("horizon_days must be at most 36500");
  if (cfg.redemption_window_days > 3650.0)
    throw std::invalid_argument("redemption_window_days must be at most 3650");
  // Finite but absurd values loop for ever or overflow, so they are refused too.
  if (cfg.step_days < 1e-3) throw std::invalid_argument("step_days must be at least 0.001");
  if (cfg.horizon_days / std::max(cfg.step_days, 1e-3) > 1e6)
    throw std::invalid_argument("horizon_days over step_days must be at most a million steps");
  for (const Bucket& b : cfg.buckets)
    if (b.lag_days > 3650) throw std::invalid_argument("bucket lag_days must be at most 3650");
  if (cfg.feedback.lag_days > 3650.0)
    throw std::invalid_argument("feedback lag_days must be at most 3650");
  if (cfg.circulation <= 0.0) throw std::invalid_argument("circulation must be positive");
  if (cfg.horizon_days <= 0.0) throw std::invalid_argument("horizon_days must be positive");
  if (cfg.step_days <= 0.0) throw std::invalid_argument("step_days must be positive");
  if (cfg.step_days > cfg.horizon_days)
    throw std::invalid_argument("step_days is longer than horizon_days");
  if (cfg.redemption_window_days < 0.0)
    throw std::invalid_argument("redemption_window_days must not be negative");
  if (cfg.arrivals.baseline_intensity < 0.0)
    throw std::invalid_argument("baseline_intensity must not be negative");
  if (cfg.arrivals.decay <= 0.0) throw std::invalid_argument("decay must be positive");
  if (cfg.arrivals.excitation < 0.0)
    throw std::invalid_argument("excitation must not be negative");
  if (cfg.arrival_model == ArrivalModel::Hawkes &&
      cfg.arrivals.excitation >= cfg.arrivals.decay)
    throw std::invalid_argument(
        "excitation must be below decay, otherwise the Hawkes branching ratio "
        "reaches one and the process explodes");
  if (cfg.size.sigma < 0.0) throw std::invalid_argument("size sigma must not be negative");
  for (double value : cfg.size.empirical) {
    if (!(value > 0.0))
      throw std::invalid_argument("every empirical redemption size must be positive");
  }
  if (cfg.buckets.empty()) throw std::invalid_argument("the reserve has no buckets");
  if (cfg.arrivals.front_load < 0.0 || cfg.arrivals.front_load > 0.95)
    throw std::invalid_argument("front_load must be between 0 and 0.95");
  if (cfg.feedback.coverage_sensitivity < 0.0)
    throw std::invalid_argument("coverage_sensitivity must not be negative");
  if (cfg.feedback.reference_coverage < 0.0)
    throw std::invalid_argument("reference_coverage must not be negative");
  if (cfg.feedback.depletion < 0.0 || cfg.feedback.depletion > 1.0)
    throw std::invalid_argument("depletion must be between 0 and 1");
  if (cfg.feedback.lag_days < 0.0)
    throw std::invalid_argument("feedback lag_days must not be negative");
  if (!(cfg.impact_half_life_days >= 0.0))
    throw std::invalid_argument("impact_half_life_days must not be negative");
  if (cfg.market.doubt_until_day < 0.0)
    throw std::invalid_argument("market doubt_until_day must not be negative");
  if (cfg.calendar.business_days) {
    if (cfg.step_days != 1.0)
      throw std::invalid_argument("a business day calendar needs step_days of 1");
    if (std::abs(cfg.redemption_window_days - std::round(cfg.redemption_window_days)) > 1e-9)
      throw std::invalid_argument("a business day window must be a whole number of days");
    if (cfg.calendar.start_weekday < 0 || cfg.calendar.start_weekday > 6)
      throw std::invalid_argument("start_weekday must be 0 for Monday to 6 for Sunday");
  }
  if (cfg.market.required_return_pa < 0.0)
    throw std::invalid_argument("market required_return_pa must not be negative");
  if (cfg.market.writedown < 0.0 || cfg.market.writedown > 1.0)
    throw std::invalid_argument("market writedown must be between 0 and 1");
  if (cfg.market.fear_premium < 0.0 || cfg.market.fear_premium > 1.0)
    throw std::invalid_argument("market fear_premium must be between 0 and 1");
  if (cfg.depeg_threshold < 0.0 || cfg.depeg_threshold > 1.0)
    throw std::invalid_argument("depeg_threshold must be between 0 and 1");
  if (!(cfg.holders.direct_share > 0.0) || cfg.holders.direct_share > 1.0)
    throw std::invalid_argument("direct_share must be above 0 and at most 1");
  // Feedback multiplies the intensity, and therefore the expected number of
  // offspring each arrival produces. The stationarity condition is not
  // excitation below decay any more but excitation times the largest
  // multiplier below decay. Without this check a sensitivity that looks modest
  // turns a stable Hawkes process into an explosive one, and the first sign of
  // it is the arrival vector exhausting memory.
  if (cfg.arrival_model == ArrivalModel::Hawkes) {
    const double ceiling = 1.0 + cfg.feedback.coverage_sensitivity;
    if (cfg.arrivals.excitation * ceiling >= cfg.arrivals.decay)
      throw std::invalid_argument(
          "excitation times one plus coverage_sensitivity must stay below "
          "decay, otherwise feedback pushes the branching ratio to one and the "
          "process explodes; lower the sensitivity or the excitation");
  }
  {
    const double n = cfg.arrivals.decay > 0.0 ? cfg.arrivals.excitation / cfg.arrivals.decay : 0.0;
    const double expected = cfg.arrivals.baseline_intensity * cfg.horizon_days /
                            std::max(1e-9, 1.0 - std::min(n, 0.999999999));
    if (expected > 1e7)
      throw std::invalid_argument(
          "the expected number of requests on one path is over ten million; lower "
          "baseline_intensity or horizon_days");
  }
}

namespace {

// Which simulated days are open. Days are numbered from 1.
class Calendar {
 public:
  explicit Calendar(const CalendarParams& p) : p_(p) {}
  bool open(int day) const {
    if (!p_.business_days) return true;
    if ((p_.start_weekday + day - 1) % 7 >= 5) return false;
    return std::find(p_.holidays.begin(), p_.holidays.end(), day) == p_.holidays.end();
  }
  // The day reached by counting `count` open days after `day`.
  int after(int day, int count) const {
    if (!p_.business_days) return day + count;
    while (count > 0) {
      ++day;
      if (open(day)) --count;
    }
    return day;
  }

 private:
  const CalendarParams& p_;
};

PathTrace simulate(const SimConfig& cfg, std::uint64_t path_index, bool record) {
  Rng rng = rng_for_path(cfg.seed, path_index);
  ArrivalStream stream(cfg, rng);
  std::vector<Arrival> arrivals;  // reused each step, not the whole path

  Waterfall reserve(cfg.buckets, cfg.impact, cfg.impact_half_life_days);
  std::deque<Request> queue;
  PathTrace trace;
  PathResult& result = trace.result;

  // Only a share of the float may redeem with the issuer. The rest reach
  // redemption through those holders, which this model does not represent, so
  // the redeemable base is the cap on cumulative admitted demand.
  const double redeemable = cfg.circulation * cfg.holders.direct_share;
  // The reference each driver measures deterioration against. Both default to
  // the value the path opened at rather than to par.
  //
  // For the peg deviation driver that is not a convenience, it is a
  // correction. Liquidation value prices the whole remaining book at what
  // dumping all of it at once would fetch, so it sits below liabilities from
  // the first step even when nothing has gone wrong: on scenarios/feedback.yaml
  // the opening gap is about nine percent, purely the price impact of a sale
  // nobody has made. Measured against par, the multiplier would read 1.005 on
  // day one with the reserve untouched. Measured against where it opened, it
  // reads one until the reserve actually deteriorates, which is what the driver
  // is supposed to detect.
  const double opening_coverage =
      cfg.circulation > kEps ? reserve.assets_at_book() / cfg.circulation : 1.0;
  const double opening_realisable =
      cfg.circulation > kEps ? reserve.assets_at_liquidation_value() / cfg.circulation : 1.0;
  const double reference_coverage = cfg.feedback.reference_coverage > 0.0
                                        ? cfg.feedback.reference_coverage
                                        : opening_coverage;
  const double reference_realisable = cfg.feedback.reference_coverage > 0.0
                                          ? cfg.feedback.reference_coverage
                                          : opening_realisable;
  // Arrivals stop at the horizon but the path runs on for one redemption
  // window past it. A request arriving on the last day still has the whole
  // window to be paid in, and cutting the loop at the horizon would report it
  // as met when it never was.
  const Calendar calendar(cfg.calendar);
  const bool by_calendar = cfg.calendar.business_days;
  const int window_days = static_cast<int>(std::lround(cfg.redemption_window_days));
  const double run_to =
      by_calendar ? static_cast<double>(calendar.after(
                        static_cast<int>(std::ceil(cfg.horizon_days - kEps)), window_days))
                  : cfg.horizon_days + cfg.redemption_window_days;
  std::vector<double> settles_at(cfg.buckets.size());
  // One part in a billion of the float, a dollar on a billion. Paying a queue in
  // floating point can leave a millionth of a dollar on a request, and that is
  // rounding and not a missed deadline.
  const double dust = 1e-9 * cfg.circulation;
  const auto step_count = static_cast<std::size_t>(std::ceil(run_to / cfg.step_days - kEps));
  double admitted = 0.0;  // cumulative demand admitted, capped at circulation
  // Pressure read at each step, so a lagged reaction can look back. Only as
  // long as the lag needs, since a whole path of history is never wanted.
  std::vector<double> pressure_history;
  const auto lag_steps = static_cast<std::size_t>(
      std::max(0.0, std::floor(cfg.feedback.lag_days / cfg.step_days + 1e-9)));

  for (std::size_t step = 0; step < step_count; ++step) {
    const double now = std::min(static_cast<double>(step + 1) * cfg.step_days, run_to);

    const int day = by_calendar ? static_cast<int>(std::lround(now)) : 0;
    const bool open = !by_calendar || calendar.open(day);
    // Impact fades every simulated day, open or not: the market goes on
    // absorbing earlier sales over a weekend.
    if (step > 0) reserve.decay_pressure(cfg.step_days);
    reserve.settle_due(now);

    // Pressure is read from the issuer as it stands at the start of the step,
    // before this step's arrivals, and held constant across the step. Holding
    // it constant is what keeps the intensity falling between arrivals, which
    // is what makes thinning valid; see ArrivalStream.
    // The secondary market price, as a holder who cannot redeem directly would
    // see it. Computed before this step's arrivals so that a holder acts on what
    // was quoted, not on the consequences of their own decision.
    double market_price = 1.0;
    {
      const double liabilities_for_price = cfg.circulation - result.total_paid;
      if (liabilities_for_price > kEps) {
        const bool doubted =
            cfg.market.doubt_until_day <= 0.0 || now <= cfg.market.doubt_until_day + kEps;
        const double recovery =
            reserve.assets_at_market_value(doubted ? cfg.market.writedown : 0.0) /
            liabilities_for_price;
        market_price = std::min(1.0, recovery);
        // How long a buyer expects to wait for par. The oldest unpaid request
        // is the best available estimate; with nothing queued, the window is.
        const double waiting =
            queue.empty() ? cfg.redemption_window_days
                          : std::max(0.0, queue.front().deadline - now);
        if (cfg.market.required_return_pa > 0.0) {
          market_price /= 1.0 + cfg.market.required_return_pa * waiting / 365.0;
        }
        // The fear premium applies only while something is actually wrong,
        // otherwise a calm issuer would trade below par for no reason. The
        // tolerance is load bearing: paying at par from an all cash reserve
        // removes the same amount from assets and liabilities, so recovery is
        // one in exact arithmetic and one minus a rounding error in practice,
        // and a bare comparison against one reads that as distress.
        const bool distressed = !queue.empty() || recovery < 1.0 - 1e-9;
        if (cfg.market.fear_premium > 0.0 && distressed) {
          market_price -= cfg.market.fear_premium;
        }
        market_price = std::min(1.0, std::max(0.0, market_price));
      }
    }
    result.min_market_price = std::min(result.min_market_price, market_price);
    if (market_price < cfg.depeg_threshold) result.days_below_peg += cfg.step_days;

    // Stress on the asset side, read from par coverage at book. Book value is
    // used here on purpose: liquidation value already depends on the haircut,
    // so driving stress from it would make the haircut depend on itself. Book
    // coverage has no such loop.
    const double liabilities_for_stress = cfg.circulation - result.total_paid;
    if (reference_coverage > kEps) {
      const double coverage_now = liabilities_for_stress > kEps
                                      ? reserve.assets_at_book() / liabilities_for_stress
                                      : reference_coverage;
      reserve.set_stress(std::max(0.0, 1.0 - coverage_now / reference_coverage));
    }

    double multiplier = 1.0;
    if (cfg.feedback.coverage_sensitivity > 0.0) {
      const double liabilities_now = cfg.circulation - result.total_paid;
      double pressure = 0.0;  // in [0, 1], zero when nothing is wrong
      if (cfg.feedback.driver == FeedbackDriver::PegDeviation) {
        if (reference_realisable > kEps) {
          const double realisable =
              liabilities_now > kEps
                  ? reserve.assets_at_liquidation_value() / liabilities_now
                  : reference_realisable;
          const double deviation =
              std::max(0.0, 1.0 - std::min(1.0, realisable / reference_realisable));
          pressure = deviation * deviation;  // the square, as in Hammerl
        }
      } else if (cfg.feedback.driver == FeedbackDriver::MarketPrice) {
        pressure = std::max(0.0, 1.0 - market_price);
      } else if (reference_coverage > kEps) {
        const double coverage =
            liabilities_now > kEps ? reserve.assets_at_book() / liabilities_now : 1.0;
        pressure = std::max(0.0, 1.0 - coverage / reference_coverage);
      }
      // Recorded every step so a lagged reading has a history to look back
      // through. Holders act on what they could see `lag_steps` steps ago;
      // before that much history exists there is nothing to have seen, so the
      // earliest reading stands in, which is zero at a healthy opening.
      pressure_history.push_back(std::min(1.0, pressure));
      const std::size_t index =
          pressure_history.size() > lag_steps ? pressure_history.size() - 1 - lag_steps : 0;
      multiplier *= 1.0 + cfg.feedback.coverage_sensitivity * pressure_history[index];
    }
    if (cfg.feedback.depletion > 0.0 && redeemable > kEps) {
      const double remaining = std::max(0.0, (redeemable - admitted) / redeemable);
      multiplier *= 1.0 - cfg.feedback.depletion * (1.0 - remaining);
    }
    result.peak_intensity_multiplier =
        std::max(result.peak_intensity_multiplier, multiplier);

    arrivals.clear();
    stream.advance(now + kEps, multiplier, arrivals);
    for (const Arrival& a : arrivals) {
      ++result.arrivals;
      // Nobody can redeem more than the redeemable base holds. Demand past that
      // point is truncated rather than dropped, so a run that asks for
      // everything asks for exactly the base and no more.
      const double size = std::min(a.size, redeemable - admitted);
      if (size <= kEps) continue;
      admitted += size;
      const double deadline =
          by_calendar ? static_cast<double>(calendar.after(
                            static_cast<int>(std::ceil(a.time - kEps)), window_days))
                      : a.time + cfg.redemption_window_days;
      queue.push_back(Request{deadline, size});
      result.total_demand += size;
      ++result.arrivals_admitted;
    }

    double demand = 0.0;
    for (const Request& r : queue) demand += r.outstanding;

    // Cash first, then sales to cover what cash cannot. Proceeds from buckets
    // with no settlement lag land in cash inside raise and can pay out now;
    // anything lagged pays a later step.
    //
    // Proceeds already in flight count towards the demand. Leaving them out
    // sells the same amount again every day until the first sale settles, which
    // an earlier version of this did, in both implementations, overstating
    // liquidation cost by half on the severe scenario.
    const double covered = reserve.cash() + reserve.unsettled();
    if (open && demand > covered + kEps) {
      for (std::size_t i = 0; i < cfg.buckets.size(); ++i) {
        const int lag = cfg.buckets[i].lag_days;
        settles_at[i] = by_calendar ? static_cast<double>(calendar.after(day, lag))
                                    : now + static_cast<double>(lag);
      }
      reserve.raise(demand - covered, now, settles_at);
    }

    double payable = open ? std::min(demand, reserve.cash()) : 0.0;
    if (payable > kEps) {
      reserve.pay(payable);
      result.total_paid += payable;
      double left = payable;
      while (left > kEps && !queue.empty()) {
        Request& front = queue.front();
        const double take = std::min(left, front.outstanding);
        front.outstanding -= take;
        left -= take;
        if (front.outstanding <= kEps) queue.pop_front();
      }
    }

    double unmet = 0.0;
    for (const Request& r : queue) unmet += r.outstanding;
    result.peak_unmet = std::max(result.peak_unmet, unmet);

    // A request must be paid in full within the window, counted from when it
    // arrived. The first one to pass that deadline unpaid is the breach.
    // Deadlines are in order, so everything overdue sits at the front.
    double overdue = 0.0;
    double missed_deadline = 0.0;
    for (const Request& r : queue) {
      if (now < r.deadline - kEps) break;
      if (overdue <= dust) missed_deadline = r.deadline;
      overdue += r.outstanding;
    }
    if (overdue > dust) {
      if (!result.breached) {
        result.breached = true;
        result.time_to_first_breach = missed_deadline;
      }
      result.peak_overdue = std::max(result.peak_overdue, overdue);
    }

    if (record) {
      StepRecord rec;
      rec.time = now;
      rec.cash = reserve.cash();
      rec.unsettled = reserve.unsettled();
      rec.face_remaining = reserve.face_remaining();
      rec.outstanding = unmet;
      rec.paid_cumulative = result.total_paid;
      rec.liabilities = cfg.circulation - result.total_paid;
      rec.par_coverage =
          rec.liabilities > kEps ? reserve.assets_at_book() / rec.liabilities : 1.0;
      rec.liquidation_cost_cumulative = reserve.liquidation_cost();
      rec.intensity_multiplier = multiplier;
      rec.market_price = market_price;
      rec.overdue = overdue;
      rec.demand_cumulative = result.total_demand;
      trace.steps.push_back(rec);
    }
  }

  const double liabilities = cfg.circulation - result.total_paid;
  result.terminal_par_coverage =
      liabilities > kEps ? reserve.assets_at_book() / liabilities : 1.0;
  result.liquidation_cost = reserve.liquidation_cost();
  return trace;
}

}  // namespace

PathResult run_path(const SimConfig& cfg, std::uint64_t path_index) {
  validate(cfg);
  return simulate(cfg, path_index, false).result;
}

PathTrace run_path_traced(const SimConfig& cfg, std::uint64_t path_index) {
  validate(cfg);
  return simulate(cfg, path_index, true);
}

std::vector<PathResult> run_paths(const SimConfig& cfg) {
  validate(cfg);
  std::vector<PathResult> out(cfg.paths);

  const unsigned requested = cfg.threads == 0 ? 1u : cfg.threads;
  const auto workers = static_cast<unsigned>(
      std::min<std::uint64_t>(requested, std::max<std::uint64_t>(cfg.paths, 1)));

  if (workers <= 1) {
    for (std::uint64_t i = 0; i < cfg.paths; ++i) out[i] = simulate(cfg, i, false).result;
    return out;
  }

  // Each worker takes a contiguous block and writes to its own slots, so no two
  // threads touch the same element and no lock is needed. Writing by index
  // rather than appending is what keeps the output order independent of which
  // worker finishes first.
  std::vector<std::thread> pool;
  pool.reserve(workers);
  // An exception may not leave a thread, or the process terminates; each worker
  // keeps its own and the first is rethrown here after every worker has joined.
  std::vector<std::exception_ptr> errors(workers);
  const std::uint64_t block = (cfg.paths + workers - 1) / workers;
  // If starting a thread fails, the threads already running are joined before the
  // error leaves, since destroying a joinable thread terminates the process.
  try {
  for (unsigned w = 0; w < workers; ++w) {
    const std::uint64_t begin = static_cast<std::uint64_t>(w) * block;
    if (begin >= cfg.paths) break;
    const std::uint64_t end = std::min<std::uint64_t>(begin + block, cfg.paths);
    pool.emplace_back([&cfg, &out, &errors, w, begin, end]() {
      try {
        for (std::uint64_t i = begin; i < end; ++i) out[i] = simulate(cfg, i, false).result;
      } catch (...) {
        errors[w] = std::current_exception();
      }
    });
  }
  } catch (...) {
    for (std::thread& worker : pool) worker.join();
    throw;
  }
  for (std::thread& worker : pool) worker.join();
  for (const std::exception_ptr& e : errors)
    if (e) std::rethrow_exception(e);
  return out;
}

}  // namespace pegstress
