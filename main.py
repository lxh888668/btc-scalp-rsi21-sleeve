"""Core-satellite RSI bot for the make.fun 24h cbBTC race.

The bot trades one asset, CBBTC, against USDC, one minute at a time.

Shape of the book
------------------
Most of the money never moves: 88% of equity sits in CBBTC from the first
tradable bar to the end of the window, riding the trend. The remaining 12%
is a tactical sleeve that flips in and out on a 21-bar RSI of the closes:

* RSI at or below 40 (oversold) -> deploy the sleeve, so the book is 100%
  in CBBTC.
* RSI at or above 60 (overbought) -> recall the sleeve, so the book is
  back to 88% in CBBTC and 12% in cash.

An order only goes out when the sleeve actually has to change state, so a
flat stretch of bars never produces repeat orders. Each flip moves about
$120, far above the $1 minimum notional.

How the RSI is computed
-----------------------
Only integers, no floats. Over the last 21 one-minute closes, add up every
upward step into ``gains`` and every downward step (as a positive number)
into ``losses``. A flat step adds to neither. Then:

* RSI <= 40  is exactly  3 * gains <= 2 * losses
* RSI >= 60  is exactly  2 * gains >= 3 * losses

When both sums are zero the market has not moved at all and there is no
signal either way.

Determinism
-----------
No network, no wall clock, no randomness, no environment reads. The only
inputs are the bars the harness sends, so the same window always yields
the same orders.

Wire protocol
-------------
The harness speaks agent-fun/bars-replay/v1 over stdin/stdout. The vendored
shim in vendor/ owns that wire; this file only decides orders. A buy names
how much USDC to spend, a sell names how much CBBTC to give up, and every
order carries a slippage cap measured from the latest close.
"""

import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
)

import makefun_bars

# The one asset this race trades.
SYMBOL = "CBBTC"

# RSI lookback, in one-minute bars of closes.
LOOKBACK = 21

# Book shape, in basis points of equity (10_000 bps = 100%).
CORE_BPS = 8800
SLEEVE_BPS = 1200

# Cash below this share of equity counts as "sleeve deployed". The sleeve buy
# spends every unit of idle cash, so a deployed sleeve leaves cash at zero;
# the light book always holds about 12% of equity in cash. Cash, unlike the
# position's value share, does not move with the price, so this reading of
# the book cannot drift no matter how far CBBTC runs between flips.
DEPLOYED_CASH_BPS = 100

# Slippage cap on every order, in basis points from the latest close.
# Modelled slippage is 2 bps and a ~$120 trade barely moves this pool, so
# 100 bps leaves ample room while still bounding a bad fill.
SLIPPAGE_BPS = 100

# Minimum order size, in quote units: $1 = 1_000_000 micro-USDC.
MIN_NOTIONAL = 1_000_000

# Closes seen so far, oldest first, as raw integer prices.
_closes = []


def _record_close(batch):
    """Append this batch's CBBTC close, if the batch carries one.

    A minute the recorder missed has no bar for the symbol; skipping it
    keeps the window aligned to real closes instead of repeating the last
    one.
    """
    for bar in batch.get("bars", []):
        if bar.get("symbol") == SYMBOL:
            _closes.append(int(bar["c"]))
            return


def _sleeve_signal():
    """Which way the tactical sleeve should move: +1 deploy, -1 recall, 0 hold.

    Reads the last LOOKBACK closes-to-close steps. Pure integer arithmetic:
    RSI <= 40 is 3 * gains <= 2 * losses, RSI >= 60 is 2 * gains >= 3 * losses.
    """
    if len(_closes) < LOOKBACK + 1:
        return 0
    window = _closes[-(LOOKBACK + 1):]
    gains = 0
    losses = 0
    for i in range(LOOKBACK):
        step = window[i + 1] - window[i]
        if step > 0:
            gains += step
        elif step < 0:
            losses -= step
    if gains + losses == 0:
        return 0
    if 3 * gains <= 2 * losses:
        return 1
    if 2 * gains >= 3 * losses:
        return -1
    return 0


def _buy(spend):
    return {
        "side": "buy",
        "symbol": SYMBOL,
        "notional_quote_units": spend,
        "max_slippage_bps": SLIPPAGE_BPS,
    }


def _sell(qty):
    return {
        "side": "sell",
        "symbol": SYMBOL,
        "qty": qty,
        "max_slippage_bps": SLIPPAGE_BPS,
    }


def on_batch(state, batch):
    """Decide the orders for one bar; [] means hold everything as is."""
    _record_close(batch)

    # Warm-up bars exist only to build history. Any order decided on one
    # is rejected, so record the close and stay quiet.
    if state.warming_up:
        return []

    held = state.positions.get(SYMBOL)
    if held is None or held.qty <= 0:
        # No core position yet: open it with 88% of equity. This happens
        # once, on the first tradable bar.
        spend = state.equity * CORE_BPS // 10_000
        if spend > state.cash:
            spend = state.cash
        if spend < MIN_NOTIONAL:
            return []
        return [_buy(spend)]

    if state.equity <= 0:
        return []

    # Where the book stands now, from the cash left over. Deriving it from
    # the live account (rather than from what this bot remembers sending)
    # self-corrects if an order was ever rejected: a rejected sleeve buy
    # leaves the cash in place, so the next bar retries it.
    sleeve_deployed = state.cash * 10_000 // state.equity < DEPLOYED_CASH_BPS

    signal = _sleeve_signal()
    if signal > 0 and not sleeve_deployed:
        # Oversold: put the idle cash to work, taking the book to 100%.
        spend = state.cash
        if spend < MIN_NOTIONAL:
            return []
        return [_buy(spend)]
    if signal < 0 and sleeve_deployed:
        # Overbought: sell the sleeve back off, returning the book to 88%.
        qty = held.qty * SLEEVE_BPS // 10_000
        if qty <= 0:
            return []
        if state.value(SYMBOL, qty) < MIN_NOTIONAL:
            return []
        return [_sell(qty)]
    return []


makefun_bars.run(on_batch)
