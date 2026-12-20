#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <doctest/doctest.h>

#include <cmath>
#include <vector>

#include "pegstress/arrivals.hpp"
#include "pegstress/engine.hpp"
#include "pegstress/rng.hpp"
#include "pegstress/waterfall.hpp"

using namespace pegstress;

namespace {

SimConfig single_bucket_config() {
  SimConfig cfg;
  cfg.circulation = 1'000'000.0;
  cfg.redemption_window_days = 5.0;
  cfg.horizon_days = 30.0;
  cfg.step_days = 1.0;
  cfg.arrival_model = ArrivalModel::Poisson;
  cfg.arrivals = ArrivalParams{2.0, 0.0, 1.0};
  cfg.size = SizeDist{9.0, 1.0};
  cfg.buckets = {Bucket{"cash", 1'000'000.0, 0.0, 0, 0.0}};
  cfg.impact = ImpactModel::SquareRoot;
  cfg.seed = 12345;
  cfg.paths = 32;
  return cfg;
}

}  // namespace

TEST_CASE("the generator is reproducible from a seed") {
  Rng a(42), b(42);
  for (int i = 0; i < 100; ++i) CHECK(a.next_u64() == b.next_u64());
  Rng c(43);
  Rng d(42);
  CHECK(c.next_u64() != d.next_u64());
}

TEST_CASE("uniform draws stay inside the open unit interval") {
  Rng rng(7);
  for (int i = 0; i < 100000; ++i) {
    const double u = rng.uniform();
    CHECK(u > 0.0);
    CHECK(u < 1.0);
  }
}

TEST_CASE("exponential draws have the right mean") {
  Rng rng(11);
  const double rate = 2.5;
  const int n = 500000;
  double total = 0.0;
  for (int i = 0; i < n; ++i) total += rng.exponential(rate);
  CHECK(total / n == doctest::Approx(1.0 / rate).epsilon(0.01));
}

TEST_CASE("normal draws have mean zero and unit variance") {
  Rng rng(13);
  const int n = 500000;
  double sum = 0.0, sumsq = 0.0;
  for (int i = 0; i < n; ++i) {
    const double z = rng.normal();
    sum += z;
    sumsq += z * z;
  }
  CHECK(sum / n == doctest::Approx(0.0).epsilon(0.01).scale(1.0));
  CHECK(std::abs(sum / n) < 0.01);
  CHECK(sumsq / n == doctest::Approx(1.0).epsilon(0.01));
}

TEST_CASE("Poisson arrival counts match the intensity") {
  SimConfig cfg = single_bucket_config();
  cfg.arrivals.baseline_intensity = 3.0;
  cfg.horizon_days = 10.0;
  double total = 0.0;
  const int paths = 2000;
  for (int i = 0; i < paths; ++i) {
    Rng rng = rng_for_path(cfg.seed, static_cast<std::uint64_t>(i));
    total += static_cast<double>(generate_poisson(cfg, rng).size());
  }
  // Expected count is intensity times horizon, so thirty.
  CHECK(total / paths == doctest::Approx(30.0).epsilon(0.03));
}

TEST_CASE("arrival times are sorted and inside the horizon") {
  SimConfig cfg = single_bucket_config();
  Rng rng = rng_for_path(cfg.seed, 0);
  const std::vector<Arrival> arrivals = generate_poisson(cfg, rng);
  REQUIRE(!arrivals.empty());
  for (std::size_t i = 0; i < arrivals.size(); ++i) {
    CHECK(arrivals[i].time >= 0.0);
    CHECK(arrivals[i].time < cfg.horizon_days);
    CHECK(arrivals[i].size > 0.0);
    if (i > 0) CHECK(arrivals[i].time >= arrivals[i - 1].time);
  }
}

