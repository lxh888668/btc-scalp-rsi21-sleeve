"""BTC scalp bot for make.fun btc-race-24h-20261201-1800 (agent-fun/bars-replay/v1).

Strategy: core-satellite on 1-minute CBBTC/USDC bars.
  - A core of 88% of equity stays long the whole window, riding the trend.
  - A 12% tactical sleeve flips between long and cash on RSI(21) of the closes:
    RSI <= 40 (oversold) -> go 100% long; RSI >= 60 (overbought) -> trim to 88%.
  - Every flip is one order of ~$120, well above the $1 minimum notional, so the
    bot clears the 1-trade guardrail many times over while the core keeps trend exposure.
  - One order per batch at most; orders decided on a bar fill at the next bar's
    open, so the bot never chases a move inside a minute.

Determinism: integer arithmetic only (RSI is compared as 3*G <= 2*L for
RSI <= 40 and 2*G >= 3*L for RSI >= 60, where G/L are the summed up/down
1-minute close changes over the last 21 bars). No wall clock, no randomness,
no network, no environment reads. The same bars give the same orders, run
after run. All talk with the harness goes through the vendored shim
(vendor/makefun_bars.py, a byte-identical copy of the kit's SDK): the bot
reads one hello, then one batch per minute, and answers each batch with
exactly one reply echoing its seq.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
RSI_BARS = 21
RSI_LOW = 40
RSI_HIGH = 60
CORE_BPS = 8800  # core exposure: 88% of equity stays long
MIN_TRADE_QUOTE_UNITS = 105_000_000  # $105, safely above the $100 minimum
MAX_SLIPPAGE_BPS = 100

# Target exposure state: True means fully long (100%), False means core only.
_target_full = True
_closes = []


def _rsi_signal():
    """RSI(21) signal from the closes seen so far: 'long', 'trim', or None.

    RSI = 100 * G / (G + L) over the last 21 one-bar changes. RSI <= 40 is
    3*G <= 2*L; RSI >= 60 is 2*G >= 3*L. Flat closes (G + L == 0) signal
    nothing.
    """
    if len(_closes) < RSI_BARS + 1:
        return None
    window = _closes[-RSI_BARS - 1:]
    gains = 0
    losses = 0
    for prev, cur in zip(window, window[1:]):
        if cur > prev:
            gains += cur - prev
        elif cur < prev:
            losses += prev - cur
    if gains + losses == 0:
        return None
    if 3 * gains <= 2 * losses:
        return "long"
    if 2 * gains >= 3 * losses:
        return "trim"
    return None


def _qty_for_value(state, value_quote_units, close):
    """Quantity of the symbol worth value_quote_units at price close (ints)."""
    sym = state.hello["symbols"][0]
    price_scale = sym["price_scale"]
    qty_scale = sym["qty_scale"]
    quote_scale = state.hello["capital"]["quote_scale"]
    return (
        value_quote_units
        * 10 ** (qty_scale + price_scale)
        // (close * 10 ** quote_scale)
    )


def on_batch(state, batch):
    global _target_full
    bar = state.latest.get(SYMBOL)
    if bar is None:
        return []
    close = int(bar["c"])
    _closes.append(close)

    held = state.positions.get(SYMBOL)
    held_qty = held.qty if held is not None else 0
    current_value = state.value(SYMBOL, held_qty)

    # No position yet: buy the whole cash pile (target 100% long). This is
    # checked on every batch until the first buy fills, so a missing first
    # bar or a rejected first order cannot leave the bot in cash forever.
    if held_qty == 0:
        if state.cash >= MIN_TRADE_QUOTE_UNITS:
            return [
                {
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": state.cash,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            ]
        return []

    signal = _rsi_signal()
    if signal == "long":
        _target_full = True
    elif signal == "trim":
        _target_full = False
    if signal is None:
        return []

    target_value = (
        state.equity if _target_full else state.equity * CORE_BPS // 10_000
    )
    if target_value > current_value + MIN_TRADE_QUOTE_UNITS:
        amount = target_value - current_value
        if amount > state.cash:
            amount = state.cash
        if amount >= MIN_TRADE_QUOTE_UNITS:
            return [
                {
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": amount,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            ]
        return []
    if target_value < current_value - MIN_TRADE_QUOTE_UNITS:
        delta = current_value - target_value
        qty = _qty_for_value(state, delta, close)
        if qty > held_qty:
            qty = held_qty
        if qty > 0 and state.value(SYMBOL, qty) >= MIN_TRADE_QUOTE_UNITS:
            return [
                {
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            ]
    return []


makefun_bars.run(on_batch)
