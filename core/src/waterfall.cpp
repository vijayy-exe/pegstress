#include "pegstress/waterfall.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace pegstress {
namespace {

// Amounts below this are treated as zero. Reserves are quoted in currency
// units and paths run for weeks, so rounding at a millionth of a unit cannot
// change a result but does stop the solver chasing its own error.
constexpr double kEps = 1e-6;

}  // namespace

Waterfall::Waterfall(const std::vector<Bucket>& buckets, ImpactModel impact)
    : buckets_(buckets), impact_(impact) {
  remaining_.reserve(buckets_.size());
  for (const Bucket& b : buckets_) {
    if (b.notional < 0.0) throw std::invalid_argument("bucket notional is negative");
    if (b.haircut < 0.0 || b.haircut >= 1.0)
      throw std::invalid_argument("bucket haircut must be in [0, 1)");
    if (b.impact_k < 0.0) throw std::invalid_argument("impact_k is negative");
    if (b.reflexive < 0.0) throw std::invalid_argument("reflexive is negative");
    if (b.lag_days < 0) throw std::invalid_argument("lag_days is negative");
    remaining_.push_back(b.notional);
  }
}

double Waterfall::unsettled() const {
  double total = 0.0;
  for (const Pending& p : pending_) total += p.amount;
  return total;
}

double Waterfall::face_remaining() const {
  double total = 0.0;
  for (double r : remaining_) total += r;
  return total;
}

double Waterfall::assets_at_book() const {
  return cash_ + unsettled() + face_remaining();
}

double Waterfall::assets_at_liquidation_value() const {
  double total = cash_ + unsettled();
  for (std::size_t i = 0; i < buckets_.size(); ++i) {
    // Past max_useful_face, selling more raises less, so a holder cannot do
    // better than stopping there. Valuing the remainder above that point would
    // credit the reserve with proceeds nobody could realise.
    const double sellable = std::min(remaining_[i], max_useful_face(i));
    total += proceeds_for(i, sellable);
  }
  return total;
}

double Waterfall::assets_at_market_value(double writedown) const {
  // Book value with the market's doubt applied, not forced sale value.
  //
  // Valuing the whole book at what dumping all of it would fetch would put the
  // price below par on an untroubled issuer, which is wrong: a holder redeeming
  // a modest amount is paid par, and the cost of selling everything is not a
  // cost anyone is paying. Liquidation cost already reaches this figure the only
  // way it should, by reducing cash and remaining face as sales actually happen.
  const double keep = 1.0 - std::min(1.0, std::max(0.0, writedown));
  double total = cash_ + unsettled();
  for (std::size_t i = 0; i < buckets_.size(); ++i) {
    total += buckets_[i].at_risk ? remaining_[i] * keep : remaining_[i];
  }
  return total;
}

void Waterfall::settle_due(double now) {
  double credited = 0.0;
  auto it = std::remove_if(pending_.begin(), pending_.end(),
                           [&](const Pending& p) {
                             if (p.settles_at <= now + kEps) {
                               credited += p.amount;
                               return true;
                             }
                             return false;
                           });
  pending_.erase(it, pending_.end());
  cash_ += credited;
}

void Waterfall::set_stress(double stress) {
  stress_ = std::min(1.0, std::max(0.0, stress));
}

double Waterfall::haircut_for(std::size_t i) const {
  const Bucket& b = buckets_[i];
  // Capped just below one. At one the bucket raises nothing and
  // max_useful_face would divide by a zero headroom.
  return std::min(0.999999, b.haircut + b.reflexive * stress_);
}

double Waterfall::proceeds_for(std::size_t i, double face) const {
  const Bucket& b = buckets_[i];
  if (face <= 0.0 || b.notional <= 0.0) return 0.0;
  const double fraction = face / b.notional;
  const double impact = impact_ == ImpactModel::SquareRoot
                            ? b.impact_k * std::sqrt(fraction)
                            : b.impact_k * fraction;
  const double unit = 1.0 - haircut_for(i) - impact;
  return unit > 0.0 ? face * unit : 0.0;
}

double Waterfall::max_useful_face(std::size_t i) const {
  // Past this point the impact term grows faster than the extra face raises,
  // so selling more brings in less. Derived by setting the derivative of
  // proceeds_for to zero.
  const Bucket& b = buckets_[i];
  if (b.impact_k <= 0.0) return remaining_[i];
  const double headroom = 1.0 - haircut_for(i);
  const double turning = impact_ == ImpactModel::SquareRoot
                             ? b.notional * std::pow(2.0 * headroom / (3.0 * b.impact_k), 2.0)
                             : b.notional * headroom / (2.0 * b.impact_k);
  return std::min(remaining_[i], turning);
}

Waterfall::Sale Waterfall::size_sale(std::size_t i, double target) const {
  const double cap = max_useful_face(i);
  if (cap <= kEps || target <= 0.0) return Sale{};
  const double cap_proceeds = proceeds_for(i, cap);
  if (cap_proceeds <= target) return Sale{cap, cap_proceeds};

  // Proceeds rise monotonically in face up to cap, so bisect for the face that
  // raises exactly the target. The loop stops as soon as the bracket is tight
  // relative to the target rather than running a fixed count, since this is the
  // inner loop of the whole simulation.
  double lo = 0.0;
  double hi = cap;
  const double tolerance = 1e-12 * std::max(target, 1.0);
  for (int iter = 0; iter < 80 && hi - lo > tolerance; ++iter) {
    const double mid = 0.5 * (lo + hi);
    if (proceeds_for(i, mid) < target) {
      lo = mid;
    } else {
      hi = mid;
    }
  }
  return Sale{hi, proceeds_for(i, hi)};
}

double Waterfall::raise(double target, double now) {
  double raised = 0.0;
  double want = target;
  while (want > kEps) {
    // Cheapest first by the unit cost of raising what is still wanted.
    // A shorter settlement lag breaks a tie, since the same cost paid sooner
    // is always better for meeting a redemption window.
    std::size_t best = buckets_.size();
    double best_cost = std::numeric_limits<double>::infinity();
    Sale best_sale{};
    for (std::size_t i = 0; i < buckets_.size(); ++i) {
      if (remaining_[i] <= kEps) continue;
      const Sale sale = size_sale(i, want);
      if (sale.proceeds <= kEps) continue;
      const double unit_cost = (sale.face - sale.proceeds) / sale.face;
      const bool cheaper = unit_cost < best_cost - 1e-12;
      const bool tie_shorter_lag =
          std::abs(unit_cost - best_cost) <= 1e-12 && best < buckets_.size() &&
          buckets_[i].lag_days < buckets_[best].lag_days;
      if (cheaper || tie_shorter_lag) {
        best = i;
        best_cost = unit_cost;
        best_sale = sale;
      }
    }
    if (best == buckets_.size()) break;  // nothing left that raises anything

    remaining_[best] -= best_sale.face;
    if (remaining_[best] < kEps) remaining_[best] = 0.0;
    liquidation_cost_ += best_sale.face - best_sale.proceeds;
    raised += best_sale.proceeds;
    want -= best_sale.proceeds;

    if (buckets_[best].lag_days == 0) {
      cash_ += best_sale.proceeds;
    } else {
      pending_.push_back(
          Pending{best_sale.proceeds, now + static_cast<double>(buckets_[best].lag_days)});
    }
  }
  return raised;
}

void Waterfall::pay(double amount) {
  if (amount <= 0.0) return;
  if (amount > cash_ + kEps) throw std::logic_error("paid more than settled cash");
  cash_ = std::max(0.0, cash_ - amount);
}

}  // namespace pegstress
