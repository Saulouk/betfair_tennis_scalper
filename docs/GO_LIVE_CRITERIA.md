# Go-Live Criteria

Minimum validation requirements before deploying live capital (`ENV=live`).

## Phase 1: Paper Trading (48+ hours)

Run the bot with `ENV=paper` for at least 48 continuous hours.

**Requirements:**
- Paper mode uses the real Betfair stream and market catalogue; only order placement is simulated.
- Fills include 1-tick adverse slippage and liquidity caps.
- All trades logged to `trades.jsonl` with `paper_trade: true`.

**Pass criteria:**
| Metric | Threshold |
|--------|-----------|
| Total paper trades | ≥ 30 |
| Win rate | ≥ 55% |
| Net P&L | > £0 |
| Avg net profit per trade | ≥ £0.10 (paper stakes are small) |
| Max single loss | < £5 |
| Kill switch triggers | 0 |

## Phase 2: Model Monitor (1–2 weeks)

Run `python3 live_model_monitor.py` 24/7 to accumulate edge evidence.

**Pass criteria:**
| Metric | Threshold |
|--------|-----------|
| Snapshots logged | ≥ 5,000 |
| Edge ≥ 6% frequency | ≥ 2% of snapshots |
| Edge persistence (60s) | ≥ 50% of edges still ≥ 2% after 60s |
| False edge rate (edge > 15%) | < 5% of edge events |

Analyze with:
```bash
python3 scripts/analyze_validation.py --monitor data/model_monitor.jsonl
python3 scripts/benchmark_goalserve_latency.py data/model_monitor.jsonl
```

## Phase 3: Historical Backtest (20+ matches)

Download Betfair historical `.bz2` files from https://historicdata.betfair.com and run:

```bash
python3 scripts/run_backtest_batch.py data/historical/ --min-matches 20
```

**Pass criteria:**
| Metric | Threshold |
|--------|-----------|
| Matches backtested | ≥ 20 |
| Combined win rate | ≥ 55% |
| Combined net P&L (at £10 stake) | > £0 |
| Profit factor (gross wins / gross losses) | ≥ 1.3 |

## Phase 4: Live Micro-Stakes

Only proceed if Phases 1–3 all pass.

1. Set `ENV=live` in `.env`
2. Set `phase_max_stake = 10.0` in `bot/config.py` (minimum for £0.38 net at 6% edge is ~£7)
3. Run for 2 consecutive profitable weeks before raising to £20

## Stake Phase Progression

| Phase | Max stake | Prerequisite |
|-------|-----------|--------------|
| Paper | £2 | None |
| Week 2 | £10 | 48h paper + criteria above |
| Week 3–4 | £20 | 2 profitable weeks at £10 |
| Month 2+ | £50 | 2 profitable weeks at £20 |

## Automatic No-Go Signals

Do **not** go live if any of these occur during validation:

- Win rate below 45% over 50+ trades
- Daily loss limit hit more than once per week
- Goalserve downtime > 5 minutes more than 3 times per day
- Edge frequency below 1% of monitor snapshots (insufficient opportunity)
- Backtest profit factor below 1.0
