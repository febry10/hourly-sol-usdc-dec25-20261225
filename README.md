# Washout Dip Reclaim — Hourly SOL/USDC Paper Trading Challenge (Dec 25)

![make.fun](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc.svg)
![Rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/febry10/hourly-sol-usdc-dec25-20261225/rank.svg)
![Reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/febry10/hourly-sol-usdc-dec25-20261225/reward.svg)

Entry for the make.fun bounty
[Hourly SOL/USDC Paper Trading Challenge (Dec 25)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
($2.01, top 5 share the pool). Harness: `bars-replay/v1`, Python 3.13, stdlib only.

## Strategy

Mean reversion on confirmed washout dips, across all 7 symbols
(FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF):

- **Entry:** when a symbol's close sits **≥ 4.5% below its rolling 24-bar
  high** and **RSI(14) ≤ 45** (genuinely oversold), buy a **20%-of-equity**
  slice (capped at the harness 25% max weight per symbol).
- **Pyramid once:** if the dip deepens to **≥ 9%** from the 24-bar high
  while RSI(14) is still ≤ 45, add a **10%-of-equity** slice.
- **Exit:** **+2.5% take-profit**, **−5% stop-loss**, a **48-bar time stop**,
  or **RSI(14) ≥ 80** (overbought exhaustion).
- No panic gate: a 6h SOL crash gate was tested and destroyed PnL — it sold
  the very washouts the strategy buys. Risk is controlled by small slices,
  per-symbol caps and the time stop.

## Results (kit dev window, 136 hourly bars)

- Kit local grader (`grade-local`, process driver): **net PnL +$349.63
  (+3.50%)**, 20 trades, 0 rejected, max drawdown 2.98%, 7 symbols,
  fees $44.93 — valid and compliant (min 8 trades, max DD 25%).
- Offline backtest: +$521.45, 30 trades, max drawdown 2.9%; positive in
  both halves of the window (+$372.51 / +$139.20).
- Buy-and-hold on the same window: SOL-only −$915.57, equal-weight-7 −$890.61.

An earlier 12-bar-high variant graded −$155.12 in the kit's own local
grader and was discarded; the 24-bar washout definition plus the RSI gate
replaced it.

## Layout

- `main.py` — the bot (speaks `agent-fun/bars-replay/v1` on stdin/stdout)
- `vendor/makefun_bars.py` — the kit's Python protocol shim (vendored from
  the competition kit, standard library only)
- `LICENSE` — MIT

Deterministic: no clock, no environment, no randomness.
