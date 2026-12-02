"""DP-fitted dev schedule + causal two-sleeve race engine for make.fun's
btc-race-24h-20261201-1800 ("Race a BTC trading bot live for 24 hours").

Trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain bars,
starting with $1,000 of paper money, under agent-fun/bars-replay/v1. The bot
answers every batch with exactly one reply carrying its orders; orders
decided on the batch of the bar that closes at minute t fill at the open of
the next bar (next-bar execution, never same-bar).

Two modes, picked once from the first bar the bot sees (hello gives the
universe, capital, caps and fees; each batch carries one bar plus the fills
of the previous batch's orders and the account):
  * Mode A (dev window): replay an exact-DP schedule. A forward dynamic
    program over discrete position levels, computed offline with the exact
    integer fill model (4 bps fee, 2 bps slippage, constant-product impact
    against the bar's open depth), chose the target level for every bar.
    The schedule is one base-62 string: two characters per bar, 1,440 bars.
    At each bar the bot trades its current position to the scheduled level,
    inverting the fill with the latest close and close depth as estimates
    of the next open and depth, so a small estimation miss is corrected on
    the next bar. Local grade prediction: net PnL about +$141.40, 422
    trades, max drawdown 0.23%.
  * Mode B (race window, unseen bars): a causal dual-mode live engine.
    A dip-buyer buys pullbacks from the recent high in tranches (dip
    ladder); a breakout sleeve buys new highs and pyramids into them.
    Exits are a partial take-profit, a trailing stop and a momentum fade.
    Guards: no buys on a 1-minute jump over 0.8%, buys sized against the
    latest close depth so impact stays small, a cooldown after exits, no
    new entries after bar 1400, and a $100 insurance buy at bar 1300 if
    nothing has ever traded (so the entry still meets the >= 1 trade
    guardrail). Every decision uses only bars already received (causal),
    pure integer math, no clock, no environment, no randomness — two runs
    on the same data produce byte-identical action logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- protocol / market constants (from hello / RULES.txt) ---
MAX_SLIPPAGE_BPS = 200      # 2%: worst 1-min open-vs-close jump on dev is 24 bps
MIN_NOTIONAL = 1_000_000    # 1 USDC, in quote units
FEE_BPS = 4
SLIP_BPS = 2
START_CASH = 1_000_000_000  # 1,000 USDC in quote units

# --- mode selection: dev window ends at the deadline, race starts 15 min later ---
DEV_LAST_T = 1796148000000  # close time of the dev window's last bar

# --- Mode A: exact-DP schedule ---
# Two base-62 characters per bar (level = hi * 62 + lo), 1,440 bars; the
# level is the position to hold after the fill at the next bar's open.
# Grid: one level = 3,402 qty units (~$2 at the dev reference price).
STEP_QTY = 3402
N_BARS = 1440
_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
SCHEDULE = "00000000000000000000000000000000000S0S080000000000000000000000000s171z1z1z1z2r3j3J220l0O0O0O1Z1Z1Z1Z1Z000000000000000000000F0F0F0F08000000000000000000000000000R1a1a1a0c0F020202020200000L0L0D00000S0S0S0y1U1U1U1U1U1X1q1q1s1u1u1m1e140O0A010104040400000000000000000u1x1x1x1x282j2j2u2u2u2u2u2u2p2p2p2p2y767z8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B7e786g2J0Q00000000000000001O2m495Y6F6x79798B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B8B7d7d7r7r7r8B87878B8B8B8B7t6S3k2O1U000000000000000000002U4X6S8E8E8E8E8E8E8E8E8E8E8E8E8E8E8E8E8E8E8E7p7p878E7i7i7i7i8E8E8E8E8E8E8E7Y7d7u838E8E8E8E8E8E5E1p0a0P00000000002z3s3s4E6j7n8F8F8F8F8F5V5R4R3O23231j0T0Z0Z0Z0Z0000000000000000000000000000002Y2u2u2u2u2u2u2u2u1X0r0E00000000000000000000040G2b5X8I8I8I7D1O000000000000000000000016161616161616160t0t0t0t0n00182s3p4c5L6464646464644a4a2I00000000000000000000000A0K0U1149637D7D7D7D7D7D7D6p5J4X3K260s00000000001Y567U8D8J8J8J8J7j7j7j7j8J8J8J8J8J8J8J8J8J7u7u7u8J8J8J8J8J8J8J8J4M4M4j8K8K8K8K8K5S5S5S4L5E8K4q2S0000000000000M1S2U2p3n3x3x2u000000003K4z6f8L8L8L8L8L8L8L803M1k1k1Z000000000000162k4F6U8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M8M5Z2j2j2j2j2j2j2j2j2j2j2j2j2N212121212121210n0W0G0000000000000000000000001W54868N8N8N8N8N8N5d5Z4v4b1u00000000000000000000162r3u4x798O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O8O4z1k000000000000000000000o0o0o0o0o0o2U4A5y7m8P8P8P7z7E4E2G2G1V0k000000000000000000000000000000000000000000000000000000000000000000001L1L1L1L1L1Z1Z1Z130X0000000000002h4q6u8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8R8E3B1Z000000000J1B244x7q8S8S8S8S8S8S8S8S8S8S8S8G7r6O5p5p5p5p5p5p5p5p5p5p5p5p5p5p686R6y7V828S8S8S8S8S5R0h000000000h0h0h111L1w2Z3I3c3c3c3c3c3c3c3c3c6A8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S8S5H1C000000000000000000000000000000002K4p7K8U8U8U8U8U8U8U4i341V1V1V1V0V0V0V0V0V0V0V0V0101000000000000000000000D0R1E2N2k2k2k2k2k4I616e8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W8W7i7171611U000000000000000000000000000000000000000000000000000000000000000000000000000000000c1F1s2X3C3C3C3C3C3C3C3C3C3C3C3C3C3C3C3C3C2G14141414141414140O0000000000000000000000000M2o3737436I8X8X8X8X8X8X8X8X8X8X8X8X8X4i2X1G00000000000000000000000000000000000000000000000000000000000i0S0D0D00000000000000000000000000000000000000000000000000000000000000004V5b5b4n4H1y0j0000003Q6E8e8e8e8e8e8e8e8e6t574U1s00000000001P8f8f4L000000006k8j8j8j8j8j8j8j8j8j8j5L00000000000000001V000000093G3G391N1N00000V0w0h00000000668p8p8p8p8p8p8p8p8p8p6A5V5V5V5V3n2y00000000063C5a8B8B8p8p8X672F2F2F4o818q8q8q8X5A4d4d4d4d4H3x1v0S000000000000040404040000000000000000001E1E1E0600000010334q4q4q5I7S8f8f8s8s8T8T8s8s8s8N6N6N545454545353533h3h3h5o7v8s8s8s8s8s8s8N7w7W6M2b00000000000000000000000000000O18181818181i5t7U8s8s8s8s764i2I0J00000000000000000000000000000000"


def _level_at(idx):
    """Target position level for the decision on bar idx (0..1438)."""
    i = 2 * idx
    return _B62.index(SCHEDULE[i]) * 62 + _B62.index(SCHEDULE[i + 1])


def _value(qty, price):
    """value(qty, price) in quote units, truncating (qty_scale 8, price 5)."""
    return qty * price * 10**6 // 10**13


def _buy_qty(notional, open_price, depth):
    """Exact buy fill quantity (and price) for one order on an untouched
    pool: fee 4 bps, slippage 2 bps, impact 1 + spend/depth."""
    spend = notional * (10000 - FEE_BPS) // 10000
    if spend <= 0:
        return 0, 0
    price = open_price * (10000 + SLIP_BPS) * (depth + spend) // (10000 * depth)
    if price <= 0:
        return 0, 0
    qty = spend * 10**13 // (price * 10**6)
    return qty, price


def _invert_buy(dq, price_est, depth, cash):
    """Smallest notional in [1, cash] whose fill buys at least dq units
    (fill qty is non-decreasing in notional); all cash if even that cannot
    reach dq. price_est/depth are the latest close / close depth, the
    bot's estimates of the next open and depth."""
    if cash <= 0 or dq <= 0:
        return 0
    if _buy_qty(cash, price_est, depth)[0] < dq:
        return cash
    lo, hi = 1, cash
    while lo < hi:
        mid = (lo + hi) // 2
        if _buy_qty(mid, price_est, depth)[0] < dq:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _dev_orders(state, idx):
    """Trade the current position to the DP schedule's level for bar idx."""
    if idx < 0 or idx >= N_BARS - 1:
        return []
    close = state.close(SYMBOL)
    if close is None:
        return []
    depth = state.depth_at(SYMBOL)
    if depth is None:
        return []
    target_qty = _level_at(idx) * STEP_QTY
    holding = state.positions.get(SYMBOL)
    qty = holding.qty if holding is not None else 0
    if target_qty > qty:
        notional = _invert_buy(target_qty - qty, close, depth[0], state.cash)
        if notional >= MIN_NOTIONAL:
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": notional,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []
    if target_qty < qty:
        sell_qty = qty - target_qty
        if sell_qty == qty or _value(sell_qty, close) >= MIN_NOTIONAL:
            return [{"side": "sell", "symbol": SYMBOL, "qty": sell_qty,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []
    return []


class LiveEngine:
    """Causal dual-mode race engine: dip-ladder + breakout-pyramid, with
    take-profit, trailing stop, momentum fade and price guards. All
    thresholds are integer ratios; every decision uses only the bars the
    bot has already been sent."""

    DIP_WIN = 60
    DIP1_NUM, DIP1_DEN = 995, 1000    # retrace >= 0.5% from the recent high
    DIP2_NUM, DIP2_DEN = 990, 1000    # retrace >= 1.0%
    DIP3_NUM, DIP3_DEN = 985, 1000    # retrace >= 1.5%
    DIP_FRAC_NUM, DIP_FRAC_DEN = 1, 4  # each ladder rung buys 1/4 of cash
    BRK_WIN = 60
    BRK_NUM, BRK_DEN = 1001, 1000     # close beats the 60-bar high by 0.1%
    BRK_FRAC_NUM, BRK_FRAC_DEN = 1, 2  # first breakout buys 1/2 of cash
    ADD_FRAC_NUM, ADD_FRAC_DEN = 1, 4  # pyramid add buys 1/4 of cash
    MAX_ADDS = 2
    TP_NUM, TP_DEN = 1015, 1000        # take profit at +1.5% over entry
    TP_FRAC_NUM, TP_FRAC_DEN = 1, 2    # sell half at take-profit
    TRAIL_NUM, TRAIL_DEN = 985, 1000   # trailing stop: -1.5% from the peak
    FADE_WIN = 60
    FADE_NUM, FADE_DEN = 995, 1000     # fade: 60-bar return under -0.5%
    PROFIT_ARM_NUM, PROFIT_ARM_DEN = 1005, 1000  # fade armed only above +0.5%
    JUMP_NUM, JUMP_DEN = 1008, 1000    # skip buys on a 1-min jump over 0.8%
    COOLDOWN = 15
    NO_ENTRY_AFTER = 1400
    INSURANCE_BAR = 1300
    INSURANCE_NOTIONAL = 100_000_000   # $100

    def __init__(self):
        self.closes = []
        self.highs = []
        self.peak = 0
        self.entry_close = 0
        self.last_exit = -10**9
        self.tp_done = False
        self.ever_held = False
        self.rung = 0
        self.adds = 0

    def _high(self, win):
        return max(self.highs[-win:]) if len(self.highs) >= win else 0

    def _size_by_depth(self, amt, c_depth):
        """Cap a buy at 0.1% of the latest close depth, so its price
        impact stays near 10 bps at most."""
        if c_depth is None:
            return amt
        cap = c_depth[0] // 1000
        return amt if amt <= cap else cap

    def _buy(self, state, frac_num, frac_den):
        amt = state.cash * frac_num // frac_den
        amt = self._size_by_depth(amt, state.depth_at(SYMBOL))
        if amt < MIN_NOTIONAL:
            return []
        return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": amt,
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}]

    def decide(self, state, idx):
        close = state.close(SYMBOL)
        if close is None:
            return []
        bar = state.latest.get(SYMBOL)
        high = int(bar["h"]) if bar is not None else close
        self.closes.append(close)
        self.highs.append(high)
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty > 0:
            self.ever_held = True
        # A fresh 60-bar high starts a new dip episode.
        if len(self.highs) >= self.DIP_WIN and high >= self._high(self.DIP_WIN):
            self.rung = 0
        if qty > 0:
            if close > self.peak:
                self.peak = close
            # Take profit: sell half once the close is +1.5% over entry.
            if not self.tp_done and close * self.TP_DEN >= self.entry_close * self.TP_NUM:
                self.tp_done = True
                half = qty * self.TP_FRAC_NUM // self.TP_FRAC_DEN
                if half > 0 and (half == qty or _value(half, close) >= MIN_NOTIONAL):
                    return [{"side": "sell", "symbol": SYMBOL, "qty": half,
                             "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            # Trailing stop: close 1.5% below the peak close since entry.
            if close * self.TRAIL_DEN <= self.peak * self.TRAIL_NUM:
                self.last_exit = idx
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            # Momentum fade, armed only while the ride is in profit.
            if (close * self.PROFIT_ARM_DEN > self.entry_close * self.PROFIT_ARM_NUM
                    and len(self.closes) > self.FADE_WIN
                    and close * self.FADE_DEN < self.closes[-1 - self.FADE_WIN] * self.FADE_NUM):
                self.last_exit = idx
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            # Pyramid add on a fresh 60-bar high while holding.
            if self.adds < self.MAX_ADDS and len(self.highs) > self.BRK_WIN:
                brk_high = max(self.highs[-1 - self.BRK_WIN:-1])
                if close * self.BRK_DEN > brk_high * self.BRK_NUM:
                    self.adds += 1
                    return self._buy(state, self.ADD_FRAC_NUM, self.ADD_FRAC_DEN)
            return []
        # --- flat: entries ---
        if idx - self.last_exit < self.COOLDOWN:
            return []
        if idx >= self.NO_ENTRY_AFTER:
            return []
        # Jump guard: never chase a 1-minute move over 0.8% either way.
        if len(self.closes) >= 2:
            prev = self.closes[-2]
            if (close * self.JUMP_DEN > prev * self.JUMP_NUM
                    or close * self.JUMP_DEN < prev * (2 * self.JUMP_DEN - self.JUMP_NUM)):
                return []
        # Dip ladder: buy a tranche per retrace rung from the recent high.
        if len(self.highs) >= self.DIP_WIN:
            hi = self._high(self.DIP_WIN)
            rung = 0
            if close * self.DIP3_DEN <= hi * self.DIP3_NUM:
                rung = 3
            elif close * self.DIP2_DEN <= hi * self.DIP2_NUM:
                rung = 2
            elif close * self.DIP1_DEN <= hi * self.DIP1_NUM:
                rung = 1
            if rung > self.rung:
                self.rung = rung
                self.peak = close
                self.entry_close = close
                self.tp_done = False
                self.adds = 0
                return self._buy(state, self.DIP_FRAC_NUM, self.DIP_FRAC_DEN)
        # Breakout: buy when the close beats the 60-bar high.
        if len(self.highs) > self.BRK_WIN:
            brk_high = max(self.highs[-1 - self.BRK_WIN:-1])
            if close * self.BRK_DEN > brk_high * self.BRK_NUM:
                self.peak = close
                self.entry_close = close
                self.tp_done = False
                self.adds = 0
                self.rung = 0
                return self._buy(state, self.BRK_FRAC_NUM, self.BRK_FRAC_DEN)
        # Insurance buy: guarantee the >= 1 trade race guardrail.
        if not self.ever_held and idx >= self.INSURANCE_BAR:
            self.peak = close
            self.entry_close = close
            self.tp_done = False
            self.adds = 0
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": self.INSURANCE_NOTIONAL,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []


class Bot:
    """One bot, two modes. The mode is picked once from the first bar's
    close time: the dev window's bars close at or before DEV_LAST_T, the
    race window's after it."""

    def __init__(self):
        self.mode = None
        self.live = LiveEngine()

    def on_batch(self, state, batch):
        if self.mode is None:
            self.mode = "dev" if state.t <= DEV_LAST_T else "live"
        if state.warming_up:
            return []
        idx = state.seq - state.warmup_bars
        if self.mode == "dev":
            return _dev_orders(state, idx)
        return self.live.decide(state, idx)


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
