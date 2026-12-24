#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace pegstress {

// Schedule is not a stochastic process. It is a deterministic front loaded
// decay, the shape used by madhupolluru/IS4228-TeamBulge-PegGuard, where the
// share of the run arriving on day d is proportional to (1 - front_load)^d and
// the shares sum to one. It is here to be compared against, not because it is a
// better model: holding every parameter fixed it gives one answer rather than a
// distribution, because nothing about the timing is random. Matching it against
// Poisson and Hawkes at the same expected total is what measures the cost of
// assuming a run arrives smoothly.
enum class ArrivalModel { Poisson, Hawkes, Schedule };

// What the feedback multiplier reads off the issuer.
//
// CoverageBook reads par coverage at book value. It was the first driver tried
// and it grips weakly, because paying a request at par removes the same amount
// from assets and from liabilities, so coverage only falls through liquidation
// cost, which is second order. docs/findings.md has the measurement.
//
// PegDeviation reads the gap between par and what a holder could actually
// realise, which is the reserve's liquidation value over outstanding
// liabilities, capped at one. That gap opens the moment a forced sale becomes
// necessary rather than after its cost has settled. This is the driver Hammerl
// uses (arXiv 2508.09429), where the feedback term is driven by the square of
// the peg deviation, and the square is kept here.
enum class FeedbackDriver { CoverageBook, PegDeviation, MarketPrice };
enum class ImpactModel { SquareRoot, Linear };

// One reserve asset bucket. Finance defaults do not live here; every field is
// supplied by the caller from YAML.
struct Bucket {
  std::string name;
  double notional = 0.0;   // starting face value
  double haircut = 0.0;    // fraction of face lost on a forced sale
  int lag_days = 0;        // days from sale to settled proceeds
  double impact_k = 0.0;   // price impact coefficient
  // How much wider the haircut gets as stress rises. The effective haircut is
  // haircut + reflexive * stress, capped below one, with stress in [0, 1] and
  // set by the engine each step. Zero leaves the haircut fixed, which is what
  // it was before this existed.
  //
  // The form is taken from mlassst/stablecoin-depeg-risk, MIT licensed, whose
  // stressed_haircut widens every tranche's haircut as stress rises. That is a
  // reflexivity channel through the asset side, and pairing it with intensity
  // feedback closes the loop in both directions: redemptions force sales, sales
  // widen haircuts, wider haircuts lower what the reserve can realise, and that
  // draws more redemptions.
  double reflexive = 0.0;
  // The secondary market doubts this asset even though the issuer still carries
  // it at book. A deposit at a bank that failed this morning is the case this
  // exists for: the issuer has not written it down and may never have to, but a
  // holder deciding whether to sell at 0.95 does not know that yet. Marked
  // assets are valued at one minus market_writedown when pricing the secondary
  // market and at book everywhere else.
  bool at_risk = false;
};

// Redemption sizes. Lognormal by default. If empirical is not empty, sizes are
// drawn from it instead, uniformly with replacement, and mu and sigma are
// ignored. Reading the file is Python's job; the core only resamples the table.
struct SizeDist {
  double mu = 0.0;
  double sigma = 1.0;
  std::vector<double> empirical;
};

// Hawkes intensity: lambda(t) = baseline + sum over past arrivals of
// excitation * exp(-decay * (t - t_i)). The branching ratio is
// excitation / decay and must stay below one for a stationary process.
// Poisson is the same object with excitation zero.
struct ArrivalParams {
  double baseline_intensity = 0.0;
  double excitation = 0.0;
  double decay = 1.0;
  // Schedule only. Higher puts more of the run on the first day. Capped at 0.95
  // as in the source this shape is taken from. The total the schedule delivers
  // is baseline_intensity * horizon_days * the mean redemption size, which is
  // exactly the expected total of a Poisson process with the same baseline, so
  // the two are matched by construction.
  double front_load = 0.0;
  // Schedule only, and takes precedence over front_load when non empty: the
  // amount redeemed on each day, in order, one entry a day. This is how an
  // observed run is replayed exactly rather than approximated by a decay, which
  // matters because a real run need not decay at all. The USDC outflow of March
  // 2023 peaked on its second day.
  std::vector<double> schedule_amounts;
};

// How redemption pressure responds to the issuer. Two multipliers on the
// arrival intensity, both one when switched off, so a configuration that
// leaves them off reproduces an exogenous run exactly.
//
// coverage_sensitivity drives the feedback loop a run is made of: as the issuer
// looks worse, redeeming becomes more attractive and intensity rises. What
// "worse" means is the driver's business, and both drivers are built so that
// the multiplier is one when nothing is wrong and at most
// 1 + coverage_sensitivity at the worst. That shared ceiling is what bounds
// thinning, so no separate bound parameter exists to fall out of step with it.
//
//   CoverageBook:  1 + s * max(0, 1 - coverage / reference_coverage)
//   PegDeviation:  1 + s * (1 - min(1, liquidation value / liabilities))^2
//   MarketPrice:   1 + s * (1 - secondary market price)
//
// MarketPrice is the driver that matches what a holder can actually see. The
// other two read the issuer's balance sheet, which a holder does not have. A
// quoted price is public and it is what a run is observed through.
//
// depletion is the other direction. A redeemable base that has mostly redeemed
// cannot keep redeeming, so intensity falls towards the share of the base still
// held. The multiplier is 1 - depletion * (1 - remaining share), which is one
// at depletion zero and the remaining share at depletion one. It never exceeds
// one, so it cannot break the bound above.
struct FeedbackParams {
  FeedbackDriver driver = FeedbackDriver::CoverageBook;
  // Days between the issuer's state and holders reacting to it. Zero means they
  // react to the state at the start of the same step. A real holder reads a
  // disclosure, a dashboard or a news report, none of which is instant, and
  // madhupolluru/IS4228-TeamBulge-PegGuard carries the same parameter. Rounded
  // to whole steps, so a lag below one step behaves as zero.
  double lag_days = 0.0;
  double coverage_sensitivity = 0.0;
  double reference_coverage = 0.0;  // zero means use the coverage the path opened at
  double depletion = 0.0;
};

