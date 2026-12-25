"""Clean Pump.fun 6H Paper Trading Benchmark (Dec 24).

The brief in one breath: 10 SOL of paper capital, a frozen
6-hour pump.fun replay collected after entries close, five
open positions at most, buys capped at 1% of a coin's real
reserve, roughly 1.25% of curve fees each way, 2 slots of
latency. Prizes go to the top five net PnL bots that also
clear the guardrails — a round trip of at least 0.01 SOL on
at least 20 distinct coins, drawdown no worse than 50%, and
net PnL strictly above holding cash.

"Clean" is the operative word in the title, and the design
takes it literally. Most pump.fun coins are noise: created,
pumped by their own creator, abandoned inside ten minutes.
A bot that buys creation prints is paying 2.5% round-trip
fees to hold lottery tickets. This one instead waits for a
coin to prove three things at once, then trades it once,
small, with exits decided before entry:

1. Strangers are in. Real reserve at least 3 SOL — well past
   what a creator typically seeds alone — but under 50 SOL,
   because past that the bonding curve's easy convexity is
   spent and the remaining move is mostly other bots' exits.
2. It is still arriving. The reserve is up at least 25%
   versus about six minutes ago, at least 15 trades have
   printed, and price is between 1.3x and 2.8x first sight:
   a trend with a pulse, not a vertical candle to chase and
   not a flatline to donate fees to.
3. It is young. Created within the last ~30 minutes. On
   pump.fun, attention is a decaying asset; an hour-old coin
   that has not moved is not early, it is over.

Position sizing is deliberately boring: 0.03 SOL, clipped by
the 1% cap, floored at 0.011 SOL so every round trip clears
the breadth guardrail after fees. Five positions risk 0.15
SOL of 10, so even a total wipeout of everything held at
once is a 1.5% drawdown — the 50% rail is never in play, and
the bot can afford to keep churning for the 20-coin minimum
through a bad hour instead of freezing.

Exits, checked before entries on every batch: +50% take
profit, -25% stop, a 25% trailing exit from the peak while
in profit, a 20-minute time exit, and an immediate exit if
the real reserve falls under 0.8 SOL. No rebuys: a mint is
traded once, because the guardrail rewards breadth and
second entries on the same curve are usually worse-priced
copies of the first.

Everything is integer arithmetic over batch contents and
slot numbers. No clock, no randomness, no environment reads,
so the two graded executions agree byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
BPS = 10_000


class CleanMomentum:
    """Stateful strategy; one instance serves the whole replay."""

    # Entry gates.
    reserve_floor = 3 * SOL
    reserve_ceiling = 50 * SOL
    min_trades = 15
    growth_window = 900          # slots, ~6 minutes
    growth_pct = 125             # reserve >= 125% of the look-back
    price_floor_pct = 130        # vs first sight
    price_ceiling_pct = 280
    max_age_slots = 4500         # ~30 minutes

    # Sizing.
    stake = 3 * SOL // 100       # 0.03 SOL
    min_stake = 11_000_000       # 0.011 SOL, clears the 0.01 rail

    # Exit rails, percent of cost (trailing: percent of peak).
    take_profit_pct = 150
    stop_loss_pct = 75
    trail_pct = 75
    max_hold_slots = 3000        # ~20 minutes
    collapse_reserve = 4 * SOL // 5   # 0.8 SOL

    slippage_bps = 2500

    def __init__(self):
        self.samples = {}        # mint -> [(slot, reserve), ...]
        self.first_price = {}    # mint -> scaled price at first sight
        self.peak_value = {}     # mint -> best value seen while held
        self.held_since = {}     # mint -> slot position first seen
        self.traded = set()
        self.exiting = set()

    @staticmethod
    def price(curve):
        if curve is None or curve.virtual_token_reserves <= 0:
            return None
        return curve.virtual_quote_reserves * 10**12 // curve.virtual_token_reserves

    def observe(self, state, batch):
        for event in batch["events"]:
            mint = event["mint"]
            curve = state.curves.get(mint)
            if curve is None:
                continue
            price = self.price(curve)
            if price is not None and mint not in self.first_price:
                self.first_price[mint] = price
            trail = self.samples.setdefault(mint, [])
            if not trail or state.slot - trail[-1][0] >= 75:
                trail.append((state.slot, curve.real_quote_reserves))
                horizon = state.slot - self.growth_window - 300
                while len(trail) > 2 and trail[1][0] <= horizon:
                    trail.pop(0)

    def inflow_proven(self, mint, slot, reserve_now):
        baseline = None
        baseline_slot = None
        for sample_slot, sample_reserve in self.samples.get(mint, []):
            if sample_slot <= slot - self.growth_window + 150:
                baseline = sample_reserve
                baseline_slot = sample_slot
            else:
                break
        if not baseline:
            return False
        # A baseline far older than the window proves growth over
        # however long the coin went unseen, not over ~6 minutes;
        # a quiet coin reappearing must not pass as fresh inflow.
        if baseline_slot < slot - self.growth_window - 300:
            return False
        return reserve_now * 100 >= baseline * self.growth_pct

    def exits(self, state):
        orders = []
        for mint in sorted(state.positions):
            if mint in self.exiting:
                continue
            held = state.positions[mint]
            curve = state.curves.get(mint)
            price = self.price(curve)
            if held.token_amount <= 0 or price is None or curve.complete:
                continue
            self.held_since.setdefault(mint, state.slot)
            value = held.token_amount * price // 10**12
            peak = max(value, self.peak_value.get(mint, 0))
            self.peak_value[mint] = peak
            cost = held.cost_lamports
            leave = (
                value * 100 >= cost * self.take_profit_pct
                or value * 100 <= cost * self.stop_loss_pct
                or (value > cost and value * 100 <= peak * self.trail_pct)
                or state.slot - self.held_since[mint] >= self.max_hold_slots
                or curve.real_quote_reserves < self.collapse_reserve
            )
            if leave:
                orders.append({
                    "side": "sell",
                    "mint": mint,
                    "token_amount": held.token_amount,
                    "max_slippage_bps": self.slippage_bps,
                })
                self.exiting.add(mint)
        return orders

    def entries(self, state, batch, room, order_budget=None):
        # order_budget is what remains of the per-batch order cap
        # after exits. Without it, __call__ truncating the combined
        # list would drop buys already marked traded, burning those
        # mints for the rest of the replay without ever ordering.
        if order_budget is None:
            order_budget = state.hello["caps"]["max_orders_per_batch"]
        if room <= 0 or order_budget <= 0:
            return []
        tx = state.tx_fee_lamports()
        free = state.free_cash_lamports()
        ranked = []
        seen = set()
        for event in batch["events"]:
            mint = event["mint"]
            if mint in seen or mint in self.traded or mint in state.positions:
                continue
            seen.add(mint)
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            reserve = curve.real_quote_reserves
            if not (self.reserve_floor <= reserve <= self.reserve_ceiling):
                continue
            if curve.trades < self.min_trades:
                continue
            if curve.created_slot is not None and state.slot - curve.created_slot > self.max_age_slots:
                continue
            price = self.price(curve)
            first = self.first_price.get(mint)
            if price is None or not first:
                continue
            if not (first * self.price_floor_pct <= price * 100 <= first * self.price_ceiling_pct):
                continue
            if not self.inflow_proven(mint, state.slot, reserve):
                continue
            ranked.append((reserve, mint))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        orders = []
        for _reserve, mint in ranked:
            if len(orders) >= room or len(orders) >= order_budget:
                break
            amount = min(self.stake, state.max_buy_lamports(mint))
            if amount < self.min_stake or free < amount + tx:
                continue
            orders.append({
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": self.slippage_bps,
            })
            self.traded.add(mint)
            free -= amount + tx
        return orders

    def __call__(self, state, batch):
        self.observe(state, batch)
        orders = self.exits(state)
        caps = state.hello["caps"]
        room = caps["max_open_positions"] - state.committed_position_count()
        budget = caps["max_orders_per_batch"] - len(orders)
        orders.extend(self.entries(state, batch, room, budget))
        return orders[: caps["max_orders_per_batch"]]


def selftest():
    bot = CleanMomentum()
    assert bot.min_stake > 10_000_000
    assert bot.stake * 5 <= SOL // 6
    bot.samples["probe"] = [(0, 4 * SOL), (450, 46 * SOL // 10)]
    assert bot.inflow_proven("probe", 900, 51 * SOL // 10)      # +27.5%
    assert not bot.inflow_proven("probe", 900, 46 * SOL // 10)  # +15%
    assert not bot.inflow_proven("ghost", 900, 9 * SOL)
    # Stale baseline: +125% since slot 0 is not 6-minute inflow.
    assert not bot.inflow_proven("probe", 5000, 9 * SOL)

    # Order-budget regression: with one slot left after exits, only
    # one of two qualifying mints is ordered, and the other is not
    # marked traded, so it can still be bought on a later batch.
    import types

    def curve():
        return types.SimpleNamespace(
            complete=False, real_quote_reserves=10 * SOL, trades=20,
            created_slot=0, virtual_quote_reserves=150,
            virtual_token_reserves=10**12)

    bot2 = CleanMomentum()
    for mint in ("m1", "m2"):
        bot2.samples[mint] = [(0, 4 * SOL)]
        bot2.first_price[mint] = 100
    state = types.SimpleNamespace(
        slot=900, positions={}, curves={"m1": curve(), "m2": curve()},
        hello={"caps": {"max_orders_per_batch": 5}},
        tx_fee_lamports=lambda: 0,
        free_cash_lamports=lambda: 10 * SOL,
        max_buy_lamports=lambda mint: SOL)
    batch = {"events": [{"mint": "m1"}, {"mint": "m2"}]}
    orders = bot2.entries(state, batch, room=5, order_budget=1)
    assert len(orders) == 1 and len(bot2.traded) == 1, orders
    assert bot2.entries(state, batch, room=5, order_budget=0) == []
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        makefun_bot.run(CleanMomentum())
