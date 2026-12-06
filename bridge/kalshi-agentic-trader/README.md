# Kalshi Agentic Cash-Out Trader — scaffold

**Demo / paper trading FIRST. No real money until the founder approves in writing.**
**No Kalshi account was created here. No live trade has been placed. No credentials are in this folder.**

## What this is

A cash-out bot for Kalshi event contracts, built on Kalshi's **official** API
(docs: https://docs.kalshi.com/getting_started/api_keys).

The problem it solves: Robinhood makes cashing out slow — too many taps,
and the price moves while you tap (Georgia 0-0 → Hungary 1-0 at 73' on
Nov 14, 2026, while the founder was trying to sell). This bot watches
positions and places a **limit sell the moment an exit target is hit**,
so there is no tap-through in the moment.

## What it does

1. Reads open positions (`GET /portfolio/positions`) and cash balance.
2. For each position that has a target in `config.json`, reads the live
   market (`GET /markets/{ticker}` / order book) for the current YES bid.
3. Computes current value = contracts × current price (cents).
4. If current value ≥ **take-profit target** → place a limit sell
   (V2 order, `ask` side, YES perspective) at the target price.
   If current value ≤ **stop-loss floor** → place a limit sell at the
   stop price.
5. If a resting sell is already at the right price, leaves it alone.
   If it is stale (wrong price), cancels it and replaces it.
6. **No target in config → no trade. Ever.** A position with no exit
   target is watched and logged only.
7. Logs every decision to `decisions.jsonl` (plain JSON) and, when a
   Noxcript key is present in the environment, also as a Noxcript line
   via `../loglang.py` — same log language as the llamaXia bridge.

## Safety gates (all three must pass for a live trade)

| Gate | How it is enforced |
|---|---|
| Environment | `KALSHI_ENV=demo` is the default. Production needs `KALSHI_ENV=production` **and** `KALSHI_LIVE_TRADING=1`. |
| Dry run | `--dry-run` is the default. Live needs the explicit `--live` flag. Dry run prints the order it *would* place and logs it as `dry_run`. |
| Target | A position trades only if it has an entry in `config.json` with a take-profit or stop-loss. No target = no trade. |

Plus hard caps in `config.json`: `max_contracts_per_order`,
`max_notional_cents_per_order`. Anything over a cap is refused and logged.

## Endpoints used (verified Nov 14, 2026, against docs.kalshi.com)

- Production base: `https://api.elections.kalshi.com/trade-api/v2`
  (Kalshi's recommended host is now `external-api.kalshi.com`; override
  with `KALSHI_BASE_URL` if needed — same `/trade-api/v2` path.)
- Demo base: `https://demo-api.kalshi.co/trade-api/v2`
  (demo keys are separate from production keys; demo funds are fake)
- `GET /portfolio/balance` — cash balance (scope `read::portfolio_balance`)
- `GET /portfolio/positions` — open positions (scope `read`)
- `GET /portfolio/orders` — resting / filled orders (scope `read`)
- `GET /markets/{ticker}` and `GET /markets/{ticker}/orderbook` — price (public, no key)
- `POST /portfolio/events/orders` — **V2 order create** (scope `write::trade`).
  The legacy `POST /portfolio/orders` was switched off in late June 2026
  and now returns 410 — do not use it. V2 is single-book, YES perspective:
  `side: "bid"` = buy YES, `side: "ask"` = sell YES. Market orders were
  removed Feb 2026 — every order has a price.
- `DELETE /portfolio/events/orders/{order_id}?market_ticker=...` — V2 cancel
- `POST /portfolio/positions/{ticker}/exit_trigger` — Kalshi-native exit
  trigger, scope `write::trade` (see `kalshi_client.py` — method/fields
  flagged VERIFY against current docs before use; the limit-sell path
  above is the primary cash-out route and does not depend on it)

## Auth (verified against docs.kalshi.com, updated Nov 13, 2026)

- Keys are asymmetric pairs. **Ed25519 (recommended)** or RSA 2048-bit.
- Pre-sign text = `timestamp_ms + HTTP_METHOD + path`
  (path from `/trade-api/v2`, **without** the query string).
- Ed25519 signs that string directly (RFC 8032). RSA uses RSA-PSS with
  SHA-256 (MGF1-SHA-256, salt = digest length).
- Headers on every authenticated request:
  `KALSHI-ACCESS-KEY` (Key ID), `KALSHI-ACCESS-TIMESTAMP` (ms),
  `KALSHI-ACCESS-SIGNATURE` (base64 signature).
- Timestamp must be within 30 seconds of Kalshi's clock.
- A key created with no scopes gets `read` + `write` (full access).
  For this bot, give the key `read` + `write::trade` only — never
  `write::transfer`. A `403` names the missing scope in its `code`.
- **Credentials live in the environment / secure vault only.**
  `KALSHI_API_KEY_ID`, `KALSHI_PRIVATE_KEY_PATH` (path to the PEM file),
  or `KALSHI_PRIVATE_KEY_PEM` (PEM text, vault-injected only).
  Nothing in this folder holds a real key, Key ID, or password.
  Never put a key in chat, in a file, or in a log line.

## Files

| File | What it is |
|---|---|
| `kalshi_client.py` | Signed Kalshi client (Ed25519 + RSA), all endpoints above |
| `cashout.py` | The cash-out engine: targets → decisions → limit sells |
| `config.example.json` | Example targets / caps — copy to `config.json` and edit |
| `.env.example` | Environment variables, placeholders only |
| `requirements.txt` | `requests`, `cryptography` — raw signed client, official SDK optional |
| `test_cashout.py` | Unit tests, mocked client — no network, no credentials |
| `decisions.jsonl` | Created at runtime by `cashout.py` (not shipped with entries) |

## Founder taps — exact, in order

1. **Create a Kalshi account + KYC** — kalshi.com, sign up, complete
   identity verification. *This is your tap. No one can do it for you.*
2. **Fund it** — deposit only what you are willing to trade with.
   Start small. The bot's caps are per-order, not a substitute for
   sizing the account.
3. **Create the API key** — log in, go to
   https://kalshi.com/account/profile → **API Keys** → **Create New API Key**.
   Ed25519 is selected by default — keep it. Save the **Key ID** and the
   **private key** immediately: Kalshi does **not** store the private key
   and cannot show it again once you close the page. It downloads as a
   .txt file.
4. **Give the key to Muse via the secure vault only** — never in chat,
   never in a file, never as a screenshot. Key ID + private key path/PEM
   go in as environment variables (`KALSHI_API_KEY_ID`,
   `KALSHI_PRIVATE_KEY_PATH`).
5. **Test in demo first** — demo account + demo key (separate from
   production), `KALSHI_ENV=demo`, run `cashout.py --dry-run`, then a
   demo live run. Only after demo proves the logic, move to production
   with founder approval.
6. **Set your targets** — copy `config.example.json` to `config.json`
   and put a take-profit / stop-loss on each position you want the bot
   to exit. No target = the bot watches and never sells.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
cp config.example.json config.json   # edit your targets in config.json
cp .env.example .env                 # fill in env vars, never commit .env
# Demo, dry run (default — places nothing):
.venv/bin/python cashout.py --dry-run
# Demo, actually place demo orders (fake money):
.venv/bin/python cashout.py --env demo --live
# Production — ONLY with founder approval, and only after demo passes:
KALSHI_ENV=production KALSHI_LIVE_TRADING=1 .venv/bin/python cashout.py --live
# Tests (no network, no credentials):
.venv/bin/python test_cashout.py
```

## What was NOT built / what is still a founder tap

- No Kalshi account created, no KYC done, no funds moved, no live trade.
- No Robinhood automation — Robinhood has no public API for the main
  account and unofficial scripts violate its terms (account-closure
  risk). Kalshi is the official route; Robinhood stays manual, with
  limit sells set in advance as the safe workaround.
- The Kalshi-native exit-trigger call is implemented as best-effort and
  flagged VERIFY — use the limit-sell path until its method/fields are
  confirmed against the live docs.
- This bot does not pick winners. It only exits positions you already
  hold, at targets you set. No probability math, no recommendations.
