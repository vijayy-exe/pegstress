#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace pegstress {

enum class ArrivalModel { Poisson, Hawkes };
enum class ImpactModel { SquareRoot, Linear };

// One reserve asset bucket. Finance defaults do not live here; every field is
// supplied by the caller from YAML.
struct Bucket {
  std::string name;
  double notional = 0.0;   // starting face value
  double haircut = 0.0;    // fraction of face lost on a forced sale
  int lag_days = 0;        // days from sale to settled proceeds
  double impact_k = 0.0;   // price impact coefficient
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
  std::uint64_t seed = 0;
  std::uint64_t paths = 1;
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
  std::uint64_t arrivals_admitted = 0;   // events after capping demand at circulation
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
};

struct PathTrace {
  PathResult result;
  std::vector<StepRecord> steps;
};

}  // namespace pegstress