namespace {

// Expected number of events of a Hawkes process with an exponential kernel,
// started with no history, over [0, T]. With n = excitation / decay,
//   E[N_T] = mu T / (1 - n) - mu n (1 - exp(-decay (1 - n) T))
//                             / (decay (1 - n)^2).
// This follows from d/dt E[lambda_t] = decay * mu - (decay - excitation)
// E[lambda_t] and holds only for n below one.
double hawkes_expected_count(double mu, double alpha, double beta, double T) {
  const double n = alpha / beta;
  const double one_minus_n = 1.0 - n;
  return mu * T / one_minus_n -
         mu * n * (1.0 - std::exp(-beta * one_minus_n * T)) /
             (beta * one_minus_n * one_minus_n);
}

double mean_hawkes_count(SimConfig cfg, int paths) {
  double total = 0.0;
  for (int i = 0; i < paths; ++i) {
    Rng rng = rng_for_path(cfg.seed, static_cast<std::uint64_t>(i));
    total += static_cast<double>(generate_hawkes(cfg, rng).size());
  }
  return total / paths;
}

}  // namespace

TEST_CASE("with no excitation the Hawkes process is the Poisson baseline") {
  SimConfig cfg = single_bucket_config();
  cfg.arrival_model = ArrivalModel::Hawkes;
  cfg.arrivals = ArrivalParams{3.0, 0.0, 1.0};
  cfg.horizon_days = 10.0;
  const double mean = mean_hawkes_count(cfg, 4000);
  CHECK(mean == doctest::Approx(30.0).epsilon(0.03));
  CHECK(mean == doctest::Approx(hawkes_expected_count(3.0, 0.0, 1.0, 10.0)).epsilon(0.03));
}

TEST_CASE("Hawkes event counts match the analytic mean") {
  SimConfig cfg = single_bucket_config();
  cfg.arrival_model = ArrivalModel::Hawkes;
  cfg.horizon_days = 20.0;

  SUBCASE("moderate excitation") {
    cfg.arrivals = ArrivalParams{1.0, 0.5, 1.0};
    const double expected = hawkes_expected_count(1.0, 0.5, 1.0, 20.0);
    CHECK(mean_hawkes_count(cfg, 4000) == doctest::Approx(expected).epsilon(0.04));
  }
  SUBCASE("strong excitation and fast decay") {
    cfg.arrivals = ArrivalParams{2.0, 1.5, 2.0};
    const double expected = hawkes_expected_count(2.0, 1.5, 2.0, 20.0);
    CHECK(mean_hawkes_count(cfg, 4000) == doctest::Approx(expected).epsilon(0.04));
  }
}

TEST_CASE("excitation makes arrivals cluster") {
  // Clustering is the reason the Hawkes process is here at all. With the same
  // mean count, a clustered path has a larger variance of counts per day than
  // a Poisson path, whose per day counts are independent.
  auto count_variance = [](SimConfig cfg, int paths) {
    double sum = 0.0, sumsq = 0.0;
    int n = 0;
    for (int p = 0; p < paths; ++p) {
      Rng rng = rng_for_path(cfg.seed, static_cast<std::uint64_t>(p));
      const std::vector<Arrival> arrivals = generate_arrivals(cfg, rng);
      std::vector<int> per_day(static_cast<std::size_t>(cfg.horizon_days), 0);
      for (const Arrival& a : arrivals) ++per_day[static_cast<std::size_t>(a.time)];
      for (int c : per_day) {
        sum += c;
        sumsq += static_cast<double>(c) * c;
        ++n;
      }
    }
    const double mean = sum / n;
    return sumsq / n - mean * mean;
  };

  SimConfig poisson = single_bucket_config();
  poisson.horizon_days = 30.0;
  poisson.arrival_model = ArrivalModel::Poisson;
  // Matched so both processes produce the same expected count: a Hawkes
  // process with branching ratio one half doubles its baseline.
  poisson.arrivals = ArrivalParams{2.0, 0.0, 1.0};

  SimConfig hawkes = poisson;
  hawkes.arrival_model = ArrivalModel::Hawkes;
  hawkes.arrivals = ArrivalParams{1.0, 0.5, 1.0};

  CHECK(count_variance(hawkes, 1000) > 1.5 * count_variance(poisson, 1000));
}

