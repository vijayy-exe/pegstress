#pragma once

#include <vector>

#include "pegstress/types.hpp"

namespace pegstress {

// The reserve side of one path: what is left in each bucket, what cash has
// settled, and what has been sold but not yet settled.
//
// Cash is not a special case. A cash holding is a bucket with no haircut, no
// price impact and no settlement lag, so the cheapest first rule picks it
// before anything else on its own.
class Waterfall {
 public:
  Waterfall(const std::vector<Bucket>& buckets, ImpactModel impact,
            double impact_half_life_days = 0.0);

  // Let the price impact of earlier sales fade over elapsed days. Does nothing
  // when the half life is zero, because then no pressure is ever kept.
  void decay_pressure(double elapsed_days);
  double pressure(std::size_t i) const { return pressure_[i]; }

  // Move proceeds whose settlement date has arrived into settled cash.
  void settle_due(double now);

  // Sell assets to raise up to target of proceeds. Returns the proceeds
  // raised, settled and unsettled together. Proceeds from a bucket with no
  // lag are available to pay out in the same step.
  double raise(double target, double now);

  // As above, with the settlement date of each bucket given by the caller, one
  // entry a bucket, which is how a business day calendar reaches a sale.
  double raise(double target, double now, const std::vector<double>& settles_at);

  // Take amount out of settled cash to pay redemptions.
  void pay(double amount);

  // Set the stress level, in [0, 1], that widens every bucket's haircut by its
  // reflexive coefficient. The engine sets it once a step from the same measure
  // the feedback driver reads, so the asset side and the arrival side respond
  // to the same thing.
  void set_stress(double stress);
  double stress() const { return stress_; }

  double cash() const { return cash_; }
  double unsettled() const;
  double face_remaining() const;

  // Face value sold minus proceeds received, over the path so far.
  double liquidation_cost() const { return liquidation_cost_; }

  // Cash, proceeds in flight and remaining face value at book. Book value is
  // deliberate: coverage is measured against par, and marking the remainder at
  // its forced sale value would double count the cost of a sale not yet made.
  double assets_at_book() const;

  // Cash, proceeds in flight, and what the remaining face would actually fetch
  // if all of it were sold now, haircuts and price impact included. This is the
  // arbitrage bound on what a holder could get, and unlike book value it falls
  // the moment a sale becomes necessary rather than after it settles. The peg
  // deviation driver uses it for exactly that reason.
  double assets_at_liquidation_value() const;

  // Book value as the secondary market sees it: assets flagged at_risk are
  // written down by `writedown`, everything else counts at face. The issuer's
  // own accounting is unaffected, which is the point. A writedown of zero gives
  // the same answer as assets_at_book.
  double assets_at_market_value(double writedown) const;

 private:
  struct Pending {
    double amount = 0.0;
    double settles_at = 0.0;
  };

  // Face value that must be sold from bucket i to raise target proceeds, and
  // the proceeds that face actually raises. Capped by what is left and by the
  // point past which selling more raises less.
  struct Sale {
    double face = 0.0;
    double proceeds = 0.0;
  };
  Sale size_sale(std::size_t i, double target) const;
  double proceeds_for(std::size_t i, double face) const;
  double max_useful_face(std::size_t i) const;

  std::vector<Bucket> buckets_;
  std::vector<double> remaining_;
  // Share of each bucket's opening face sold recently, decayed by the half life.
  std::vector<double> pressure_;
  double half_life_ = 0.0;
  std::vector<Pending> pending_;
  // The haircut on bucket i at the current stress level, capped below one.
  double haircut_for(std::size_t i) const;

  ImpactModel impact_;
  double stress_ = 0.0;
  double cash_ = 0.0;
  double liquidation_cost_ = 0.0;
};

}  // namespace pegstress
