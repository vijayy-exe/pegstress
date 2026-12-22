#include "pegstress/arrivals.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pegstress {

namespace {
constexpr double kEps = 1e-12;
}

namespace {

// Mean redemption size, used to turn an intensity into a total for the
// deterministic schedule. Lognormal mean is exp(mu + sigma squared over two);
// an empirical table is resampled uniformly so its mean is the sample mean.
double mean_size(const SimConfig& cfg) {
  if (!cfg.size.empirical.empty()) {
    double total = 0.0;
    for (double value : cfg.size.empirical) total += value;
    return total / static_cast<double>(cfg.size.empirical.size());
  }
  return std::exp(cfg.size.mu + 0.5 * cfg.size.sigma * cfg.size.sigma);
}

}  // namespace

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
  if (cfg_.arrival_model == ArrivalModel::Schedule) {
    // One deterministic arrival a day, sized by the decay shares. The
    // multiplier still applies, so feedback works here too, but no draw is
    // taken from the generator: the timing carries no randomness at all.
    const auto days = static_cast<int>(std::ceil(cfg_.horizon_days - 1e-12));
    if (days <= 0) {
      done_ = true;
      return;
    }
    if (shares_.empty()) {
      const auto& given = cfg_.arrivals.schedule_amounts;
      if (!given.empty()) {
        // An observed run, replayed. Days past the end of the list redeem
        // nothing rather than repeating the list.
        shares_.reserve(days);
        double sum = 0.0;
        for (int d = 0; d < days; ++d) {
          const double amount =
              d < static_cast<int>(given.size()) ? std::max(0.0, given[d]) : 0.0;
          shares_.push_back(amount);
          sum += amount;
        }
        total_ = sum;
        if (sum > 0.0) {
          for (double& w : shares_) w /= sum;
        }
      } else {
        const double decay = 1.0 - std::min(0.95, std::max(0.0, cfg_.arrivals.front_load));
        double sum = 0.0;
        shares_.reserve(days);
        for (int d = 0; d < days; ++d) {
          const double w = std::pow(decay, d);
          shares_.push_back(w);
          sum += w;
        }
        for (double& w : shares_) w /= sum;
        total_ = cfg_.arrivals.baseline_intensity * cfg_.horizon_days * mean_size(cfg_);
      }
    }
    while (day_ < days) {
      // Placed mid day so it falls strictly inside that day's step.
      const double when = static_cast<double>(day_) + 0.5;
      if (when > until) return;
      const double amount = total_ * shares_[day_] * multiplier;
      // A day with nothing redeemed is not an arrival. Replayed runs have such
      // days, and emitting them would report events that did not happen.
      if (amount > 0.0) out.push_back(Arrival{when, amount});
      ++day_;
    }
    done_ = true;
    return;
  }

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
    case ArrivalModel::Schedule:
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
