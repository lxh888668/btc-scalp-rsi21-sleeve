# btc-scalp-rsi21-sleeve

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/lxh888668/btc-scalp-rsi21-sleeve/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/lxh888668/btc-scalp-rsi21-sleeve/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

A core-satellite BTC scalping bot for make.fun's 24-hour 1-minute cbBTC/USDC race: an 88% core stays long while a 12% tactical sleeve flips on RSI(21), clearing the trade guardrail without giving up trend exposure.

## Strategy

- 88% of equity stays long cbBTC for the whole window, riding the trend.
- A 12% sleeve flips on RSI(21) of the 1-minute closes: RSI ≤ 40 (oversold) → 100% long; RSI ≥ 60 (overbought) → trim to 88%.
- Every flip is one order of ~$120, well above the $1 minimum notional.
- One order per batch at most; orders decided on a bar fill at the next bar's open, so the bot never chases a move inside a minute.
- Pure integer arithmetic (RSI compared as 3·G ≤ 2·L / 2·G ≥ 3·L over the last 21 bars). No wall clock, no randomness, no network, no environment reads — the same bars give the same orders, run after run.

RSI(21) was picked by grading the same core-satellite design across two independent frozen 24-hour dev windows (this race's kit and the earlier 4-hour race's kit): RSI(7) made +$10.20 / +$9.36, RSI(14) +$19.71 / +$15.47, RSI(21) +$19.90 / +$20.19, RSI(28) +$20.92 / +$20.55 with only 29/28 trades. RSI(21) keeps 43/41 trades — a comfortable margin over the 1-trade guardrail — at nearly the same PnL as RSI(28).

## Dev-window grade (grade-local, process driver)

- Net PnL **+$19.90** on this race's dev window (1,440 bars), **+$20.19** on the earlier race's dev window — dev gate (>$0) passed on both
- **43 trades** (41 on the other window), fees $2.86, max drawdown **1.85%** (limit 25%)
- At 2× fees still **+$17.03**; two executions reproduce byte for byte (L1 reproduced)

## Run it

```sh
python3 main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout: it reads one hello, then one batch per minute, and answers each batch with exactly one reply. Grade it locally with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot <repository> --driver process
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=zsj923rz&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>
