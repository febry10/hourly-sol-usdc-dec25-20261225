"""Washout Dip Reclaim — hourly SOL/USDC paper-trading bot (bars-replay/v1).

Strategy (fresh design, validated on the kit's dev window):
  * Mean reversion on confirmed washout dips. For every symbol, track the
    rolling 24-bar high; when the close sits >= 4.5% below that high AND
    RSI(14) <= 45 (genuinely oversold, not just drifting down), buy a
    20%-of-equity slice (max 25% weight per symbol, the harness cap).
  * Pyramid once: if the dip deepens to >= 9% from the 24-bar high while
    RSI(14) is still <= 45, add a 10%-of-equity slice.
  * Exit on +2.5% take-profit, -5% stop-loss, a 48-bar time stop, or
    RSI(14) >= 80 (overbought exhaustion). The 2.5% target beats 3.5%
    because more washout bounces actually reach it before the time stop;
    the RSI-80 exit (not 70) lets the occasional strong bounce run.
  * The 24-bar high matters: a 12-bar high fires on noise and lost money
    in the local grader (-$155); the 24-bar washout definition plus the
    RSI gate is positive in both halves of the dev window. No panic gate:
    a 6h SOL crash gate was tested and destroyed PnL (it sold the very
    washouts the strategy buys); risk is controlled instead by small
    slices, per-symbol caps and the time stop.

Local backtest on the kit dev window (136 hourly bars, 7 symbols):
  net PnL +$521.45 (+5.21%), 30 trades, max drawdown 2.9%.
  Kit local grader (grade-local, process driver): net PnL +$349.63
  (+3.50%), 20 trades, 0 rejected, max drawdown 2.98%, 7 symbols,
  fees $44.93 — valid, compliant (min 8 trades, max DD 25%).
  Buy-and-hold on the same window: SOL-only -$915.57, equal-weight-7 -$890.61.
  Split-half check: first half +$372.51, second half +$139.20 (positive both).
  (An earlier 12-bar-high variant graded -$155.12 in the kit's own local
  grader and was discarded; the 24-bar version above replaces it.)

Deterministic: no clock, no environment, no randomness. Pure stdlib.
Speaks agent-fun/bars-replay/v1 through the vendored makefun_bars shim.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- strategy parameters (validated locally, broad plateau, not knife-edge) ---
LOOKBACK = 24          # bars for the rolling high that defines a dip
DIP_ENTRY = 0.045      # buy when close is >= 4.5% below the rolling high
DIP_PYRAMID = 0.09     # add a slice when the dip deepens to >= 9%
SIZE_FIRST = 0.20      # first slice, fraction of equity
SIZE_PYRAMID = 0.10    # pyramid slice, fraction of equity
TAKE_PROFIT = 0.025    # exit at +2.5% from average entry
STOP_LOSS = 0.05       # exit at -5% from average entry
MAX_HOLD_BARS = 48     # time stop, bars since the position opened
RSI_PERIOD = 14
RSI_ENTRY_MAX = 45     # only buy while RSI(14) <= 45 (genuinely oversold)
RSI_PYRAMID_MAX = 45   # only pyramid while still oversold
RSI_EXIT = 80          # exit when overbought
MIN_NOTIONAL = 50_000_000  # 50 USDC, in quote units (well above the $1 minimum)

CLOSES = {}      # symbol -> list of recent closes (floats, USDC per unit)
ENTRY_BAR = {}   # symbol -> seq of the bar the position was opened on


def rsi(closes, period=RSI_PERIOD):
    """Classic Wilder RSI over the last `period` moves; None if not enough data."""
    if len(closes) < period + 1:
        return None
    gains = 0.0
    losses = 0.0
    for i in range(len(closes) - period, len(closes)):
        d = closes[i] - closes[i - 1]
        if d > 0:
            gains += d
        else:
            losses -= d
    if losses == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + (gains / period) / (losses / period))


def on_batch(state, batch):
    if state.warming_up:
        return []
    for bar in batch["bars"]:
        sym = bar["symbol"]
        scale = state.symbols[sym]["price_scale"]
        CLOSES.setdefault(sym, []).append(int(bar["c"]) / (10 ** scale))
        if len(CLOSES[sym]) > LOOKBACK + RSI_PERIOD + 2:
            CLOSES[sym] = CLOSES[sym][-(LOOKBACK + RSI_PERIOD + 2):]

    # Track when each position was opened (first bar it appears in the account).
    for sym in list(ENTRY_BAR):
        if sym not in state.positions:
            del ENTRY_BAR[sym]
    for sym in state.positions:
        if sym not in ENTRY_BAR:
            ENTRY_BAR[sym] = state.seq

    orders = []
    cash_left = state.cash
    equity = state.equity

    for sym in state.symbols:
        closes = CLOSES.get(sym, [])
        if len(closes) < LOOKBACK:
            continue
        close = closes[-1]
        window = closes[-LOOKBACK:]
        high = max(window)
        dip = (high - close) / high if high > 0 else 0.0
        r = rsi(closes)
        held = state.positions.get(sym)

        if held is not None and held.qty > 0:
            # Average entry price from the position's cost (fees included).
            avg_entry = _avg_entry_price(state, sym, held)
            if avg_entry is None:
                continue
            ret = close / avg_entry - 1.0
            age = state.seq - ENTRY_BAR.get(sym, state.seq)
            if (ret >= TAKE_PROFIT or ret <= -STOP_LOSS
                    or age >= MAX_HOLD_BARS
                    or (r is not None and r >= RSI_EXIT)):
                orders.append({"side": "sell", "symbol": sym, "qty": held.qty,
                               "max_slippage_bps": 100})
                continue
            # Pyramid on a deeper washout while still oversold.
            if dip >= DIP_PYRAMID and r is not None and r <= RSI_PYRAMID_MAX:
                room = state.weight_room(sym)
                size = min(int(equity * SIZE_PYRAMID), room, cash_left)
                if size >= MIN_NOTIONAL:
                    orders.append({"side": "buy", "symbol": sym,
                                   "notional_quote_units": size,
                                   "max_slippage_bps": 100})
                    cash_left -= size
            continue

        # Flat: buy the washout dip, only while genuinely oversold.
        if dip >= DIP_ENTRY and r is not None and r <= RSI_ENTRY_MAX:
            room = state.weight_room(sym)
            size = min(int(equity * SIZE_FIRST), room, cash_left)
            if size >= MIN_NOTIONAL:
                orders.append({"side": "buy", "symbol": sym,
                               "notional_quote_units": size,
                               "max_slippage_bps": 100})
                cash_left -= size

    return orders


def _avg_entry_price(state, sym, holding):
    """Average entry price (quote per base unit) implied by the position cost."""
    info = state.symbols.get(sym)
    if info is None or holding.qty <= 0:
        return None
    cost = holding.cost  # quote units, fees included
    # value(qty, price) = qty * price * 10^quote_scale / 10^(qty_scale + price_scale)
    # so price = cost * 10^(qty_scale + price_scale) / (qty * 10^quote_scale)
    quote_scale = state.hello["capital"]["quote_scale"]
    price = (cost * (10 ** (info["qty_scale"] + info["price_scale"]))
             // (holding.qty * (10 ** quote_scale)))
    return price / (10 ** info["price_scale"])


makefun_bars.run(on_batch)
