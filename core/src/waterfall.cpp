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

Waterfall::Waterfall(const std::vector<Bucket>& buckets, ImpactModel impact,
                     double impact_half_life_days)
    : buckets_(buckets), half_life_(impact_half_life_days), impact_(impact) {
  if (!(impact_half_life_days >= 0.0))
    throw std::invalid_argument("impact_half_life_days must not be negative");
  pressure_.assign(buckets.size(), 0.0);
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

void Waterfall::decay_pressure(double elapsed_days) {
  if (half_life_ <= 0.0 || elapsed_days <= 0.0) return;
  const double keep = std::pow(0.5, elapsed_days / half_life_);
  for (double& p : pressure_) p *= keep;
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
  // The whole sale is priced at the impact of recent pressure plus its own
  // size. With no pressure this is the impact of the sale alone.
  const double fraction = pressure_[i] + face / b.notional;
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
  // With pressure p and x the share sold now, proceeds per unit of notional are
  // x (H - k g(p + x)). Square root: setting the derivative to zero gives
  // 3k s^2 - 2H s - k p = 0 with s = sqrt(p + x). Linear: x = (H - k p) / 2k.
  // At p = 0 both reduce to the turning points used before pressure existed.
  const double headroom = 1.0 - haircut_for(i);
  const double p = pressure_[i];
  double share = 0.0;
  if (impact_ == ImpactModel::SquareRoot) {
    if (p <= 0.0) {
      share = std::pow(2.0 * headroom / (3.0 * b.impact_k), 2.0);
    } else {
      const double s = (2.0 * headroom +
                        std::sqrt(4.0 * headroom * headroom + 12.0 * b.impact_k * b.impact_k * p)) /
                       (6.0 * b.impact_k);
      share = std::max(0.0, s * s - p);
    }
  } else {
    share = std::max(0.0, (headroom - b.impact_k * p) / (2.0 * b.impact_k));
  }
  return std::min(remaining_[i], b.notional * share);
}

Waterfall::Sale Waterfall::size_sale(std::size_t i, double target) const {
  const double cap = max_useful_face(i);
  if (cap <= kEps || target <= 0.0) return Sale{};
  const double cap_proceeds = proceeds_for(i, cap);
  if (cap_proceeds <= target) return Sale{cap, cap_proceeds};

  // Proceeds are increasing and concave in face up to cap, so Newton started at
  // or left of the root climbs to it without overshooting, and quadratically.
  // target / (1 - haircut) ignores impact and is therefore such a start. The
  // numpy reference still bisects, so the two implementations reach the same
  // sale by different algorithms.
  const Bucket& b = buckets_[i];
  const double headroom = 1.0 - haircut_for(i);
  double face = target / headroom;
  if (b.impact_k > 0.0) {
    const double p = pressure_[i];
    for (int iter = 0; iter < 60; ++iter) {
      const double x = face / b.notional;
      const double fraction = p + x;
      const double impact = impact_ == ImpactModel::SquareRoot
                                ? b.impact_k * std::sqrt(fraction)
                                : b.impact_k * fraction;
      // d/dface of face (H - k g(p + x)) is H - k g(p + x) - k x g'(p + x).
      const double marginal = impact_ == ImpactModel::SquareRoot
                                  ? (fraction > 0.0 ? 0.5 * impact * x / fraction : 0.0)
                                  : b.impact_k * x;
      const double slope = headroom - impact - marginal;
      const double gap = target - face * (headroom - impact);
      if (gap <= 1e-13 * target || slope <= 0.0) break;
      face = std::min(cap, face + gap / slope);
    }
  }
  face = std::min(face, cap);
  return Sale{face, proceeds_for(i, face)};
}

double Waterfall::raise(double target, double now) {
  std::vector<double> settles_at;
  settles_at.reserve(buckets_.size());
  for (const Bucket& b : buckets_) settles_at.push_back(now + static_cast<double>(b.lag_days));
  return raise(target, now, settles_at);
}

double Waterfall::raise(double target, double now, const std::vector<double>& settles_at) {
  (void)now;
  double raised = 0.0;
  double want = target;
  // Each asset is sold at most once in a raise. A sale is already sized to the
  // most it can usefully raise, so selling the same asset again in the same raise
  // would only split one sale into pieces priced as if apart.
  std::vector<char> sold(buckets_.size(), 0);
  while (want > kEps) {
    // Cheapest first by the unit cost of raising what is still wanted.
    // A shorter settlement lag breaks a tie, since the same cost paid sooner
    // is always better for meeting a redemption window.
    std::size_t best = buckets_.size();
    double best_cost = std::numeric_limits<double>::infinity();
    Sale best_sale{};
    for (std::size_t i = 0; i < buckets_.size(); ++i) {
      if (remaining_[i] <= kEps || sold[i]) continue;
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
    sold[best] = 1;

    // Pressure builds within one raise even with no memory between days, so an
    // asset cannot be sold in chunks each priced as if it were the only sale.
    if (buckets_[best].notional > 0.0)
      pressure_[best] += best_sale.face / buckets_[best].notional;
    remaining_[best] -= best_sale.face;
    if (remaining_[best] < kEps) remaining_[best] = 0.0;
    liquidation_cost_ += best_sale.face - best_sale.proceeds;
    raised += best_sale.proceeds;
    want -= best_sale.proceeds;

    if (buckets_[best].lag_days == 0) {
      cash_ += best_sale.proceeds;
    } else {
      pending_.push_back(Pending{best_sale.proceeds, settles_at[best]});
    }
  }
  // With no memory the pressure lasts only for this raise.
  if (half_life_ <= 0.0) std::fill(pressure_.begin(), pressure_.end(), 0.0);
  return raised;
}

void Waterfall::pay(double amount) {
  if (amount <= 0.0) return;
  if (amount > cash_ + kEps) throw std::logic_error("paid more than settled cash");
  cash_ = std::max(0.0, cash_ - amount);
}

}  // namespace pegstress
