#include "pegstress/arrivals.hpp"

#include <cmath>
#include <stdexcept>

namespace pegstress {
namespace {

double draw_size(const SimConfig& cfg, Rng& rng) {
  if (!cfg.size.empirical.empty()) {
    return cfg.size.empirical[rng.index(cfg.size.empirical.size())];
  }
  return rng.lognormal(cfg.size.mu, cfg.size.sigma);
}

}  // namespace

std::vector<Arrival> generate_poisson(const SimConfig& cfg, Rng& rng) {
  std::vector<Arrival> out;
  const double rate = cfg.arrivals.baseline_intensity;
  if (rate <= 0.0) return out;
  double t = 0.0;
  while (true) {
    t += rng.exponential(rate);
    if (t >= cfg.horizon_days) break;
    out.push_back(Arrival{t, draw_size(cfg, rng)});
  }
  return out;
}

std::vector<Arrival> generate_hawkes(const SimConfig& cfg, Rng& rng) {
  std::vector<Arrival> out;
  const double mu = cfg.arrivals.baseline_intensity;
  const double alpha = cfg.arrivals.excitation;
  const double beta = cfg.arrivals.decay;
  if (mu <= 0.0 && alpha <= 0.0) return out;

  // excitation carries the sum of alpha * exp(-beta * elapsed) over past
  // arrivals. Because the kernel is exponential, it can be decayed forward
  // instead of recomputed, so the loop stays linear in the number of events.
  double t = 0.0;
  double excitation = 0.0;
  while (true) {
    // The intensity only falls between arrivals, so its value now bounds it
    // over the whole wait. That is what makes thinning valid here.
    const double bound = mu + excitation;
    if (bound <= 0.0) break;
    const double wait = rng.exponential(bound);
    t += wait;
    if (t >= cfg.horizon_days) break;

    excitation *= std::exp(-beta * wait);
    const double intensity = mu + excitation;
    if (rng.uniform() * bound <= intensity) {
      out.push_back(Arrival{t, draw_size(cfg, rng)});
      excitation += alpha;
    }
  }
  return out;
}

std::vector<Arrival> generate_arrivals(const SimConfig& cfg, Rng& rng) {
  switch (cfg.arrival_model) {
    case ArrivalModel::Poisson:
      return generate_poisson(cfg, rng);
    case ArrivalModel::Hawkes:
      return generate_hawkes(cfg, rng);
  }
  throw std::runtime_error("unknown arrival model");
}

}  // namespace pegstress
