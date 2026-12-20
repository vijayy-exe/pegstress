#pragma once

#include <vector>

#include "pegstress/rng.hpp"
#include "pegstress/types.hpp"

namespace pegstress {

struct Arrival {
  double time = 0.0;  // days from the start of the path
  double size = 0.0;  // redemption amount at par
};

// Arrival times on [0, horizon), in increasing order, with a size drawn for
// each. Both models share this signature so the engine does not know which one
// it is running.
std::vector<Arrival> generate_arrivals(const SimConfig& cfg, Rng& rng);

// Homogeneous Poisson arrivals by exponential gaps.
std::vector<Arrival> generate_poisson(const SimConfig& cfg, Rng& rng);

// Self exciting arrivals with an exponential kernel, by Ogata thinning.
// Intensity is baseline + sum over past arrivals of
// excitation * exp(-decay * elapsed). With excitation zero this reduces to the
// Poisson baseline: every candidate is accepted, so the two agree in
// distribution while drawing from the stream differently.
std::vector<Arrival> generate_hawkes(const SimConfig& cfg, Rng& rng);

}  // namespace pegstress
