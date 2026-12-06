# Stale-Market / Lag Scanner — watcher only

**Read-only. No trading, no orders, no purchases, no credentials.**

## The case that built it

Nov 14, 2026 — Taylor Fritz beat Thiago Agustin Tirante **6-2, 4-6, 7-6(3)**
in the Stockholm Open final, but Robinhood was still showing the match
live (Fritz ~84¢ at check time). The founder's question: *where else do
the devs mess up and not update — markets where the result is already
known but the price hasn't moved yet?*

This scanner answers that question and nothing else. It finds lag.
It does not place a bet, and it does not promise a payout.

## How it works

```
score feed (ESPN public scoreboard, no key)
        vs
market price (Kalshi public API, no key  /  Robinhood price typed in by hand)
        →
STALE / NOT_STALE / UNKNOWN  →  stale_scan_log.jsonl
```

| Source | How | Key? |
|---|---|---|
| Live scores | ESPN public scoreboard (`site.api.espn.com/apis/site/v2/.../scoreboard`) — college football, NFL, ATP, WTA, UEFA Nations. **Unofficial, best-effort** — it can 404 or change without notice. | No |
| Kalshi price | `GET https://api.elections.kalshi.com/trade-api/v2/markets/{ticker}` — public market data, no key. Same base as `kalshi_client.py`. | No |
| Robinhood price | **Manual only.** There is no Robinhood API for the main account. Type the price you see on screen into `manual_price_cents` in the events file. The log labels it `(manual Robinhood price)`. Never scrape Robinhood in a loop. | No |

## The rules (in `decide()` in `stale_scan.py` — pure, unit-tested)

| Rule | Flag STALE when |
|---|---|
| **A. FINAL_STALE** | Score is FINAL, market still open/live, Yes price **< 99¢** |
| **B. LOPSIDED_STALE** | Score margin **≥ 35** (football; `--lopsided-margin` to change), Yes price **< 95¢**, and price **unchanged for ≥ 10 min** (`--stale-minutes`). Needs two reads — first sighting is NOT_STALE, "need a second read". Price history lives in `stale_price_history.json`. |
| **C. SET_COMPLETE_STALE** | Tennis: a set/match is marked complete in the score feed (`set_complete`), Yes price **< 95¢** |

Missing score **or** missing price → **UNKNOWN, never STALE**.
A missing feed is not evidence of lag. That is deliberate — the scanner
must not cry STALE on a 404.

## Files

| File | What it is |
|---|---|
| `stale_scan.py` | The scanner. Stdlib only (`urllib`) — runs without the venv. No trade code anywhere: no POST to an order endpoint, no `create_order`, no buy/sell calls. |
| `stale-market-scanner.md` | This doc. |
| `events.example.json` | Example watch list. Copy to `my-events.json` and put in **real** Kalshi tickers (verify them on kalshi.com first — a wrong ticker 404s and logs UNKNOWN). Each event: `label`, `sport`, `league`, `team_a`, `team_b`, `kalshi_ticker` (or `manual_price_cents` for a Robinhood hand-typed price, or `score_override` if the feed has no such event). |
| `test_stale_scan.py` | 10 unit tests, no network, no credentials. |
| `stale_scan_log.jsonl` | Created at runtime (appended). One JSON line per check. |
| `stale_price_history.json` | Created at runtime. Last-seen price + first-seen-final time, for Rule B. |

Log line fields: `timestamp_utc`, `timestamp_phoenix`, `event`, `score`,
`score_detail`, `market_price_cents`, `market_status`, `lag_minutes`,
`verdict` (`STALE` / `NOT_STALE` / `UNKNOWN`), `rule`, `note`.

## Run it

```bash
cd ~/workspace/llamaxia-bridge/kalshi-agentic-trader

# 1. Offline demo — the real Fritz case, no network. Proves the logic:
python3 stale_scan.py --demo
#   STALE     | Fritz vs Tirante — Stockholm Open final … | price=84c (open) | FINAL_STALE
#   NOT_STALE | Wake Forest vs SMU … 42-0 halftime | price=99c | market caught up

# 2. Live — needs a real events file:
cp events.example.json my-events.json   # edit: real Kalshi tickers
python3 stale_scan.py --events my-events.json

# 3. Tune the thresholds:
python3 stale_scan.py --events my-events.json --stale-minutes 5 --lopsided-margin 28

# 4. Tests (no network):
python3 test_stale_scan.py   # 10/10 expected

# 5. Repeat it (e.g. every 5 min while a game is on) to catch Rule B:
#    run the same command again — the history file remembers the last price.
```

Verified Nov 14, 2026, 12:15 MST:
- `test_stale_scan.py` — **10/10 passed**.
- `--demo` — Fritz **STALE / FINAL_STALE** at 84¢, Wake **NOT_STALE** at 99¢.
- Live smoke (`--events events.example.json`) — ESPN scoreboard live:
  Wake 42, SMU 0, Q3 10:26, price 99¢ → **NOT_STALE** (correct).
  Fritz → **UNKNOWN** (see Limits: a finished match drops off the live
  scoreboard, and the example Kalshi ticker 404s — the scanner refuses
  to call that STALE, which is the safe behaviour).

## Honest limits — read this before acting on any STALE flag

1. **A STALE flag is not a guaranteed payout.** Robinhood and Kalshi
   routinely void stale fills, halt markets, or settle at fair value
   when a result was already known. The exchange's clock beats yours.
   The Fritz case proves the lag exists; it does not prove you can
   collect on it.
2. **Exchanges halt.** A market that looks open on a cached page may
   already be halted / settled on the exchange side. A fill that goes
   through can be busted after the fact.
3. **The score feed can lag too.** ESPN's public scoreboard is
   unofficial and delayed. Sometimes the *market* is right and the
   *score* is stale — the scanner only compares the two, it does not
   know which one is behind. Cross-check a second source (official
   tournament / league page) before believing any flag.
4. **Finished matches disappear from live feeds.** Hours after Fritz
   won, the ESPN tennis scoreboard no longer returns the final — live
   run returns UNKNOWN for him. The `--demo` case preserves the
   historical example; live scanning only catches lag *while the
   match is still on the board*.
5. **Robinhood is manual.** No API, no scraping loop. If you type a
   price in by hand, the log says so. Do not automate Robinhood —
   unofficial scripts violate its terms (account-closure risk, same
   as the Kalshi trader README).
6. **Kalshi tickers must be verified.** The example ticker in
   `events.example.json` (`KXATP-26NOV14FRITIR`) is illustrative and
   404s. Use the real ticker from kalshi.com for any live watch.
7. **This is a watcher, not a trader.** It has no order code, no
   credentials, no account. If a STALE flag ever looks real, the
   founder still places any trade by hand — and should expect the
   exchange to void it. The safe use is research: log where lag
   happens, how long it lasts, and which venues are slowest.