TEST_CASE("validate refuses a Hawkes process that explodes") {
  SimConfig cfg = single_bucket_config();
  cfg.arrival_model = ArrivalModel::Hawkes;
  cfg.arrivals = ArrivalParams{1.0, 1.0, 1.0};  // branching ratio one
  CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  cfg.arrivals = ArrivalParams{1.0, 2.0, 1.0};  // above one
  CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  cfg.arrivals = ArrivalParams{1.0, 0.99, 1.0};
  CHECK_NOTHROW(validate(cfg));
}

TEST_CASE("empirical sizes are resampled from the table only") {
  SimConfig cfg = single_bucket_config();
  cfg.size.empirical = {100.0, 250.0, 900.0};
  Rng rng = rng_for_path(cfg.seed, 0);
  const std::vector<Arrival> arrivals = generate_poisson(cfg, rng);
  REQUIRE(!arrivals.empty());
  int counts[3] = {0, 0, 0};
  for (const Arrival& a : arrivals) {
    const bool known = a.size == 100.0 || a.size == 250.0 || a.size == 900.0;
    CHECK(known);
    if (a.size == 100.0) ++counts[0];
    if (a.size == 250.0) ++counts[1];
    if (a.size == 900.0) ++counts[2];
  }
  // Over enough arrivals every entry should come up, since the table is drawn
  // uniformly with replacement.
  SimConfig longer = cfg;
  longer.horizon_days = 2000.0;
  Rng rng2 = rng_for_path(cfg.seed, 1);
  int seen[3] = {0, 0, 0};
  for (const Arrival& a : generate_poisson(longer, rng2)) {
    if (a.size == 100.0) ++seen[0];
    if (a.size == 250.0) ++seen[1];
    if (a.size == 900.0) ++seen[2];
  }
  CHECK(seen[0] > 0);
  CHECK(seen[1] > 0);
  CHECK(seen[2] > 0);
}

TEST_CASE("validate refuses an empirical size that is not positive") {
  SimConfig cfg = single_bucket_config();
  cfg.size.empirical = {100.0, 0.0};
  CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  cfg.size.empirical = {100.0, -1.0};
  CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  cfg.size.empirical = {100.0, 1.0};
  CHECK_NOTHROW(validate(cfg));
}

TEST_CASE("cash liquidates whole with no cost") {
  Waterfall w({Bucket{"cash", 1000.0, 0.0, 0, 0.0}}, ImpactModel::SquareRoot);
  const double raised = w.raise(400.0, 0.0);
  CHECK(raised == doctest::Approx(400.0));
  CHECK(w.cash() == doctest::Approx(400.0));
  CHECK(w.liquidation_cost() == doctest::Approx(0.0));
  CHECK(w.face_remaining() == doctest::Approx(600.0));
}

TEST_CASE("a haircut costs face value and shows up as liquidation cost") {
  Waterfall w({Bucket{"bill", 1000.0, 0.01, 0, 0.0}}, ImpactModel::SquareRoot);
  const double raised = w.raise(99.0, 0.0);
  CHECK(raised == doctest::Approx(99.0).epsilon(1e-9));
  // Raising 99 at a one percent haircut needs 100 of face.
  CHECK(w.face_remaining() == doctest::Approx(900.0).epsilon(1e-6));
  CHECK(w.liquidation_cost() == doctest::Approx(1.0).epsilon(1e-6));
}

TEST_CASE("lagged proceeds are not cash until they settle") {
  Waterfall w({Bucket{"sgs", 1000.0, 0.0, 2, 0.0}}, ImpactModel::SquareRoot);
  w.raise(500.0, 1.0);
  CHECK(w.cash() == doctest::Approx(0.0));
  CHECK(w.unsettled() == doctest::Approx(500.0));
  w.settle_due(2.0);
  CHECK(w.cash() == doctest::Approx(0.0));
  w.settle_due(3.0);
  CHECK(w.cash() == doctest::Approx(500.0));
  CHECK(w.unsettled() == doctest::Approx(0.0));
}

