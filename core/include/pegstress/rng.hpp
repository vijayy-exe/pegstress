#pragma once

// A self contained generator. The standard library's distributions are not
// specified bit for bit across implementations, and this model has to produce
// the same numbers from the same seed on any toolchain, so the generator and
// every draw taken from it are written out here.

#include <cmath>
#include <cstddef>
#include <cstdint>

namespace pegstress {

class Rng {
 public:
  explicit Rng(std::uint64_t seed) {
    // SplitMix64 expands one seed word into the four state words.
    std::uint64_t z = seed;
    for (int i = 0; i < 4; ++i) {
      z += 0x9e3779b97f4a7c15ULL;
      std::uint64_t x = z;
      x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
      x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
      s_[i] = x ^ (x >> 31);
    }
  }

  std::uint64_t next_u64() {
    // xoshiro256++
    const std::uint64_t result = rotl(s_[0] + s_[3], 23) + s_[0];
    const std::uint64_t t = s_[1] << 17;
    s_[2] ^= s_[0];
    s_[3] ^= s_[1];
    s_[1] ^= s_[2];
    s_[0] ^= s_[3];
    s_[2] ^= t;
    s_[3] = rotl(s_[3], 45);
    return result;
  }

  // Uniform on (0, 1). Zero is excluded so that logs of it are finite.
  double uniform() {
    const double u = static_cast<double>(next_u64() >> 11) * 0x1.0p-53;
    return u > 0.0 ? u : 0x1.0p-53;
  }

  double exponential(double rate) { return -std::log(uniform()) / rate; }

  double normal() {
    if (have_spare_) {
      have_spare_ = false;
      return spare_;
    }
    // Box Muller. Two draws per pair, so the stream advances evenly.
    const double u1 = uniform();
    const double u2 = uniform();
    const double r = std::sqrt(-2.0 * std::log(u1));
    const double theta = 6.283185307179586476925286766559 * u2;
    spare_ = r * std::sin(theta);
    have_spare_ = true;
    return r * std::cos(theta);
  }

  double lognormal(double mu, double sigma) {
    return std::exp(mu + sigma * normal());
  }

  // Uniform index in [0, n). Taken from the open unit interval rather than by
  // a modulo of the raw word, which would bias the low indices.
  std::size_t index(std::size_t n) {
    const std::size_t i = static_cast<std::size_t>(uniform() * static_cast<double>(n));
    return i < n ? i : n - 1;
  }

 private:
  static std::uint64_t rotl(std::uint64_t x, int k) {
    return (x << k) | (x >> (64 - k));
  }

  std::uint64_t s_[4]{};
  double spare_ = 0.0;
  bool have_spare_ = false;
};

// Each path gets its own generator so that path results do not depend on the
// order paths are run in, which keeps the door open to running them in
// parallel later without changing any number.
inline Rng rng_for_path(std::uint64_t seed, std::uint64_t path_index) {
  return Rng(seed ^ (0x9e3779b97f4a7c15ULL * (path_index + 1)));
}

}  // namespace pegstress
