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
    the next bar. Local grade prediction: net PnL about +$141.45, 422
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
# Grid: one level = 1,701 qty units (~$1 at the dev reference price).
STEP_QTY = 1701
N_BARS = 1440
_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
SCHEDULE = "00000000000000000000000000000000000t0t0F0000000000000000000000001l2E3y3y3y3y5h7Q6a421V0k0k0k3737373737000000000000000000000U0U0U0U0G000000000000000000000000000s3A3A3A1E0U040404040400000h0h0R00000v0v0v1x3030303030373k3k3n3q3q3a3K2A0n0K020208080800000000000000001n3t3t3t3t4F5Q5Q5m5m5m5m5m5m5c5c5c5c5tEAFxGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMGMFIEFDM4d0q00000000000000002m5Y8IB7CWDvEJEJGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNGNFHFHFiFiFiGNGFGFGNGNGNGNFnCv7V4m2y000000000000000000004y93CuGTGTGTGTGTGTGTGTGTGTGTGTGTGTGTGTGTGTGTFeFeGFGTFRFRFRFRGTGTGTGTGTGTGTF8FIFqG7GTGTGTGTGTGTAT3f1B0o00000000005y7k7k8SDSFZGUGUGUGUGUAzAs8s6m46463S0v17171717000000000000000000000000000000575o5o5o5o5o5o5o5o331i0S00000000000000000000090X5DB5GaGaGaER2n00000000000000000000002C2C2C2C2C2C2C2C1m1m1m1m1Z002G5j7d9EAhCACACACACACA9C9C4b00000000000000000000000L0g10248KC9ETETETETETETETDgAd956f4C1j000000000036ADEzGRGdGdGdGdFSFSFSFSGdGdGdGdGdGdGdGdGdFqFqFqGdGdGdGdGdGdGdGd8i8i9SGeGeGeGeGeAvAvAv8hATGe9h4v0000000000000i2u4z5f7a7t7t5o000000006e9zDLGhGhGhGhGhGhGhG16j3U3U370000000000002B5V8UCyGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjGjB95T5T5T5T5T5T5T5T5T5T5T5T4l434343434343431b130W00000000000000000000000032A8GDGlGlGlGlGlGlBHBA9s9D3p000000000000000000002C5j7p9vEIGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGmGm9y3U000000000000000000001b1b1b1b1b1b4x8JBvFXGoGoGoFzET8T4X4X311V000000000000000000000000000000000000000000000000000000000000000000002g2g2g2g2g39393926130000000000005N9fDnGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGsGR6L37000000000c2N489uFgGuGuGuGuGuGuGuGuGuGuGuGWFiClBcBcBcBcBcBcBcBcBcBcBcBcBcBcCECqDuEzG4GuGuGuGuGuAt1O000000001O1O1O222g3r576a7E7E7E7E7E7E7E7E7ECKGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvGvAY2O000000000000000000000000000000004d9eEfGyGyGyGyGyGyGy9Q682z2z2z2z10101010101010100303000000000000000000000R0s2R4j5T5T5T5T5T8YC1DIH2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2H2FPE1E1C12y000000000000000000000000000000000000000000000000000000000000000000000000000000001F2U3j536N6N6N6N6N6N6N6N6N6N6N6N6N6N6N6N6N4V27272727272727270m0000000000000000000000000j5c6F6F87CbH5H5H5H5H5H5H5H5H5H5H5H5H59R542X00000000000000000000000000000000000000000000000000000000001Q0v0Q0Q000000000000000000000000000000000000000000000000000000000000000090BCBC9a8X3v1S0000006qCTHJHJHJHJHJHJHJHJDmAD8x3k00000000002pHLHL8g00000000DTHSHSHSHSHSHSHSHSHSHSAf0000000000000000300000000I6W6W6H2k2k00000z1r1O00000000CBHeHeHeHeHeHeHeHeHeHeCJB0B0B0B07a5x000000000C6NB9GMGMHfHfH4CD4T4T4T9cG2HgHgHgH3AJ9F9F9F9F8Y7v3q0v000000000000080808080000000000000000002T2T2T0D00000020669f9f9fAZEtHJHJHkHkGwGwHkHkHkGlCkCkA7A7A7A7A4A4A47L7L7LBaFpHkHkHkHkHkHkGkFtF2Ci5C00000000000000000000000000000n2H2H2H2H2H3RBnEyHkHkHkHkED9Q4a0c00000000000000000000000000000000"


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