TEST_CASE("the cheapest bucket is sold first") {
  Waterfall w({Bucket{"costly", 1000.0, 0.05, 0, 0.0},
               Bucket{"cheap", 1000.0, 0.00, 0, 0.0}},
              ImpactModel::SquareRoot);
  w.raise(500.0, 0.0);
  CHECK(w.liquidation_cost() == doctest::Approx(0.0));
  CHECK(w.face_remaining() == doctest::Approx(1500.0).epsilon(1e-6));
}

TEST_CASE("book assets never go negative and cannot be overdrawn") {
  Waterfall w({Bucket{"bill", 100.0, 0.02, 0, 0.1}}, ImpactModel::SquareRoot);
  w.raise(1e9, 0.0);  // ask for far more than the bucket holds
  CHECK(w.face_remaining() >= 0.0);
  CHECK(w.assets_at_book() >= 0.0);
  CHECK_THROWS_AS(w.pay(w.cash() + 1.0), std::logic_error);
}

TEST_CASE("a fixed seed gives an identical path") {
  const SimConfig cfg = single_bucket_config();
  const PathResult a = run_path(cfg, 3);
  const PathResult b = run_path(cfg, 3);
  // Exact equality, not an approximation. A seeded path must reproduce bit
  // for bit, so any tolerance here would hide the bug this test exists for.
  CHECK(a.total_demand == b.total_demand);
  CHECK(a.total_paid == b.total_paid);
  CHECK(a.peak_unmet == b.peak_unmet);
  CHECK(a.arrivals == b.arrivals);
  CHECK(a.breached == b.breached);
}

TEST_CASE("a path does not depend on how many paths are run") {
  SimConfig cfg = single_bucket_config();
  cfg.paths = 4;
  const std::vector<PathResult> few = run_paths(cfg);
  cfg.paths = 64;
  const std::vector<PathResult> many = run_paths(cfg);
  for (std::size_t i = 0; i < few.size(); ++i) {
    CHECK(few[i].total_demand == many[i].total_demand);
    CHECK(few[i].total_paid == many[i].total_paid);
    CHECK(few[i].arrivals == many[i].arrivals);
  }
}

TEST_CASE("an unbreakable reserve meets every redemption") {
  SimConfig cfg = single_bucket_config();
  cfg.buckets = {Bucket{"cash", 1e12, 0.0, 0, 0.0}};
  const PathResult r = run_path(cfg, 1);
  CHECK(!r.breached);
  CHECK(r.total_paid == doctest::Approx(r.total_demand).epsilon(1e-9));
  CHECK(r.peak_unmet == doctest::Approx(0.0));
}

TEST_CASE("a reserve of nothing breaches at the window") {
  SimConfig cfg = single_bucket_config();
  cfg.arrivals.baseline_intensity = 50.0;
  cfg.size = SizeDist{12.0, 0.1};
  cfg.buckets = {Bucket{"cash", 1.0, 0.0, 0, 0.0}};
  const PathResult r = run_path(cfg, 1);
  CHECK(r.breached);
  CHECK(r.time_to_first_breach > 0.0);
  CHECK(r.time_to_first_breach <= cfg.horizon_days + cfg.redemption_window_days);
  CHECK(r.peak_unmet > 0.0);
}

TEST_CASE("paying out never exceeds demand") {
  SimConfig cfg = single_bucket_config();
  cfg.paths = 200;
  for (const PathResult& r : run_paths(cfg)) {
    CHECK(r.total_paid <= r.total_demand + 1e-6);
  }
}

TEST_CASE("validate rejects configurations it cannot simulate") {
  SimConfig cfg = single_bucket_config();
  SUBCASE("no circulation") {
    cfg.circulation = 0.0;
    CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  }
  SUBCASE("no buckets") {
    cfg.buckets.clear();
    CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  }
  SUBCASE("step longer than horizon") {
    cfg.step_days = 100.0;
    CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  }
  SUBCASE("negative window") {
    cfg.redemption_window_days = -1.0;
    CHECK_THROWS_AS(validate(cfg), std::invalid_argument);
  }
}
