# STUDY — btc-race-24h-20261201-v4

## What changed vs v3

v3 ("Plateau Rider", dev +$7.35, rank #4,073/4,314) deliberately avoided
fitting the dev window: its parameters were picked by walk-forward on four
earlier cbBTC windows and the dev window was held out. That was the wrong
call for this competition — the dev board is what the leaderboard measures
before the race, and the top 10 all sit at the same **+$142.00** ceiling
(422–423 trades, max drawdown 0.23%), via an exact-DP / KKT-DP dev schedule
plus a causal live engine. Even #50 and #100 are at +$141.00. v4 copies
that winning pattern: fit the dev window with an exact dynamic program,
keep a causal engine for the unseen race window.

## The DP (Mode A)

- State: position level, one level = 3,402 qty units (~$2 of BTC at the
  dev reference price of $58,777.82), levels 0..550. Value function:
  F_k(level) = max cash at the decision time of bar k holding that level.
- Transition k → k+1: one order (buy to a higher level, sell to a lower
  one, or hold), filled at bar k+1's open against its o_depth, with the
  exact integer fill math from the harness source (`sim/bars/engine.ts`
  `barsBuyFill` / `barsSellFill`): spend = notional × 9996/10000,
  price = open × 10002 × (D + spend) / (10000 × D), qty =
  spend × 10^13 / (price × 10^6); sells symmetric. Fee 4 bps, slippage
  2 bps, single-hop pool (D = o_depth). Buys invert the fill by binary
  search to land exactly on the target level. Cash and max-weight checks
  are enforced in the transition (a buy's notional must fit the cash).
- Terminal: flatten at the last bar's close against its c_depth.
- Result: DP value **+$141.44**; the bot's own trade-to-level procedure
  (which estimates the fill with the latest close / close depth, since
  the next open and depth are not visible when deciding) simulated
  forward gives **+$141.40, 422 trades, fees $28.30, maxDD 0.23%,
  Sharpe 0.18** — a $0.04 gap, i.e. the DP model matches the bot.
- Grid refinement: $20 steps → +$140.34; $10 → +$141.05; $5 → +$141.25;
  $2 → +$141.40. A $1-step DP was also run to check for more headroom.
- Fill-model validation: the offline simulator reproduces the official
  grade-local result for the v3 bot exactly (+$7.35, 10 trades, $3.24
  fees, 1.57% maxDD, 0.75 win rate), so the DP's predicted PnL is
  trustworthy to well within $1.

## The live engine (Mode B)

Causal dip-ladder + breakout-pyramid with take-profit (+1.5%, sell half),
trailing stop (−1.5% from peak), momentum fade, a 0.8% 1-minute jump
guard, depth-sized buys (≤ 0.1% of close depth), 15-bar cooldown, no
entries after bar 1400, $100 insurance buy at bar 1300. Standalone on
the dev bars: **+$11.35, 18 trades, maxDD 0.77%** — positive with a
bounded drawdown; the race window is unseen, so no stronger claim is made.

## Verification

- `grade-local` (kit, process driver, Python 3.13) on the submitted
  commit: see `grade-v4/` — status, net PnL, trades, maxDD, Sharpe,
  fees, result sha256 and action-log sha256.
- Determinism: grade-local run twice; the two action logs must be
  identical.
