#pragma once

#include <cstdint>
#include <vector>

#include "pegstress/types.hpp"

namespace pegstress {

// Run one path. Identical inputs and path_index always give an identical
// result; nothing in the path depends on how many paths are run or in what
// order.
PathResult run_path(const SimConfig& cfg, std::uint64_t path_index);

// The same path, with its per step state recorded.
PathTrace run_path_traced(const SimConfig& cfg, std::uint64_t path_index);

// Run cfg.paths paths, indexed from zero.
std::vector<PathResult> run_paths(const SimConfig& cfg);

// Throws std::invalid_argument with a message naming the field if the
// configuration cannot be simulated.
void validate(const SimConfig& cfg);

}  // namespace pegstress
