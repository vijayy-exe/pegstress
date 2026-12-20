#include "pegstress/arrivals.hpp"

#include <stdexcept>

namespace pegstress {

std::vector<Arrival> generate_poisson(const SimConfig& cfg, Rng& rng) {
  std::vector<Arrival> out;
  const double rate = cfg.arrivals.baseline_intensity;
  if (rate <= 0.0) return out;
  double t = 0.0;
  while (true) {
    t += rng.exponential(rate);
    if (t >= cfg.horizon_days) break;
    out.push_back(Arrival{t, rng.lognormal(cfg.size.mu, cfg.size.sigma)});
  }
  return out;
}

std::vector<Arrival> generate_arrivals(const SimConfig& cfg, Rng& rng) {
  switch (cfg.arrival_model) {
    case ArrivalModel::Poisson:
      return generate_poisson(cfg, rng);
    case ArrivalModel::Hawkes:
      throw std::runtime_error(
          "the Hawkes arrival process is not implemented yet");
  }
  throw std::runtime_error("unknown arrival model");
}

}  // namespace pegstress
