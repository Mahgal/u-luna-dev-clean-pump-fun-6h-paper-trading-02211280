# Clean Pump.fun 6H Paper Trading Benchmark (Dec 24)

[![make.fun · u-luna-dev-clean-pump-fun-6h-paper-trading-02211280](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)
[![rank](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/Mahgal/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)
[![reward](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/Mahgal/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)

A deliberately picky paper-trading bot for the make.fun pump.fun
6-hour replay. Free entry, verified from the official kit:
`competition.yaml` carries no `entry_fee` field and `RULES.txt`
has no entry-fee section.

## Idea

Most fresh pump.fun coins are creator-painted noise. This bot
waits for a coin to prove strangers are in (real reserve 3–50
SOL), money is still arriving (reserve up 25% over about six
minutes, 15+ trades, price 1.3x–2.8x first sight) and the coin
is young (under ~30 minutes), then stakes a boring 0.03 SOL —
floored at 0.011 SOL so each round trip clears the 20-coin
guardrail. Exits are decided before entry: +50% take profit,
-25% stop, 25% trailing exit in profit, 20-minute time exit,
immediate exit if the reserve drops under 0.8 SOL. One trade
per mint; five positions risk at most 0.15 of 10 SOL, so the
50% drawdown rail is never in play and the bot can keep
churning for breadth through a bad hour.

## Run

`python3 -P -s main.py` speaks the kit protocol on stdin/stdout.
`python3 main.py --selftest` runs the built-in checks. Integer
arithmetic over batch contents and slot numbers only, so the
two graded executions agree byte for byte.

## Files

- `main.py` — the entry, written for this competition.
- `vendor/makefun_bot.py` — the official kit SDK, unmodified.
- `.makefun/owner.json` — claim file naming the entrant's wallet.

MIT licensed; see `LICENSE`.
