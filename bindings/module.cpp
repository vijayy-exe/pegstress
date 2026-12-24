#include <cmath>
#include <stdexcept>
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <limits>
#include <string>
#include <utility>
#include <vector>

#include "pegstress/arrivals.hpp"
#include "pegstress/engine.hpp"
#include "pegstress/types.hpp"

namespace py = pybind11;
using namespace pegstress;

namespace {

// Path results as columns rather than objects. A hundred thousand Python
// objects cost more to build than the simulation itself, and every consumer in
// the Python package wants arrays anyway.
py::dict run_paths_arrays(const SimConfig& cfg) {
  std::vector<PathResult> results;
  {
    py::gil_scoped_release release;
    results = run_paths(cfg);
  }
  const std::size_t n = results.size();

  py::array_t<double> breach_time(n), peak_unmet(n), coverage(n), cost(n), demand(n), paid(n),
      multiplier(n), min_price(n), below_peg(n), overdue(n);
  py::array_t<bool> breached(n);
  py::array_t<std::uint64_t> arrivals(n), admitted(n);

  auto bt = breach_time.mutable_unchecked<1>();
  auto pu = peak_unmet.mutable_unchecked<1>();
  auto cv = coverage.mutable_unchecked<1>();
  auto ct = cost.mutable_unchecked<1>();
  auto dm = demand.mutable_unchecked<1>();
  auto pd = paid.mutable_unchecked<1>();
  auto br = breached.mutable_unchecked<1>();
  auto ar = arrivals.mutable_unchecked<1>();
  auto ad = admitted.mutable_unchecked<1>();
  auto mx = multiplier.mutable_unchecked<1>();
  auto mp = min_price.mutable_unchecked<1>();
  auto bp = below_peg.mutable_unchecked<1>();
  auto od = overdue.mutable_unchecked<1>();

  for (std::size_t i = 0; i < n; ++i) {
    const PathResult& r = results[i];
    bt(i) = r.breached ? r.time_to_first_breach
                       : std::numeric_limits<double>::quiet_NaN();
    pu(i) = r.peak_unmet;
    mx(i) = r.peak_intensity_multiplier;
    mp(i) = r.min_market_price;
    bp(i) = r.days_below_peg;
    od(i) = r.peak_overdue;
    cv(i) = r.terminal_par_coverage;
    ct(i) = r.liquidation_cost;
    dm(i) = r.total_demand;
    pd(i) = r.total_paid;
    br(i) = r.breached;
    ar(i) = r.arrivals;
    ad(i) = r.arrivals_admitted;
  }

  py::dict out;
  out["breached"] = breached;
  out["time_to_first_breach"] = breach_time;
  out["peak_unmet"] = peak_unmet;
  out["terminal_par_coverage"] = coverage;
  out["liquidation_cost"] = cost;
  out["total_demand"] = demand;
  out["peak_intensity_multiplier"] = multiplier;
  out["min_market_price"] = min_price;
  out["days_below_peg"] = below_peg;
  out["peak_overdue"] = overdue;
  out["total_paid"] = paid;
  out["arrivals"] = arrivals;
  out["arrivals_admitted"] = admitted;
  return out;
}

}  // namespace