// Who may redeem with the issuer. Ma, Zeng and Zhang (NBER 33882) document that
// only a small set of arbitrageurs redeem directly while everyone else trades in
// secondary markets, so the redeemable base is a share of the float rather than
// all of it. One is the whole float, which is the behaviour before this existed.
struct HolderParams {
  double direct_share = 1.0;
};

// The secondary market most holders have to use, because only a direct redeemer
// share can redeem with the issuer at all.
//
// The price is what a buyer who can redeem would pay: the value they expect to
// recover per token, discounted for how long they must wait for it, less a
// premium for the risk that they are wrong. Capped at par, because nobody pays
// above par for a claim worth par.
//
//   recovery = (liquidation value - writedown on at risk assets) / liabilities
//   price    = min(1, recovery) / (1 + required_return_pa * wait / 365)
//              - fear_premium, while the issuer is in distress
//
// All three parameters at their defaults leave the price at par at all times and
// nothing in the model reads it, so a configuration that ignores this gets the
// behaviour it had before this existed.
//
// doubt_until_day ends the writedown, because doubt ends when news arrives. The
// writedown applies on days up to and including it. Zero means it never ends.
struct MarketParams {
  double required_return_pa = 0.0;  // yearly return a buyer wants while waiting
  double writedown = 0.0;           // share of at risk assets the market writes off
  double fear_premium = 0.0;        // flat discount while in distress, in price units
  double doubt_until_day = 0.0;     // last day the writedown applies; 0 is forever
};

// The MAS framework of 15 August 2023 counts the redemption window in business
// days, so weekends are part of the rule and not a detail. With this on, holders
// still ask on closed days, but nothing is sold, settled or paid on them, and
// both settlement lags and the redemption window count open days only.
// Day 1 is the first simulated day.
struct CalendarParams {
  bool business_days = false;
  int start_weekday = 0;         // weekday of day 1, Monday 0 to Sunday 6
  std::vector<int> holidays;     // closed days, numbered from day 1
};

struct SimConfig {
  double circulation = 0.0;
  double redemption_window_days = 0.0;
  double horizon_days = 0.0;
  double step_days = 1.0;
  ArrivalModel arrival_model = ArrivalModel::Poisson;
  ArrivalParams arrivals;
  SizeDist size;
  std::vector<Bucket> buckets;
  ImpactModel impact = ImpactModel::SquareRoot;
  // How long the price impact of a sale lingers, in days. Each bucket carries a
  // pressure, the share of its opening face sold recently, and a sale is priced
  // at the impact of that pressure plus its own size. Pressure halves every
  // impact_half_life_days. Zero means no memory at all: every sale is priced as
  // if the market had fully recovered from the last one, which is the behaviour
  // before this existed and the default.
  double impact_half_life_days = 0.0;
  FeedbackParams feedback;
  HolderParams holders;
  MarketParams market;
  CalendarParams calendar;
  std::uint64_t seed = 0;
  std::uint64_t paths = 1;
  // Worker threads for run_paths. One is serial. Every path has its own
  // generator, seeded from the path index rather than drawn from a shared
  // stream, and carries no state between paths, so a result does not depend on
  // the thread count or on the order paths finish in. There is a test for
  // exactly that, and if it ever fails the parallelism is wrong, not the test.
  unsigned threads = 1;
  // A price below this counts as a depeg, for reporting only. It changes no
  // behaviour; it decides what days_below_peg counts.
  double depeg_threshold = 0.99;
};

struct PathResult {
  bool breached = false;
  double time_to_first_breach = -1.0;  // days, negative when no breach
  double peak_unmet = 0.0;             // largest outstanding unpaid demand
  double terminal_par_coverage = 1.0;
  double liquidation_cost = 0.0;       // face value sold minus proceeds
  double total_demand = 0.0;
  double total_paid = 0.0;
  std::uint64_t arrivals = 0;            // events the arrival process produced
  std::uint64_t arrivals_admitted = 0;   // events after capping demand at the redeemable base
  double peak_intensity_multiplier = 1.0;  // the most pressure feedback applied on this path
  double min_market_price = 1.0;           // deepest the secondary market fell
  double days_below_peg = 0.0;             // time spent under the depeg threshold
  // The most that was ever past its deadline and unpaid. A breach says a deadline
  // was missed by some amount; this says by how much.
  double peak_overdue = 0.0;
};

// The state of one path at the end of one step. Recorded only when a trace is
// asked for, because the invariant tests and the report need to see inside a
// path, and a Monte Carlo run of a hundred thousand paths must not pay for it.
struct StepRecord {
  double time = 0.0;
  double cash = 0.0;
  double unsettled = 0.0;          // sold, not yet settled
  double face_remaining = 0.0;     // unsold face value
  double outstanding = 0.0;        // unpaid redemption demand
  double paid_cumulative = 0.0;
  double liabilities = 0.0;        // circulation less what has been paid
  double par_coverage = 0.0;
  double liquidation_cost_cumulative = 0.0;
  double intensity_multiplier = 1.0;  // feedback times depletion, as applied over this step
  double market_price = 1.0;          // secondary market price at the end of the step
  double overdue = 0.0;               // unpaid and past its deadline at the end of the step
  double demand_cumulative = 0.0;     // everything asked for so far, after the cap
};

struct PathTrace {
  PathResult result;
  std::vector<StepRecord> steps;
};

}  // namespace pegstress
