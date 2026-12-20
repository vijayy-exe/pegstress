#include "pegstress/engine.hpp"

#include <algorithm>
#include <cmath>
#include <deque>
#include <stdexcept>

#include "pegstress/arrivals.hpp"
#include "pegstress/rng.hpp"
#include "pegstress/waterfall.hpp"

namespace pegstress {
namespace {

constexpr double kEps = 1e-6;

struct Request {
  double arrived_at = 0.0;
  double outstanding = 0.0;
};

}  // namespace

void validate(const SimConfig& cfg) {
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
}

namespace {

PathTrace simulate(const SimConfig& cfg, std::uint64_t path_index, bool record) {
  Rng rng = rng_for_path(cfg.seed, path_index);
  const std::vector<Arrival> arrivals = generate_arrivals(cfg, rng);

  Waterfall reserve(cfg.buckets, cfg.impact);
  std::deque<Request> queue;
  PathTrace trace;
  PathResult& result = trace.result;
  result.arrivals = arrivals.size();

  std::size_t next_arrival = 0;
  // Arrivals stop at the horizon but the path runs on for one redemption
  // window past it. A request arriving on the last day still has the whole
  // window to be paid in, and cutting the loop at the horizon would report it
  // as met when it never was.
  const double run_to = cfg.horizon_days + cfg.redemption_window_days;
  const auto step_count = static_cast<std::size_t>(std::ceil(run_to / cfg.step_days - kEps));
  double admitted = 0.0;  // cumulative demand admitted, capped at circulation

  for (std::size_t step = 0; step < step_count; ++step) {
    const double now = std::min(static_cast<double>(step + 1) * cfg.step_days, run_to);

    reserve.settle_due(now);

    while (next_arrival < arrivals.size() && arrivals[next_arrival].time <= now + kEps) {
      const Arrival& a = arrivals[next_arrival];
      ++next_arrival;
      // Nobody can redeem more than is in circulation. Demand past that point
      // is truncated rather than dropped, so a run that asks for everything
      // asks for exactly the circulation and no more.
      const double size = std::min(a.size, cfg.circulation - admitted);
      if (size <= kEps) continue;
      admitted += size;
      queue.push_back(Request{a.time, size});
      result.total_demand += size;
      ++result.arrivals_admitted;
    }

    double demand = 0.0;
    for (const Request& r : queue) demand += r.outstanding;

    // Cash first, then sales to cover what cash cannot. Proceeds from buckets
    // with no settlement lag land in cash inside raise and can pay out now;
    // anything lagged pays a later step.
    if (demand > reserve.cash() + kEps) {
      reserve.raise(demand - reserve.cash(), now);
    }

    double payable = std::min(demand, reserve.cash());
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
    if (!result.breached) {
      for (const Request& r : queue) {
        const double deadline = r.arrived_at + cfg.redemption_window_days;
        if (now >= deadline - kEps) {
          result.breached = true;
          result.time_to_first_breach = deadline;
          break;
        }
      }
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
  std::vector<PathResult> out;
  out.reserve(cfg.paths);
  for (std::uint64_t i = 0; i < cfg.paths; ++i) out.push_back(simulate(cfg, i, false).result);
  return out;
}

}  // namespace pegstress