PYBIND11_MODULE(_core, m) {
  m.doc() =
      "pegstress simulation core. Unofficial. Models a MAS consultation draft "
      "that is not law and is not endorsed by MAS.";

  py::enum_<ArrivalModel>(m, "ArrivalModel")
      .value("Poisson", ArrivalModel::Poisson)
      .value("Hawkes", ArrivalModel::Hawkes)
      .value("Schedule", ArrivalModel::Schedule);

  py::enum_<ImpactModel>(m, "ImpactModel")
      .value("SquareRoot", ImpactModel::SquareRoot)
      .value("Linear", ImpactModel::Linear);

  py::class_<Bucket>(m, "Bucket")
      .def(py::init<>())
      .def(py::init([](std::string name, double notional, double haircut, int lag_days,
                       double impact_k, double reflexive, bool at_risk) {
             Bucket b;
             b.at_risk = at_risk;
             b.name = std::move(name);
             b.notional = notional;
             b.haircut = haircut;
             b.lag_days = lag_days;
             b.impact_k = impact_k;
             b.reflexive = reflexive;
             return b;
           }),
           py::arg("name") = "", py::arg("notional") = 0.0, py::arg("haircut") = 0.0,
           py::arg("lag_days") = 0, py::arg("impact_k") = 0.0, py::arg("reflexive") = 0.0,
           py::arg("at_risk") = false)
      .def_readwrite("name", &Bucket::name)
      .def_readwrite("notional", &Bucket::notional)
      .def_readwrite("haircut", &Bucket::haircut)
      .def_readwrite("lag_days", &Bucket::lag_days)
      .def_readwrite("impact_k", &Bucket::impact_k)
      .def_readwrite("reflexive", &Bucket::reflexive)
      .def_readwrite("at_risk", &Bucket::at_risk);

  py::class_<SizeDist>(m, "SizeDist")
      .def(py::init([](double mu, double sigma, std::vector<double> empirical) {
             return SizeDist{mu, sigma, std::move(empirical)};
           }),
           py::arg("mu") = 0.0, py::arg("sigma") = 1.0,
           py::arg("empirical") = std::vector<double>{})
      .def_readwrite("mu", &SizeDist::mu)
      .def_readwrite("sigma", &SizeDist::sigma)
      .def_readwrite("empirical", &SizeDist::empirical);

  py::class_<ArrivalParams>(m, "ArrivalParams")
      .def(py::init([](double baseline_intensity, double excitation, double decay,
                       double front_load, std::vector<double> schedule_amounts) {
             return ArrivalParams{baseline_intensity, excitation, decay, front_load,
                                  std::move(schedule_amounts)};
           }),
           py::arg("baseline_intensity") = 0.0, py::arg("excitation") = 0.0,
           py::arg("decay") = 1.0, py::arg("front_load") = 0.0,
           py::arg("schedule_amounts") = std::vector<double>{})
      .def_readwrite("schedule_amounts", &ArrivalParams::schedule_amounts)
      .def_readwrite("baseline_intensity", &ArrivalParams::baseline_intensity)
      .def_readwrite("excitation", &ArrivalParams::excitation)
      .def_readwrite("decay", &ArrivalParams::decay)
      .def_readwrite("front_load", &ArrivalParams::front_load);

  py::enum_<FeedbackDriver>(m, "FeedbackDriver")
      .value("CoverageBook", FeedbackDriver::CoverageBook)
      .value("PegDeviation", FeedbackDriver::PegDeviation)
      .value("MarketPrice", FeedbackDriver::MarketPrice);

  py::class_<FeedbackParams>(m, "FeedbackParams")
      .def(py::init([](double coverage_sensitivity, double reference_coverage,
                       double depletion, FeedbackDriver driver, double lag_days) {
             FeedbackParams f;
             f.coverage_sensitivity = coverage_sensitivity;
             f.reference_coverage = reference_coverage;
             f.depletion = depletion;
             f.driver = driver;
             f.lag_days = lag_days;
             return f;
           }),
           py::arg("coverage_sensitivity") = 0.0, py::arg("reference_coverage") = 0.0,
           py::arg("depletion") = 0.0,
           py::arg("driver") = FeedbackDriver::CoverageBook, py::arg("lag_days") = 0.0)
      .def_readwrite("lag_days", &FeedbackParams::lag_days)
      .def_readwrite("driver", &FeedbackParams::driver)
      .def_readwrite("coverage_sensitivity", &FeedbackParams::coverage_sensitivity)
      .def_readwrite("reference_coverage", &FeedbackParams::reference_coverage)
      .def_readwrite("depletion", &FeedbackParams::depletion);

  py::class_<HolderParams>(m, "HolderParams")
      .def(py::init([](double direct_share) {
             HolderParams h;
             h.direct_share = direct_share;
             return h;
           }),
           py::arg("direct_share") = 1.0)
      .def_readwrite("direct_share", &HolderParams::direct_share);

  py::class_<MarketParams>(m, "MarketParams")
      .def(py::init([](double required_return_pa, double writedown, double fear_premium) {
             MarketParams p;
             p.required_return_pa = required_return_pa;
             p.writedown = writedown;
             p.fear_premium = fear_premium;
             return p;
           }),
           py::arg("required_return_pa") = 0.0, py::arg("writedown") = 0.0,
           py::arg("fear_premium") = 0.0)
      .def_readwrite("required_return_pa", &MarketParams::required_return_pa)
      .def_readwrite("writedown", &MarketParams::writedown)
      .def_readwrite("fear_premium", &MarketParams::fear_premium)
      .def_readwrite("doubt_until_day", &MarketParams::doubt_until_day);

  py::class_<CalendarParams>(m, "CalendarParams")
      .def(py::init([](bool business_days, int start_weekday, std::vector<int> holidays) {
             return CalendarParams{business_days, start_weekday, std::move(holidays)};
           }),
           py::arg("business_days") = false, py::arg("start_weekday") = 0,
           py::arg("holidays") = std::vector<int>{})
      .def_readwrite("business_days", &CalendarParams::business_days)
      .def_readwrite("start_weekday", &CalendarParams::start_weekday)
      .def_readwrite("holidays", &CalendarParams::holidays);

  py::class_<SimConfig>(m, "SimConfig")
      .def(py::init<>())
      .def_readwrite("circulation", &SimConfig::circulation)
      .def_readwrite("redemption_window_days", &SimConfig::redemption_window_days)
      .def_readwrite("horizon_days", &SimConfig::horizon_days)
      .def_readwrite("step_days", &SimConfig::step_days)
      .def_readwrite("arrival_model", &SimConfig::arrival_model)
      .def_readwrite("arrivals", &SimConfig::arrivals)
      .def_readwrite("size", &SimConfig::size)
      .def_readwrite("buckets", &SimConfig::buckets)
      .def_readwrite("impact", &SimConfig::impact)
      .def_readwrite("impact_half_life_days", &SimConfig::impact_half_life_days)
      .def_readwrite("feedback", &SimConfig::feedback)
      .def_readwrite("holders", &SimConfig::holders)
      .def_readwrite("market", &SimConfig::market)
      .def_readwrite("calendar", &SimConfig::calendar)
      .def_readwrite("depeg_threshold", &SimConfig::depeg_threshold)
      .def_readwrite("seed", &SimConfig::seed)
      .def_readwrite("paths", &SimConfig::paths)
      .def_readwrite("threads", &SimConfig::threads);

  py::class_<PathResult>(m, "PathResult")
      .def_readonly("breached", &PathResult::breached)
      .def_readonly("time_to_first_breach", &PathResult::time_to_first_breach)
      .def_readonly("peak_unmet", &PathResult::peak_unmet)
      .def_readonly("terminal_par_coverage", &PathResult::terminal_par_coverage)
      .def_readonly("liquidation_cost", &PathResult::liquidation_cost)
      .def_readonly("total_demand", &PathResult::total_demand)
      .def_readonly("total_paid", &PathResult::total_paid)
      .def_readonly("arrivals", &PathResult::arrivals)
      .def_readonly("arrivals_admitted", &PathResult::arrivals_admitted)
      .def_readonly("peak_intensity_multiplier", &PathResult::peak_intensity_multiplier)
      .def_readonly("min_market_price", &PathResult::min_market_price)
      .def_readonly("days_below_peg", &PathResult::days_below_peg)
      .def_readonly("peak_overdue", &PathResult::peak_overdue);

  py::class_<StepRecord>(m, "StepRecord")
      .def_readonly("time", &StepRecord::time)
      .def_readonly("cash", &StepRecord::cash)
      .def_readonly("unsettled", &StepRecord::unsettled)
      .def_readonly("face_remaining", &StepRecord::face_remaining)
      .def_readonly("outstanding", &StepRecord::outstanding)
      .def_readonly("paid_cumulative", &StepRecord::paid_cumulative)
      .def_readonly("liabilities", &StepRecord::liabilities)
      .def_readonly("par_coverage", &StepRecord::par_coverage)
      .def_readonly("liquidation_cost_cumulative",
                    &StepRecord::liquidation_cost_cumulative)
      .def_readonly("intensity_multiplier", &StepRecord::intensity_multiplier)
      .def_readonly("market_price", &StepRecord::market_price)
      .def_readonly("overdue", &StepRecord::overdue)
      .def_readonly("demand_cumulative", &StepRecord::demand_cumulative);

  py::class_<PathTrace>(m, "PathTrace")
      .def_readonly("result", &PathTrace::result)
      .def_readonly("steps", &PathTrace::steps);

  py::class_<Arrival>(m, "Arrival")
      .def_readonly("time", &Arrival::time)
      .def_readonly("size", &Arrival::size);

  m.def("validate", &validate, py::arg("config"));
  m.def("run_path", &run_path, py::arg("config"), py::arg("path_index"));
  m.def("run_path_traced", &run_path_traced, py::arg("config"), py::arg("path_index"));
  m.def("run_paths", &run_paths, py::arg("config"));
  m.def("run_paths_arrays", &run_paths_arrays, py::arg("config"));

  // Arrival generation for every path without leaving C++, so that timing it
  // measures the process and not the cost of building Python objects.
  m.def(
      "arrival_totals",
      [](const SimConfig& cfg) {
        py::array_t<std::uint64_t> counts(cfg.paths);
        py::array_t<double> totals(cfg.paths);
        auto c = counts.mutable_unchecked<1>();
        auto t = totals.mutable_unchecked<1>();
        for (std::uint64_t i = 0; i < cfg.paths; ++i) {
          Rng rng = rng_for_path(cfg.seed, i);
          const auto arrivals = generate_arrivals(cfg, rng);
          double total = 0.0;
          for (const Arrival& a : arrivals) total += a.size;
          c(i) = arrivals.size();
          t(i) = total;
        }
        return py::make_tuple(counts, totals);
      },
      py::arg("config"));

  // Importance sampling weights. Paths are run from `proposal`, a copy of
  // `target` whose baseline and excitation are both multiplied by one factor s
  // and whose lognormal sizes may have other parameters. Because the proposal
  // intensity is then s times the target intensity on every history, the
  // likelihood ratio of a path's arrival times is exactly
  //   s^-N exp((s - 1) Lambda(T)),
  // with Lambda the target compensator over the horizon, times the ratio of
  // size densities. This is estimator code, not engine behaviour: no engine
  // changes, and the paths are those run_paths gives for `proposal`.
  m.def(
      "importance_log_weights",
      [](const SimConfig& target, const SimConfig& proposal) {
        validate(target);
        validate(proposal);
        const auto& ta = target.arrivals;
        const auto& pa = proposal.arrivals;
        if (target.arrival_model == ArrivalModel::Schedule ||
            proposal.arrival_model != target.arrival_model)
          throw std::invalid_argument("importance sampling needs the same random arrival model");
        if (target.feedback.coverage_sensitivity != 0.0 || target.feedback.depletion != 0.0 ||
            proposal.feedback.coverage_sensitivity != 0.0 || proposal.feedback.depletion != 0.0)
          throw std::invalid_argument("importance sampling does not support feedback");
        // Empirical sizes are allowed only when both use the same table, so the
        // size ratio is exactly one and only the timing is tilted.
        const bool empirical = !target.size.empirical.empty();
        if (empirical != !proposal.size.empirical.empty() ||
            (empirical && target.size.empirical != proposal.size.empirical))
          throw std::invalid_argument(
              "importance sampling needs lognormal sizes, or the same empirical table");
        if (!(ta.baseline_intensity > 0.0) || pa.decay != ta.decay)
          throw std::invalid_argument("proposal must share the decay and have a baseline");
        const double s = pa.baseline_intensity / ta.baseline_intensity;
        const bool hawkes = target.arrival_model == ArrivalModel::Hawkes;
        if (hawkes && std::abs(pa.excitation - s * ta.excitation) > 1e-12 * (1.0 + ta.excitation))
          throw std::invalid_argument("proposal excitation must be s times the target's");
        if (proposal.horizon_days != target.horizon_days || proposal.seed != target.seed)
          throw std::invalid_argument("proposal must share the horizon and seed");
        const double T = target.horizon_days;
        const double mu = ta.baseline_intensity, alpha = hawkes ? ta.excitation : 0.0;
        const double beta = ta.decay;
        const double m0 = target.size.mu, s0 = target.size.sigma;
        const double m1 = proposal.size.mu, s1 = proposal.size.sigma;
        if (!empirical && (s0 <= 0.0 || s1 <= 0.0))
          throw std::invalid_argument("importance sampling needs a size sigma above zero");
        py::array_t<double> out(proposal.paths);
        auto w = out.mutable_unchecked<1>();
        for (std::uint64_t i = 0; i < proposal.paths; ++i) {
          Rng rng = rng_for_path(proposal.seed, i);
          const auto arrivals = generate_arrivals(proposal, rng);
          double compensator = mu * T;
          double log_size = 0.0;
          for (const Arrival& a : arrivals) {
            if (alpha > 0.0) compensator += alpha / beta * (1.0 - std::exp(-beta * (T - a.time)));
            if (empirical) continue;
            const double lx = std::log(a.size);
            const double z0 = (lx - m0) / s0, z1 = (lx - m1) / s1;
            log_size += -std::log(s0) - 0.5 * z0 * z0 + std::log(s1) + 0.5 * z1 * z1;
          }
          const double n = static_cast<double>(arrivals.size());
          w(i) = -n * std::log(s) + (s - 1.0) * compensator + log_size;
        }
        return out;
      },
      py::arg("target"), py::arg("proposal"));

  // Exposed so the arrival process can be tested directly against the numpy
  // reference without going through a whole path.
  m.def(
      "sample_arrivals",
      [](const SimConfig& cfg, std::uint64_t path_index) {
        Rng rng = rng_for_path(cfg.seed, path_index);
        return generate_arrivals(cfg, rng);
      },
      py::arg("config"), py::arg("path_index"));
}
