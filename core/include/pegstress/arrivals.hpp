#pragma once

#include <vector>

#include "pegstress/rng.hpp"
#include "pegstress/types.hpp"

namespace pegstress {

struct Arrival {
  double time = 0.0;  // days from the start of the path
  double size = 0.0;  // redemption amount at par
};

// A lazy arrival process.
//
// The eager version of this generated every arrival for a path before the path
// ran. That cannot express feedback, because an intensity that responds to par
// coverage depends on payments that have not happened yet. So the stream is
// advanced step by step instead, and the caller supplies the intensity
// multiplier that holds over each advance.
//
// Thinning stays valid because of how the bound is chosen. Within one advance
// the multiplier is constant and the excitation only decays, so the intensity
// only falls. Across advances the multiplier can jump upwards, so the bound
// uses the largest multiplier the configuration can ever produce rather than
// the current one. With feedback off that ceiling is one and the bound is the
// plain Hawkes bound, which is why switching feedback off reproduces the old
// numbers draw for draw rather than merely in distribution.
//
// A candidate time drawn past the end of an advance is held rather than tested,
// because the multiplier that applies to it is not known yet. Holding it does
// not disturb the draw order: this stream is the only consumer of the
// generator, so nothing can draw in between.
class ArrivalStream {
 public:
  ArrivalStream(const SimConfig& cfg, Rng& rng);

  // Append every arrival at or before `until` to `out`, with `multiplier`
  // applying over this advance. Returns once the next candidate lies past
  // `until` or the horizon is reached.
  void advance(double until, double multiplier, std::vector<Arrival>& out);

  // The ceiling on the intensity multiplier, which is what the bound uses.
  double max_multiplier() const { return max_multiplier_; }

  bool exhausted() const { return done_; }

 private:
  double draw_size();

  const SimConfig& cfg_;
  Rng& rng_;
  double max_multiplier_ = 1.0;
  bool feedback_on_ = false;
  double t_ = 0.0;
  double excitation_ = 0.0;
  bool pending_ = false;        // a candidate time is drawn and awaiting its test
  double pending_bound_ = 0.0;
  bool done_ = false;
  // Schedule only: the per day shares, the total they divide, and how far
  // through the horizon the stream has walked.
  std::vector<double> shares_;
  double total_ = 0.0;
  int day_ = 0;
};

// Arrival times on [0, horizon), in increasing order, with a size drawn for
// each, under no feedback. Kept for the tests and for callers that do not run a
// path. Both wrappers run the same stream, so there is one implementation.
std::vector<Arrival> generate_arrivals(const SimConfig& cfg, Rng& rng);
std::vector<Arrival> generate_poisson(const SimConfig& cfg, Rng& rng);
std::vector<Arrival> generate_hawkes(const SimConfig& cfg, Rng& rng);

}  // namespace pegstress
