#include "pegstress/arrivals.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pegstress {

namespace {
constexpr double kEps = 1e-12;
}

ArrivalStream::ArrivalStream(const SimConfig& cfg, Rng& rng) : cfg_(cfg), rng_(rng) {
  feedback_on_ = cfg.feedback.coverage_sensitivity > 0.0 || cfg.feedback.depletion > 0.0;
  // The coverage multiplier tops out at one plus the sensitivity, when coverage
  // reaches zero. Depletion only ever reduces intensity, so it does not raise
  // the ceiling.
  max_multiplier_ = 1.0 + std::max(0.0, cfg.feedback.coverage_sensitivity);
}

double ArrivalStream::draw_size() {
  if (!cfg_.size.empirical.empty()) {
    return cfg_.size.empirical[rng_.index(cfg_.size.empirical.size())];
  }
  return rng_.lognormal(cfg_.size.mu, cfg_.size.sigma);
}

void ArrivalStream::advance(double until, double multiplier, std::vector<Arrival>& out) {
  const double mu = cfg_.arrivals.baseline_intensity;
  const double alpha =
      cfg_.arrival_model == ArrivalModel::Hawkes ? cfg_.arrivals.excitation : 0.0;
  const double beta = cfg_.arrivals.decay;
  const bool thin = feedback_on_ || cfg_.arrival_model == ArrivalModel::Hawkes;

  while (!done_) {
    if (!pending_) {
      // Without feedback and without excitation the intensity is flat, so gaps
      // can be drawn straight from it and no acceptance test is needed. That is
      // the plain Poisson path, kept exactly as it was.
      const double bound = thin ? (mu + excitation_) * max_multiplier_ : mu;
      if (bound <= kEps) {
        done_ = true;
        return;
      }
      const double wait = rng_.exponential(bound);
      const double candidate = t_ + wait;
      if (candidate >= cfg_.horizon_days) {
        done_ = true;
        return;
      }
      excitation_ *= std::exp(-beta * wait);
      t_ = candidate;
      pending_bound_ = bound;
      pending_ = true;
    }

    if (t_ > until) return;  // belongs to a later advance, with a multiplier not yet known

    if (!thin) {
      out.push_back(Arrival{t_, draw_size()});
      pending_ = false;
      continue;
    }

    const double intensity = (mu + excitation_) * multiplier;
    if (rng_.uniform() * pending_bound_ <= intensity) {
      out.push_back(Arrival{t_, draw_size()});
      excitation_ += alpha;
    }
    pending_ = false;
  }
}

namespace {

std::vector<Arrival> collect(const SimConfig& cfg, Rng& rng) {
  ArrivalStream stream(cfg, rng);
  std::vector<Arrival> out;
  stream.advance(cfg.horizon_days, 1.0, out);
  return out;
}

}  // namespace

std::vector<Arrival> generate_arrivals(const SimConfig& cfg, Rng& rng) {
  switch (cfg.arrival_model) {
    case ArrivalModel::Poisson:
    case ArrivalModel::Hawkes:
      return collect(cfg, rng);
  }
  throw std::runtime_error("unknown arrival model");
}

std::vector<Arrival> generate_poisson(const SimConfig& cfg, Rng& rng) {
  SimConfig flat = cfg;
  flat.arrival_model = ArrivalModel::Poisson;
  return collect(flat, rng);
}

std::vector<Arrival> generate_hawkes(const SimConfig& cfg, Rng& rng) {
  SimConfig hawkes = cfg;
  hawkes.arrival_model = ArrivalModel::Hawkes;
  return collect(hawkes, rng);
}

}  // namespace pegstress
