# Claim Portal — Design Doc — Nov 28, 2026

Founder: Mar Quince Jem. Local only, design doc only — **no portal
built yet**. Pay disabled, mainnet off, $0 moved. No YouTube OAuth
for the MVP. No sign-ups, no payments, no deploys, no sends.

Source: founder-pasted claim-flow pressure test
(`claim-flow-pressure-test-nov28.md`, saved verbatim Nov 28, 2026).
Integrated Nov 28, 2026: rewards ledger (`rewards_ledger.py`,
28/28 tests green), this design doc, Judge spec v1.3 §16, Xander
test-plan note, scoreboard line.
**Reconciled to SQLite Nov 28, 2026:** the ledger moved from the
JSON store to SQLite (stdlib `sqlite3`, zero new dependencies) on
the founder's exact schema below — 46/46 tests green, Judge chain
still 11/11, $0 moved. The Judge decisions log stays JSONL,
immutable; only the ledger moved.
**Partial-index patch, Nov 28, 2026:** the founder's sanity check
caught a collision — a `BLOCKED_GUARD` row carrying the original
`idempotency_key` would collide with a next-day retry under the
column-level UNIQUE. Fix (founder's option (a)): the column-level
UNIQUE was dropped and uniqueness is enforced ONLY by the partial
unique index `idx_active_idempotency ... WHERE status !=
'BLOCKED_GUARD'`. Guard rows now carry the original key; retries
work. 57/57 ledger tests green (46 prior + 11 new), Judge chain
still 11/11. See "Schema deviation" below.

## Locked schema — founder's, verbatim (SQLite, Nov 28, 2026)

Storage decision: **SQLite for the ledger** (enforcement at the
storage layer — UNIQUE, CHECK, and the cap query live in the
database, not in application code). The Judge decisions log stays
JSONL, immutable, for evaluation auditing. `judge_record_id` links
a ledger row back to that log by decision id. Harness:
`init_rewards_db.py` creates the database from this schema.

Every connection opens with `PRAGMA foreign_keys = ON` and
`PRAGMA journal_mode = WAL` — SQLite ignores foreign keys unless
enabled per connection, and WAL prevents lock contention when the
folder watcher writes new UNCLAIMED entries while a settlement or
expiry check runs. (Tested: fresh connection reports
foreign_keys = 1, journal_mode = wal.)

```sql
CREATE TABLE rewards_ledger (
    entry_id          TEXT PRIMARY KEY,               -- UUIDv4
    idempotency_key   TEXT NOT NULL,                  -- e.g., "{video_id}:{comment_id}:{role}" (Blocks Test 2 dupes)
    judge_record_id   TEXT NOT NULL,                  -- Foreign key back to your 422-record Judge log
    youtube_channel_id TEXT NOT NULL,                 -- Recipient channel ID (Creator or Commenter)
    role              TEXT NOT NULL CHECK (role IN ('CREATOR', 'COMMENTER')),
    amount_lamports   INTEGER NOT NULL,               -- Store in lamports (10,000 = 0.00001 SOL) to avoid float drift
    reserved_cap_date TEXT NOT NULL,                  -- YYYY-MM-DD (UTC) deducted against the 1 SOL/day cap
    expires_at        TEXT NOT NULL,                  -- ISO-8601 timestamp (created_at + 45 days)
    status            TEXT NOT NULL DEFAULT 'UNCLAIMED'
                      CHECK (status IN ('UNCLAIMED', 'PENDING_SETTLEMENT', 'PAID', 'EXPIRED', 'BLOCKED_GUARD')),
    settlement_batch_id TEXT,                         -- Populated when swept into an on-chain claim
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Uniqueness lives ONLY here (see "Schema deviation" below):
-- active/settled rows stay unique per key, BLOCKED_GUARD rows are
-- excluded, so a guard row never blocks a next-day retry.
CREATE UNIQUE INDEX idx_active_idempotency
    ON rewards_ledger(idempotency_key) WHERE status != 'BLOCKED_GUARD';

-- Indexes for fast threshold checks, daily cap aggregation, and expiry sweeps
CREATE INDEX idx_channel_status ON rewards_ledger(youtube_channel_id, status);
CREATE INDEX idx_cap_date ON rewards_ledger(reserved_cap_date, status);
CREATE INDEX idx_expiry ON rewards_ledger(expires_at, status);

CREATE TABLE wallet_bindings (
    youtube_channel_id TEXT PRIMARY KEY,
    solana_pubkey      TEXT UNIQUE,                   -- Nullable until verified
    verification_method TEXT CHECK (verification_method IN ('MANUAL_TEST', 'REPLY_HASH', 'BIO_CODE')),
    challenge_hash     TEXT,                          -- One-time nonce for Phase B/C verification
    status             TEXT NOT NULL DEFAULT 'UNVERIFIED'
                       CHECK (status IN ('UNVERIFIED', 'PENDING', 'VERIFIED', 'REVOKED')),
    verified_at        TEXT
);

CREATE TABLE settlement_batches (
    batch_id           TEXT PRIMARY KEY,
    youtube_channel_id TEXT NOT NULL,
    solana_pubkey      TEXT NOT NULL,
    total_lamports     INTEGER NOT NULL CHECK (total_lamports >= 5000000), -- Enforces 0.005 SOL rent buffer
    platform_toll_lamports INTEGER NOT NULL DEFAULT 0,
    tx_signature       TEXT UNIQUE,                   -- Solana devnet/mainnet tx hash
    status             TEXT NOT NULL CHECK (status IN ('SIMULATED_BLOCKED', 'SUBMITTED', 'CONFIRMED', 'FAILED')),
    created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

## How the schema maps to the run (founder's notes)

- **Integer lamports (10,000 = 0.00001 SOL):** storing rewards as
  integers prevents floating-point rounding bugs when summing
  thousands of micro-rewards up to the 5,000,000-lamport
  (0.005 SOL) threshold.
- **Test 1 (Pay-Guard):** any payout attempt while
  PAY_ENABLED=False logs to `settlement_batches` with
  status = `'SIMULATED_BLOCKED'` and `tx_signature = NULL`,
  leaving underlying `rewards_ledger` rows untouched.
  (`attempt_settlement(pay_enabled=False)` — proved in tests.)
- **Test 2 (Deduplication):** keying `idempotency_key` on
  `{video_id}:{comment_id}:{role}` allows a single comment event
  to generate two valid ledger rows (one CREATOR, one COMMENTER —
  enforcing the Creator Pay rule) while deterministically
  rejecting replay attacks or duplicate watcher deliveries via
  the partial unique index `idx_active_idempotency`. (Proved in
  tests: replay rejected, dual role rows both land, two guard
  rows can share one key.)
- **Schema deviation — deliberate, founder-directed (Nov 28
  sanity check):** the founder's first schema draft declared
  `idempotency_key TEXT NOT NULL UNIQUE`. That column-level
  UNIQUE would reject a next-day retry of a cap-blocked decision
  even with the partial index in place, because a `BLOCKED_GUARD`
  row carrying the original key would collide with the retry. So
  the column is plain `TEXT NOT NULL` and uniqueness is enforced
  ONLY by `idx_active_idempotency ... WHERE status !=
  'BLOCKED_GUARD'`. The founder picked this (option (a)) over a
  separate audit table (option (b)). Note: databases created from
  the first draft still carry the column UNIQUE — they are local
  dev/test DBs; recreate from `init_rewards_db.py` to pick up the
  fix. `SCHEMA_SQL` in `rewards_ledger.py` adds `IF NOT EXISTS`
  so reopening an existing DB is idempotent.
- **Daily cap query:** checking remaining daily budget is one
  fast query:
  `SELECT COALESCE(SUM(amount_lamports), 0) FROM rewards_ledger
  WHERE reserved_cap_date = ? AND status IN ('UNCLAIMED',
  'PENDING_SETTLEMENT', 'PAID')` — automatically excluding
  EXPIRED rows. Note: PAID rows still count toward the day they
  were earned (that day's budget stays consumed); live escrow is
  tracked separately by `total_reserved()`, which counts only
  UNCLAIMED + PENDING_SETTLEMENT.
- **45-day expiry:** unclaimed balances older than 45 days expire
  and their reserved cap returns to the pool. The expiry clock
  runs off **last activity** (the channel's latest accrual), per
  the earlier founder-recorded decision — a channel that keeps
  earning never expires, only fully idle balances do. Per-row
  `expires_at` is that row's deadline if the channel goes idle.
- **Cap-blocked accruals** are written as `BLOCKED_GUARD` rows
  (audit trail, no balance, no cap reserved) carrying the
  ORIGINAL idempotency key — the partial unique index excludes
  `BLOCKED_GUARD` rows, so a later retry of the same decision is
  NOT blocked by the guard row. (Proved in tests: blocked, guard
  row carries the original key, the same decision accrues fine
  the next day; two guard rows can share one key across days.)
  This replaced the earlier suffixed-key workaround
  (`{key}:BLOCKED:{day}`), which the founder's sanity check
  caught as fragile.
- **Flag 5 — cap date vs expiry roll (verified):**
  `reserved_cap_date` is set once at accrual from the accrual
  date and is never recomputed from `expires_at` — the schema
  separates the two fields and the code does too (verified by
  test: roll `expires_at` forward, `reserved_cap` for the
  original day is unchanged). Rolling an expiry never shifts
  which day's cap a past reward belongs to.
- **reserved_cap_date is UTC** (YYYY-MM-DD), per the schema note.
  (The earlier JSON store used Phoenix-local days — changed in
  the SQLite move.)
- **Verification methods are canonical uppercase** in storage
  (`MANUAL_TEST`, `REPLY_HASH`, `BIO_CODE`); `link_wallet()`
  normalizes lowercase input to these values.

## Spec (founder decision, Nov 28 — founder-changeable)

- Ledger Separation: Judge decisions log stays strictly immutable for evaluation auditing. Separate append-only Rewards Ledger keyed by youtube_channel_id tracking accrued_balance, reserved_cap_date, claim_status (UNCLAIMED | PENDING_SETTLEMENT | PAID | EXPIRED), and tx_signature.
- Minimum Settlement Threshold: accumulate 0.00001 SOL micro-rewards off-chain. Enforce a minimum on-chain claim threshold of 0.005 SOL (covering ~5.6x the ~0.00089 SOL Solana rent-exempt minimum).
- Cap & Treasury Accounting: deduct rewards from the 1 SOL/day cap at evaluation time (reservation model). Apply the 45-day claim expiry so unclaimed escrow recycles back to the treasury. Enforce Creator Pay rule (creators settled first; platform toll accounted separately).
- Phased Identity Verification (No OAuth): Phase A (Tests 1 & 2): manual mapping via simulated youtube_channel_ids (pay-guard blocks and deduplication). Phase B (Claim Portal MVP — Commenters): Reply-Hash Challenge. Phase C (Claim Portal MVP — Creators): Bio/About Code Challenge (llama-xxxx in channel description).

## Notes on the four pressure-test points

### 1. Solana rent trap — solved by the ledger, not by sending

A 0.00001 SOL reward (10,000 lamports) cannot be sent on-chain to
a brand-new, empty wallet: an uninitialized Solana system account
needs ~0.00089 SOL (~890,880 lamports) rent-exempt, nearly 90x the
reward. So **no per-comment on-chain sends, ever**. Rewards accrue
off-chain in `rewards_ledger.py` and settle only when a channel's
balance reaches **0.005 SOL** (5,000,000 lamports, ~5.6x rent).
Alternative considered: 0.002 SOL — not chosen; 0.005 leaves more
room above rent and batches casual commenters naturally. Creators
hit the threshold fast (500 APPROVEs = 0.005 SOL).

Correction to the pressure test's premise, recorded honestly: the
422-record figure it cites is the **Judge decisions log**
(`alchemist-decisions.jsonl`, 436 lines at integration time). That
log records **verdicts, not balances** — it stays immutable for
evaluation auditing and is never edited to fix a balance. The
rewards ledger is a **separate** store (SQLite, founder's exact
schema above), keyed by `youtube_channel_id`. The ledger schema was
drafted FIRST, before Test 1 runs — the founder's chosen order — so
Test 2's deduplication logic aligns with it (one comment event
accrues once per role via the partial unique index
`idx_active_idempotency`;
a replay is rejected).

### 2. Verification without OAuth — reply-hash first, bio-code for creators

Google's YouTube Data API OAuth production verification is slow,
invasive, and overkill for an MVP. No OAuth in the portal design.

**Phase B first — Reply-Hash Challenge (commenters).** The user
connects a Phantom/Solflare wallet on the claim portal and signs a
message (Sign-In With Solana). The portal gives a one-time hash.
The user posts that hash as a comment on a dedicated "Wallet Link"
video on the llamaXia YouTube channel. The existing comment watcher
(`watch_folder.py` + Judge chain) ingests comments and catches the
hash, binds YouTube Channel ID → Solana pubkey, and marks the
mapping verified. Commenters never have to edit their channel bio.
This is the first real verification to build because the watcher
already ingests comments — smallest build.

**Phase C — Bio/About Code Challenge (creators).** The creator
connects their wallet on the portal, signs a message, and gets a
short code (e.g. `llama-8f92`). They paste it into their YouTube
channel's "About" description. The watcher verifies it once via
public scrape/API and the mapping locks. Fits creators because they
control their About page.

**Mapping table schema** (stored by the portal; the ledger holds the
verified binding result in `pubkey` / `verification_method` /
`verified_at`):

| Field | Type | Notes |
|---|---|---|
| `channel_id` | string | YouTube channel ID (key) |
| `pubkey` | string | Solana wallet address, set only after verification |
| `verification_method` | `REPLY_HASH` \| `BIO_CODE` \| `MANUAL_TEST` | Which challenge proved it (canonical uppercase) |
| `verified_at` | ISO date | When the watcher confirmed the binding |
| `status` | `UNCLAIMED` \| `PENDING_SETTLEMENT` \| `PAID` \| `EXPIRED` | Mirrors the ledger claim_status |

One account per person, 18+, Americas only (same standing rules as
other payout rails). No VPN / fake location — that is a ban in every
payout system we have vetted, and the same applies here.

### 3. Retroactive accrual — earn first, claim later

Nobody links a wallet before knowing they earned something. The
watcher evaluates comments and logs the YouTube Channel ID
regardless of wallet status, so rewards sit in **Unclaimed Escrow**
in the ledger. The portal lookup works with **no wallet linked**:
`ledger.lookup(channel_id)` returns balance + status, and the portal
shows "You already have X SOL waiting from N videos" before any
connect-wallet step. `pending_verification()` lists channels over
the threshold with no wallet yet, so the portal can prompt exactly
those people.

### 4. Creator-first settlement & cap accounting — DECIDED Nov 28

**Reserve-at-Evaluation WITH 45-day expiry** (founder decision,
Nov 28, founder-changeable). When a reward is accrued it counts
against the 1 SOL/day cap **immediately**, whether or not the wallet
is linked yet. This protects the treasury from sudden claim spikes:
a creator earning 0.8 SOL in a day from viral engagement reserves
0.8 SOL of that day's cap at evaluation time, leaving 0.2 SOL —
a further 0.3 SOL accrual the same day is CAP-BLOCKED and logged,
not silently queued. (Proved in `test_rewards_ledger.py`.)

**45-day claim expiry:** an unclaimed balance older than 45 days
expires — `claim_status` becomes EXPIRED, the balance zeroes, and
its reserved cap returns to the treasury pool. This prevents
dead-cap lockup from abandoned accounts. A channel can earn again
after expiry; the new accrual starts a clean cycle. (Proved in
tests: 44 days old survives, 46 days old expires.)

**Creator Pay rule stands:** creators settle first
(`settlement_queue()` orders creators first, then oldest
first-accrued); the platform toll is accounted separately and never
deducted from the creator's balance. Wallet floor 0.1 SOL unchanged.

## What is NOT built (and what gates it)

- No claim portal. This doc is the design only.
- No wallet linking in production — `link_wallet()` records a
  verified binding; the proving (reply-hash / bio-code) is portal +
  watcher work, not built yet.
- No on-chain settlement — `mark_paid()` records a transaction
  signature after the fact; it sends nothing. Any devnet/mainnet
  transfer needs a separate founder go (Tests 3–4 in the Xander
  plan, still gated).
- No YouTube OAuth — deliberately excluded from the MVP.

## Build order (founder's chosen order)

1. Rewards ledger schema + module + tests — **DONE Nov 28, SQLite**
   (`rewards_ledger.py`, `test_rewards_ledger.py`, 58/58 after the
   partial-index patch + busy_timeout check; harness `init_rewards_db.py`).
2. Tests 1 & 2 — manual mapping, simulated channel IDs (see
   Xander plan note). Pay-guard blocks + dedup against the ledger
   schema.
3. Claim portal MVP, Phase B (reply-hash) for commenters.
4. Claim portal MVP, Phase C (bio-code) for creators.
5. Devnet settlement (Test 3) — only on founder go.

## Flagged follow-up — tag test runs in the Judge log (NOT implemented)

Founder suggestion (Nov 28): tag chain-test runs (e.g. `"env":
"test"`) in `alchemist-decisions.jsonl` metadata so production
analytics stay pure — chain-test runs append 14 eval lines per
run (450 → 464 in the last run).

Assessed, NOT implemented — deliberately:
- The log is written by **production code** (`log_decision()` in
  `alchemist-judge-agent.py`), not by the test harness. Tagging
  would mean threading an `env` parameter through `process_one`
  / the stub-agent path, changing the production record shape,
  and updating the Judge spec §7 schema. That is a production
  change to fix a test-hygiene problem.
- Tagging alone would NOT purify analytics: `judge_log_sql.py`
  loads with fixed `.get()` columns (it would ignore `env`
  silently) and `judge-weekly-review.py` also reads the log —
  both would need an `env` column + filter to actually exclude
  test lines.
- The 464 existing lines carry no `env` field, so a filter would
  face mixed semantics (absent = prod? or unknown?).
- No log lines were deleted or rewritten.

Recommended instead: redirect the chain test to a temp log —
monkeypatch `judge.LOG_PATH` inside `test_judge_chain.py` so test
runs never touch the production log at all. Test-only change, zero
production impact.

**DONE Nov 28, 2026 (founder go):** `test_judge_chain.py` now
monkeypatches `judge.LOG_PATH` to a temp file (works cleanly —
`log_decision()` opens the module-global `LOG_PATH` at call time).
The test snapshots the production log (line count + sha256) before
the run and asserts it is byte-identical after; all 14 eval lines
land in the temp log. Chain test 11/11, production log stayed
506/506. No production code touched, no log lines deleted or
rewritten.

## Concurrency — one connection per thread (Test 2 lesson, Nov 28)

Test 2 surfaced a critical rule: a single sqlite3 connection
shared across threads dies with `check_same_thread` and deadlocks
a bounded queue (the producer blocks forever). The fix — one
connection per thread/worker on the same DB file, under WAL mode —
is now the standing rule for any watcher, settlement, or expiry
code that touches the ledger:

- **Never share a sqlite3 connection across threads.** Each
  thread/worker opens its own connection via `_connect()` (which
  sets `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`,
  and `PRAGMA busy_timeout = 5000` on every connection).
- **WAL + busy_timeout only help when each thread has its own
  connection.** The 5000 ms busy timeout lets a brief write lock
  wait instead of failing; it does not rescue a shared
  connection — that fails at the Python level before SQLite
  ever sees the write.
- Enforced by test: `test_connection_pragmas` asserts a fresh
  connection reports `foreign_keys = 1`, `journal_mode = wal`,
  and `busy_timeout = 5000`.

## Files

- Pressure test (verbatim): `claim-flow-pressure-test-nov28.md`
- Ledger module: `rewards_ledger.py` (SQLite, founder schema with
  the one partial-index deviation recorded above)
- Ledger tests: `test_rewards_ledger.py` (57/57, bridge venv)
- Ledger DB harness: `init_rewards_db.py`
- Judge spec pointer: `judge-spec-v1.3.md` §16
- Xander plan note: `~/workspace/your_files/xander-payments-real-testing-plan-nov20.md`
