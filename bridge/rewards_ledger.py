# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""llamaXia Rewards Ledger — off-chain accrual for Judge APPROVE rewards.

SQLite-backed, Nov 28, 2026. Replaces the earlier JSON store; the
founder's SQL schema is implemented in SCHEMA_SQL below, with ONE
founder-directed deviation: the column-level UNIQUE on
idempotency_key was dropped in favour of the partial unique index
idx_active_idempotency (see the SCHEMA_SQL comment for why).
Local only. Pay settles through this ledger only when the caller
supplies an on-chain tx_signature — devnet only since Dec 6, 2026
(founder written go); mainnet off, $0 real moved. No network calls,
no on-chain sends — this module only tracks who earned what
off-chain. (Before Dec 6, 2026, pay was disabled.)

Storage decision (founder, Nov 28): SQLite (stdlib sqlite3, zero
new dependencies) for the ledger, so uniqueness, checks, and the
daily-cap query are enforced at the storage layer. The Judge
decisions log (`alchemist-decisions.jsonl`) stays JSONL, immutable,
for evaluation auditing — only the ledger moved to SQLite.

Why this exists (the rent trap): a Solana reward of 0.00001 SOL
(10,000 lamports) cannot be sent on-chain to a brand-new, empty
wallet — an uninitialized account needs ~0.00089 SOL (~890,880
lamports) to be rent-exempt, nearly 90x the reward. So rewards
accumulate OFF-CHAIN here and settle on-chain only when a channel's
balance reaches the claim threshold.

Decided rules (founder, Nov 28 — founder-changeable, change them
only with his go):
- Reward: 0.00001 SOL (10,000 lamports) per Judge APPROVE.
- Claim threshold: 0.005 SOL (5,000,000 lamports), enforced by the
  settlement_batches CHECK. Alternative considered: 0.002 SOL.
  Threshold covers ~5.6x the rent-exempt minimum.
- Cap reservation: rewards reserve against the 1 SOL/day cap AT
  EVALUATION time (when accrued), whether or not the wallet is
  linked yet. Daily cap query (founder's):
  SELECT COALESCE(SUM(amount_lamports), 0) FROM rewards_ledger
  WHERE reserved_cap_date = ? AND status IN
  ('UNCLAIMED', 'PENDING_SETTLEMENT', 'PAID') — EXPIRED rows are
  excluded automatically. Note: PAID rows still count toward the
  day they were earned (that day's budget stays consumed); live
  escrow is tracked separately by total_reserved(), which counts
  only UNCLAIMED + PENDING_SETTLEMENT.
- Claim expiry: 45 days. Expiry clock runs off LAST ACTIVITY (the
  channel's latest accrual), per the earlier founder-recorded
  decision: a channel that keeps earning never expires, only fully
  idle balances do. Expired rows flip to EXPIRED and their reserved
  cap returns to the pool. Per-row expires_at (created_at + 45 days)
  is the row-level deadline if the channel goes idle.
- Creator Pay: creators settle first; the platform toll is
  accounted separately, never taken from the creator.
- Cap-blocked accruals are NOT silently dropped: they are written
  as BLOCKED_GUARD rows (audit trail) carrying the ORIGINAL
  idempotency_key. They reserve no cap and accrue no balance.
  Uniqueness is enforced ONLY by the partial unique index
  idx_active_idempotency (WHERE status != 'BLOCKED_GUARD'), so a
  guard row never blocks a later retry of the same decision.
  This replaced the earlier suffixed-key workaround
  ("{key}:BLOCKED:{day}"), per the founder's Nov 28 sanity-check
  fix (option (a) — partial index — picked over a separate audit
  table). The column-level UNIQUE on idempotency_key was dropped
  for exactly this reason: it would still reject the retry even
  with the partial index in place.
- reserved_cap_date is a UTC date (YYYY-MM-DD), per the founder's
  schema note. (The earlier JSON store used Phoenix-local days.)

Amounts are integer lamports throughout — no floats, no rounding.
Every connection is opened with PRAGMA foreign_keys = ON,
PRAGMA journal_mode = WAL, and PRAGMA busy_timeout = 5000:
SQLite ignores foreign keys unless enabled per connection, WAL
prevents lock contention when the folder watcher writes new
UNCLAIMED entries while a settlement or expiry check runs, and the
busy timeout lets a brief write lock wait instead of failing.
Concurrency rule (Test 2 lesson, Nov 28): one sqlite3 connection
per thread/worker on the same DB file — never share a connection
across threads. A shared connection dies with check_same_thread
and the bounded queue deadlocks; WAL + busy_timeout only help
when each thread opens its own connection.
"""

import hmac
import os
import sqlite3
import sys
import uuid
from datetime import date, datetime, timedelta, timezone

from integrity import chain_hmac, get_hmac_key

# HMAC chain (pen-test Dec 9, 2026, M-6): per-row HMAC over the
# immutable accrual fields, chained via prev_hmac. Key from env
# only (LLAMAXIA_HMAC_KEY, see integrity.py); no key -> rows are
# written unsigned and verify_ledger() reports them as such.
# Signed payload fields (immutable at accrual; status and
# settlement_batch_id are deliberately excluded — settlement flips
# them and re-signing would hide the original accrual):
LEDGER_HMAC_FIELDS = (
    "entry_id", "idempotency_key", "judge_record_id",
    "youtube_channel_id", "role", "amount_lamports",
    "reserved_cap_date", "expires_at", "created_at",
)

_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def is_valid_solana_pubkey(pubkey):
    """Validate a Solana pubkey: base58, decoding to exactly 32 bytes.

    Pure-stdlib base58 decode (no new dependency). Returns False
    for non-strings, bad characters, and wrong decoded length.
    """
    if not isinstance(pubkey, str) or not pubkey:
        return False
    if any(ch not in _BASE58_ALPHABET for ch in pubkey):
        return False
    # Base58 decode: leading '1's are zero bytes.
    num = 0
    for ch in pubkey:
        num = num * 58 + _BASE58_ALPHABET.index(ch)
    decoded = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    leading_zeros = len(pubkey) - len(pubkey.lstrip("1"))
    return len(bytes(leading_zeros) + decoded) == 32

LAMPORTS_PER_SOL = 1_000_000_000

# Phase 1 rate, LOCKED (see solana-rail.md): 0.00001 SOL / interaction.
REWARD_LAMPORTS = 10_000
# Rent-exempt minimum for an uninitialized system account (~0.00089 SOL).
RENT_EXEMPT_LAMPORTS = 890_880
# Minimum on-chain claim threshold (founder decision, Nov 28).
# 0.005 SOL = ~5.6x the rent-exempt minimum.
CLAIM_THRESHOLD_LAMPORTS = 5_000_000
# Alternative threshold considered and NOT chosen: 0.002 SOL.
ALT_CLAIM_THRESHOLD_LAMPORTS = 2_000_000
# Daily cap, Phase 1 LOCKED: 1 SOL/day. Wallet floor: 0.1 SOL.
DAILY_CAP_LAMPORTS = 1_000_000_000
WALLET_FLOOR_LAMPORTS = 100_000_000
# Claim expiry, founder decision Nov 28: unclaimed balances older
# than this return to the treasury pool.
CLAIM_EXPIRY_DAYS = 45

# claim_status values (founder schema, Nov 28).
UNCLAIMED = "UNCLAIMED"
PENDING_SETTLEMENT = "PENDING_SETTLEMENT"
PAID = "PAID"
EXPIRED = "EXPIRED"
BLOCKED_GUARD = "BLOCKED_GUARD"

# verification_method values (founder schema, Nov 28).
MANUAL_TEST = "MANUAL_TEST"
REPLY_HASH = "REPLY_HASH"
BIO_CODE = "BIO_CODE"

# Founder's schema, with ONE deliberate deviation (Nov 28 sanity-check
# fix, founder-directed): the original draft declared
# `idempotency_key TEXT NOT NULL UNIQUE`. That column-level UNIQUE
# would reject a next-day retry of a cap-blocked decision even with
# the partial index below in place, because a BLOCKED_GUARD row
# carrying the original key would collide with the retry. So the
# column is now plain `TEXT NOT NULL` and uniqueness is enforced
# ONLY by the partial unique index idx_active_idempotency
# (WHERE status != 'BLOCKED_GUARD'). Guard rows carry the original
# key; active/settled rows stay unique. Everything else in the
# schema is verbatim from the founder's draft.
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rewards_ledger (
    entry_id          TEXT PRIMARY KEY,
    idempotency_key   TEXT NOT NULL,
    judge_record_id   TEXT NOT NULL,
    youtube_channel_id TEXT NOT NULL,
    role              TEXT NOT NULL CHECK (role IN ('CREATOR', 'COMMENTER')),
    amount_lamports   INTEGER NOT NULL,
    reserved_cap_date TEXT NOT NULL,
    expires_at        TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'UNCLAIMED'
                      CHECK (status IN ('UNCLAIMED', 'PENDING_SETTLEMENT', 'PAID', 'EXPIRED', 'BLOCKED_GUARD')),
    settlement_batch_id TEXT,
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    row_hmac          TEXT,
    prev_hmac         TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_active_idempotency
    ON rewards_ledger(idempotency_key) WHERE status != 'BLOCKED_GUARD';
CREATE INDEX IF NOT EXISTS idx_channel_status ON rewards_ledger(youtube_channel_id, status);
CREATE INDEX IF NOT EXISTS idx_cap_date ON rewards_ledger(reserved_cap_date, status);
CREATE INDEX IF NOT EXISTS idx_expiry ON rewards_ledger(expires_at, status);

CREATE TABLE IF NOT EXISTS wallet_bindings (
    youtube_channel_id TEXT PRIMARY KEY,
    solana_pubkey      TEXT UNIQUE,
    verification_method TEXT CHECK (verification_method IN ('MANUAL_TEST', 'REPLY_HASH', 'BIO_CODE')),
    challenge_hash     TEXT,
    status             TEXT NOT NULL DEFAULT 'UNVERIFIED'
                       CHECK (status IN ('UNVERIFIED', 'PENDING', 'VERIFIED', 'REVOKED')),
    verified_at        TEXT
);

CREATE TABLE IF NOT EXISTS settlement_batches (
    batch_id           TEXT PRIMARY KEY,
    youtube_channel_id TEXT NOT NULL,
    solana_pubkey      TEXT NOT NULL,
    total_lamports     INTEGER NOT NULL CHECK (total_lamports >= 5000000),
    platform_toll_lamports INTEGER NOT NULL DEFAULT 0,
    tx_signature       TEXT UNIQUE,
    status             TEXT NOT NULL CHECK (status IN ('SIMULATED_BLOCKED', 'SUBMITTED', 'CONFIRMED', 'FAILED')),
    created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# Founder's daily-cap query, verbatim.
DAILY_CAP_QUERY = """
SELECT COALESCE(SUM(amount_lamports), 0) FROM rewards_ledger
WHERE reserved_cap_date = ?
AND status IN ('UNCLAIMED', 'PENDING_SETTLEMENT', 'PAID')
"""


def _utc_today():
    return datetime.now(timezone.utc).date()


def _connect(db_path):
    """Open a ledger connection with the required pragmas.

    PRAGMA foreign_keys = ON (SQLite ignores FK constraints unless
    enabled per connection), PRAGMA journal_mode = WAL (no lock
    contention between the watcher writing UNCLAIMED rows and a
    settlement/expiry check reading them), and PRAGMA busy_timeout
    = 5000 (a brief write lock waits up to 5s instead of failing).
    Callers must still open one connection per thread — see the
    module docstring concurrency rule.
    """
    is_new = not os.path.exists(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    if is_new:
        # Pen-test Dec 9, 2026 (M-6 / L-8): ledger DB is 0600 on
        # creation — the rewards data is not world-readable.
        try:
            os.chmod(db_path, 0o600)
        except OSError:
            pass
    return conn


def _row_payload(row):
    """Signed payload for one ledger row (immutable fields only)."""
    return {f: row[f] for f in LEDGER_HMAC_FIELDS}


def _last_row_hmac(conn):
    row = conn.execute(
        "SELECT row_hmac FROM rewards_ledger ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    return row[0] if row else None


def _sign_row(conn, row_dict):
    """Compute (row_hmac, prev_hmac) for a new row, or (None, prev)."""
    key = get_hmac_key()
    prev = _last_row_hmac(conn)
    if not key:
        return None, prev
    return chain_hmac(key, prev, _row_payload(row_dict)), prev


def verify_ledger(db_path, key=None):
    """Verify the HMAC chain of a ledger DB.

    Returns {"ok", "checked", "signed", "unsigned", "bad", "reason"}.
    ``ok`` is True only when a key was supplied, every row is
    signed, and every link recomputes over the immutable fields.
    Rows written before the chain existed (or with no key set) are
    reported as unsigned, not silently passed. Read-only.
    """
    key = key if key is not None else get_hmac_key()
    result = {"ok": False, "checked": 0, "signed": 0, "unsigned": 0,
              "bad": [], "reason": ""}
    if not os.path.exists(db_path):
        result["reason"] = "ledger DB not found"
        return result
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM rewards_ledger ORDER BY rowid").fetchall()
    finally:
        conn.close()
    if not key:
        result["reason"] = "no HMAC key in environment (LLAMAXIA_HMAC_KEY unset)"
        result["checked"] = len(rows)
        result["unsigned"] = len(rows)
        return result
    prev = None
    for row in rows:
        row = dict(row)
        result["checked"] += 1
        digest = row.get("row_hmac")
        if not digest:
            result["unsigned"] += 1
            result["bad"].append({"entry_id": row.get("entry_id"),
                                  "reason": "unsigned row"})
            prev = None
            continue
        if row.get("prev_hmac") != prev:
            result["bad"].append({"entry_id": row.get("entry_id"),
                                  "reason": "prev_hmac does not match previous row"})
        elif not hmac.compare_digest(
                chain_hmac(key, prev, _row_payload(row)), digest):
            result["bad"].append({"entry_id": row.get("entry_id"),
                                  "reason": "row_hmac mismatch (row tampered)"})
        else:
            result["signed"] += 1
        prev = digest
    result["ok"] = (not result["bad"] and result["unsigned"] == 0
                    and result["checked"] > 0)
    result["reason"] = ("chain verified" if result["ok"]
                        else f"{len(result['bad'])} bad row(s), "
                             f"{result['unsigned']} unsigned")
    return result


# --- On-chain settlement verification (pen-test Dec 9, 2026, M-5) ---
# mark_paid() flips rows to PAID only on a VERIFIED transaction.
# Verification is done by a caller-supplied verifier — a callable
# (tx_signature, expected_amount_lamports, expected_recipient) ->
# dict with keys: verified (bool), confirmed (bool), err (None or
# error), amount_lamports (int), recipient (str). Tests pass fakes;
# production passes a verifier built on the Solana RPC
# get_transaction call (see make_rpc_verifier). No live network is
# ever touched by this module itself.

def check_tx_verification(verification, expected_amount_lamports,
                          expected_recipient):
    """Check one verification dict: confirmed, no error, amount and
    recipient match. Returns (ok, reason)."""
    if not isinstance(verification, dict):
        return False, "verifier returned no verification record"
    if verification.get("verified") is False:
        return False, str(verification.get("reason") or "verifier reported not verified")
    if not verification.get("confirmed", True):
        return False, "transaction not confirmed"
    if verification.get("err") is not None:
        return False, f"transaction failed on-chain: {verification.get('err')}"
    if verification.get("amount_lamports") is not None and int(
            verification["amount_lamports"]) != int(expected_amount_lamports):
        return False, "transaction amount does not match settlement amount"
    if verification.get("recipient") is not None and str(
            verification["recipient"]) != str(expected_recipient):
        return False, "transaction recipient does not match bound wallet"
    return True, ""


def make_rpc_verifier(get_transaction):
    """Build a verifier from a get_transaction callable.

    ``get_transaction(tx_signature)`` must return a NORMALIZED dict
    {"confirmed": bool, "err": ..., "amount_lamports": int,
    "recipient": str} — e.g. parsed from the Solana RPC
    get_transaction response (confirmed commitment, meta.err,
    post/pre balance diff on the recipient account). Or it may
    return a raw RPC response object/dict, which is parsed
    best-effort by _normalize_rpc_tx(). The verifier never marks a
    tx verified when the fetch fails or the shape is unrecognised.
    """
    def verifier(tx_signature, expected_amount_lamports, expected_recipient):
        try:
            raw = get_transaction(tx_signature)
        except Exception as exc:  # noqa: BLE001 — fetch failure = unverified
            return {"verified": False, "confirmed": False, "err": None,
                    "amount_lamports": None, "recipient": None,
                    "reason": f"get_transaction failed: {type(exc).__name__}"}
        norm = _normalize_rpc_tx(raw)
        if norm is None:
            return {"verified": False, "confirmed": False, "err": None,
                    "amount_lamports": None, "recipient": None,
                    "reason": "get_transaction returned an unrecognised shape"}
        ok, reason = check_tx_verification(norm, expected_amount_lamports,
                                           expected_recipient)
        return {**norm, "verified": ok, "reason": reason if not ok else ""}
    return verifier


def _normalize_rpc_tx(raw):
    """Parse a Solana get_transaction response into a normalized dict.

    Accepts an already-normalized dict (returned as-is when it has
    the expected keys), a dict shaped like the RPC JSON
    (result.transaction.meta.err, result.transaction.message.
    accountKeys, result.meta.preBalances/postBalances), or a
    solders RpcTransaction object (value.transaction.meta.err,
    .transaction.message.account_keys, .meta.pre_balances /
    post_balances). Returns None when the shape is unrecognised or
    the tx is absent (value/result None).
    """
    if raw is None:
        return None
    if isinstance(raw, dict) and "confirmed" in raw and "err" in raw:
        return raw
    # Unwrap solana-py RpcResponse / plain {"result": ...} / {"value": ...}
    node = raw
    for key in ("value", "result"):
        if isinstance(node, dict) and key in node:
            node = node[key]
            break
    else:
        if hasattr(raw, "value"):
            node = raw.value
    if node is None:
        return None
    try:
        if isinstance(node, dict):
            tx = node.get("transaction") or {}
            meta = tx.get("meta") or node.get("meta") or {}
            err = meta.get("err")
            msg = tx.get("message") or {}
            keys = msg.get("accountKeys") or msg.get("account_keys") or []
            pre = meta.get("preBalances") or meta.get("pre_balances") or []
            post = meta.get("postBalances") or meta.get("post_balances") or []
            recipient = str(keys[1]) if len(keys) > 1 else None
            amount = (int(post[1]) - int(pre[1])) if len(post) > 1 and len(pre) > 1 else None
        else:
            txn = getattr(node, "transaction", None)
            meta = getattr(txn, "meta", None) if txn is not None else None
            err = getattr(meta, "err", None) if meta is not None else None
            msg = getattr(txn, "message", None) if txn is not None else None
            keys = getattr(msg, "account_keys", []) if msg is not None else []
            pre = getattr(meta, "pre_balances", []) if meta is not None else []
            post = getattr(meta, "post_balances", []) if meta is not None else []
            recipient = str(keys[1]) if len(keys) > 1 else None
            amount = (int(post[1]) - int(pre[1])) if len(post) > 1 and len(pre) > 1 else None
    except (AttributeError, TypeError, ValueError, IndexError):
        return None
    return {"confirmed": True, "err": err,
            "amount_lamports": amount, "recipient": recipient}


def create_tables(conn):
    """Create the founder's schema (idempotent)."""
    conn.executescript(SCHEMA_SQL)
    # Migration for DBs created before the M-6 HMAC columns existed:
    # CREATE TABLE IF NOT EXISTS never adds columns to an old table.
    cols = {r[1] for r in conn.execute(
        "PRAGMA table_info('rewards_ledger')").fetchall()}
    for col in ("row_hmac", "prev_hmac"):
        if col not in cols:
            conn.execute(
                f"ALTER TABLE rewards_ledger ADD COLUMN {col} TEXT")
    conn.commit()


class RewardsLedger:
    """Off-chain rewards ledger, keyed by YouTube channel ID.

    SQLite store at db_path; schema created on first open. Local
    only; nothing here touches the network or a wallet.

    Pass `today` (a datetime.date) in tests to control the clock;
    production uses the current UTC date.
    """

    def __init__(self, db_path, today=None):
        self.db_path = db_path
        self._today = today or _utc_today()
        self._conn = _connect(db_path)
        create_tables(self._conn)

    def close(self):
        self._conn.close()

    # -- helpers -----------------------------------------------------
    def _binding(self, channel_id):
        row = self._conn.execute(
            "SELECT * FROM wallet_bindings WHERE youtube_channel_id = ?",
            (channel_id,)).fetchone()
        return dict(row) if row else None

    def _channel_rows(self, channel_id):
        return [dict(r) for r in self._conn.execute(
            "SELECT * FROM rewards_ledger WHERE youtube_channel_id = ?",
            (channel_id,)).fetchall()]

    def _aggregate(self, channel_id):
        """Channel-level view built from ledger rows + binding."""
        rows = self._channel_rows(channel_id)
        live = [r for r in rows if r["status"] != BLOCKED_GUARD]
        if not live:
            return None
        balance = sum(r["amount_lamports"] for r in live
                      if r["status"] in (UNCLAIMED, PENDING_SETTLEMENT))
        if any(r["status"] == PENDING_SETTLEMENT for r in live):
            status = PENDING_SETTLEMENT
        elif any(r["status"] == UNCLAIMED for r in live):
            status = UNCLAIMED
        elif any(r["status"] == PAID for r in live):
            status = PAID
        else:
            status = EXPIRED
        binding = self._binding(channel_id)
        first = min((r["created_at"] for r in live), default=None)
        return {
            "channel_id": channel_id,
            "balance_lamports": balance,
            "balance_sol": balance / LAMPORTS_PER_SOL,
            "claim_status": status,
            "is_creator": any(r["role"] == "CREATOR" for r in live),
            "first_accrued": first,
            "pubkey": binding["solana_pubkey"] if binding else None,
            "verification_method": binding["verification_method"] if binding else None,
            "verified_at": binding["verified_at"] if binding else None,
            "claimable": (status == UNCLAIMED
                          and balance >= CLAIM_THRESHOLD_LAMPORTS
                          and binding is not None
                          and binding["solana_pubkey"] is not None),
        }

    # -- accrual -----------------------------------------------------
    def accrue(self, channel_id, decision_id, amount_lamports=REWARD_LAMPORTS,
               is_creator=False, on_date=None, video_id=None, comment_id=None):
        """Accrue one Judge APPROVE reward for a channel.

        idempotency_key is "{video_id}:{comment_id}:{role}" — one
        comment event may generate TWO valid rows (one CREATOR, one
        COMMENTER); a replay of the same key on an ACTIVE row is
        rejected by the partial unique index idx_active_idempotency
        (Test 2 dedup). When video/comment ids are not supplied
        (e.g. legacy callers), the Judge decision id stands in as
        the comment id and video is "UNKNOWN".

        Returns {"accrued": True, ...} on success, or
        {"accrued": False, "reason": ...} when nothing was added:
        - "duplicate_decision": this event already accrued
          (idempotency — UNIQUE idempotency_key).
        - "daily_cap_exceeded": reserving this reward would breach
          the 1 SOL/day cap for that date. The attempt is written
          as a BLOCKED_GUARD row (audit trail, no balance, no cap
          reserved) carrying the ORIGINAL idempotency key — the
          partial unique index excludes BLOCKED_GUARD rows, so a
          later retry is NOT blocked by it.
        Cap is reserved at evaluation time, wallet or no wallet.

        Pen-test Dec 9, 2026 (M-8): the amount MUST equal the locked
        phase rate REWARD_LAMPORTS (10,000). Any other amount —
        including 0, negative, or a bulk 300,000,000-lamport accrual
        — is refused with reason "invalid_amount" and writes nothing.
        (M-7): the cap check and the insert run in ONE
        BEGIN IMMEDIATE transaction, so concurrent accrues cannot
        both pass the check and overshoot the daily cap. (M-6): the
        inserted row carries a chained HMAC over its immutable fields.
        """
        # M-8: amount is pinned to the locked phase rate. A bool is
        # an int subclass — reject it explicitly, and reject floats.
        if (isinstance(amount_lamports, bool)
                or not isinstance(amount_lamports, int)
                or amount_lamports != REWARD_LAMPORTS):
            return {"accrued": False, "reason": "invalid_amount"}
        role = "CREATOR" if is_creator else "COMMENTER"
        vid = video_id or "UNKNOWN"
        cid = comment_id or decision_id
        key = f"{vid}:{cid}:{role}"
        day = (on_date or self._today).isoformat()
        expires = (datetime.fromisoformat(day).date()
                   + timedelta(days=CLAIM_EXPIRY_DAYS)).isoformat()
        entry_id = str(uuid.uuid4())
        # M-7: BEGIN IMMEDIATE takes the write lock BEFORE the cap
        # check, so the check-then-insert is one atomic step. The
        # connection is otherwise in the default deferred mode, so
        # this explicit BEGIN is the transaction; commit()/rollback()
        # below close it.
        try:
            self._conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            pass  # already in a transaction (nested caller) — proceed
        try:
            if self.reserved_cap(day) + amount_lamports > DAILY_CAP_LAMPORTS:
                row = {"entry_id": entry_id, "idempotency_key": key,
                       "judge_record_id": decision_id,
                       "youtube_channel_id": channel_id, "role": role,
                       "amount_lamports": amount_lamports,
                       "reserved_cap_date": day, "expires_at": expires,
                       "created_at": day}
                digest, prev = _sign_row(self._conn, row)
                self._conn.execute(
                    """INSERT OR IGNORE INTO rewards_ledger
                       (entry_id, idempotency_key, judge_record_id,
                        youtube_channel_id, role, amount_lamports,
                        reserved_cap_date, expires_at, status, created_at,
                        row_hmac, prev_hmac)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (entry_id, key, decision_id, channel_id,
                     role, amount_lamports, day, expires, BLOCKED_GUARD, day,
                     digest, prev))
                self._conn.commit()
                return {"accrued": False, "reason": "daily_cap_exceeded"}
            row = {"entry_id": entry_id, "idempotency_key": key,
                   "judge_record_id": decision_id,
                   "youtube_channel_id": channel_id, "role": role,
                   "amount_lamports": amount_lamports,
                   "reserved_cap_date": day, "expires_at": expires,
                   "created_at": day}
            digest, prev = _sign_row(self._conn, row)
            self._conn.execute(
                """INSERT INTO rewards_ledger
                   (entry_id, idempotency_key, judge_record_id,
                    youtube_channel_id, role, amount_lamports,
                    reserved_cap_date, expires_at, status, created_at,
                    row_hmac, prev_hmac)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (entry_id, key, decision_id, channel_id,
                 role, amount_lamports, day, expires, UNCLAIMED, day,
                 digest, prev))
            self._conn.commit()
        except sqlite3.IntegrityError:
            try:
                self._conn.rollback()
            except sqlite3.OperationalError:
                pass
            return {"accrued": False, "reason": "duplicate_decision"}
        agg = self._aggregate(channel_id)
        return {"accrued": True, "channel_id": channel_id,
                "balance_lamports": agg["balance_lamports"],
                "balance_sol": agg["balance_sol"]}

    # -- lookup (unclaimed escrow: works with NO wallet linked) -----
    def lookup(self, channel_id):
        """Balance + status for a channel, wallet linked or not.

        This is the "earn first, claim later" lookup: the portal
        shows "You already have X SOL waiting" before any wallet
        is connected. Returns None when the channel never earned
        (a cap-blocked-only channel also returns None — guard rows
        carry no balance).
        """
        return self._aggregate(channel_id)

    def pending_verification(self):
        """Channels over threshold but with no wallet linked yet."""
        out = []
        for (cid,) in self._conn.execute(
                "SELECT DISTINCT youtube_channel_id FROM rewards_ledger "
                "WHERE status = ?", (UNCLAIMED,)).fetchall():
            agg = self._aggregate(cid)
            if (agg and agg["balance_lamports"] >= CLAIM_THRESHOLD_LAMPORTS
                    and agg["pubkey"] is None):
                out.append(cid)
        return out

    # -- wallet linking (binding only; verification is portal/watcher)
    def link_wallet(self, channel_id, pubkey, verification_method):
        """Record a verified YouTube Channel ID -> Solana pubkey
        binding. The portal/watcher does the proving (reply-hash or
        bio-code); this only stores the verified result. Method is
        normalized to the schema's canonical uppercase value.
        """
        if not self._channel_rows(channel_id):
            return {"linked": False, "reason": "unknown_channel"}
        # Pen-test Dec 9, 2026 (L-8): validate the pubkey format
        # here, not at send time — base58 decoding to exactly 32 bytes.
        if not is_valid_solana_pubkey(pubkey):
            return {"linked": False, "reason": "bad_pubkey"}
        method = str(verification_method).upper()
        if method not in (MANUAL_TEST, REPLY_HASH, BIO_CODE):
            return {"linked": False, "reason": "bad_verification_method"}
        try:
            self._conn.execute(
                """INSERT INTO wallet_bindings
                   (youtube_channel_id, solana_pubkey,
                    verification_method, status, verified_at)
                   VALUES (?, ?, ?, 'VERIFIED', ?)
                   ON CONFLICT(youtube_channel_id) DO UPDATE SET
                     solana_pubkey = excluded.solana_pubkey,
                     verification_method = excluded.verification_method,
                     status = 'VERIFIED',
                     verified_at = excluded.verified_at""",
                (channel_id, pubkey, method, self._today.isoformat()))
            self._conn.commit()
        except sqlite3.IntegrityError:
            return {"linked": False, "reason": "pubkey_already_bound"}
        agg = self._aggregate(channel_id)
        return {"linked": True, "channel_id": channel_id,
                "claimable": agg["claimable"] if agg else False}

    # -- settlement --------------------------------------------------
    def settlement_queue(self):
        """Claimable (channel, role) groups in settlement order:
        creators first, then oldest first-accrued. The platform
        toll is accounted separately and never deducted from the
        creator here."""
        groups = {}
        for r in self._conn.execute(
                "SELECT * FROM rewards_ledger WHERE status = ?",
                (UNCLAIMED,)).fetchall():
            row = dict(r)
            key = (row["youtube_channel_id"], row["role"])
            g = groups.setdefault(key, {"balance": 0, "first": row["created_at"]})
            g["balance"] += row["amount_lamports"]
            g["first"] = min(g["first"], row["created_at"])
        out = []
        for (cid, role), g in groups.items():
            agg = self._aggregate(cid)
            if (agg and agg["pubkey"] is not None
                    and g["balance"] >= CLAIM_THRESHOLD_LAMPORTS
                    and agg["claim_status"] == UNCLAIMED):
                out.append({"channel_id": cid,
                            "balance_lamports": g["balance"],
                            "is_creator": role == "CREATOR",
                            "pubkey": agg["pubkey"],
                            "first_accrued": g["first"]})
        out.sort(key=lambda e: (not e["is_creator"], e["first_accrued"]))
        for e in out:
            e.pop("first_accrued")
        return out

    def begin_settlement(self, channel_id, tx_signature=None):
        """Flip UNCLAIMED rows to PENDING_SETTLEMENT (two-phase
        settlement, Nov 28 2026 hardening).

        Call this IMMEDIATELY after send returns a signature and
        BEFORE awaiting confirmation, passing tx_signature: the
        signature is recorded in-flight (settlement_batches row,
        status 'SUBMITTED') so a crash between send and confirmation
        leaves an unambiguous in-flight record instead of UNCLAIMED
        rows with no signature — recovery is then just the
        reconciliation check, never a blind re-send. Without
        tx_signature the old behavior holds (flip only, no batch
        row yet); mark_paid still creates the CONFIRMED row then."""
        agg = self._aggregate(channel_id)
        if agg is None or not agg["claimable"]:
            return {"started": False, "reason": "not_claimable"}
        batch_id = None
        if tx_signature is not None:
            existing = self._conn.execute(
                "SELECT batch_id, status FROM settlement_batches "
                "WHERE tx_signature = ?",
                (tx_signature,)).fetchone()
            if existing is not None:
                return {"started": False,
                        "reason": "tx_signature_already_recorded",
                        "batch_id": existing["batch_id"],
                        "status": existing["status"]}
            binding = self._binding(channel_id)
            batch_id = str(uuid.uuid4())
            self._conn.execute(
                """INSERT INTO settlement_batches
                   (batch_id, youtube_channel_id, solana_pubkey,
                    total_lamports, platform_toll_lamports, tx_signature,
                    status)
                   VALUES (?, ?, ?, ?, ?, ?, 'SUBMITTED')""",
                (batch_id, channel_id, binding["solana_pubkey"],
                 agg["balance_lamports"], 0, tx_signature))
        self._conn.execute(
            "UPDATE rewards_ledger SET status = ? "
            "WHERE youtube_channel_id = ? AND status = ?",
            (PENDING_SETTLEMENT, channel_id, UNCLAIMED))
        self._conn.commit()
        return {"started": True, "channel_id": channel_id,
                "amount_lamports": agg["balance_lamports"],
                "batch_id": batch_id, "status": "SUBMITTED"
                if batch_id else "PENDING_SETTLEMENT"}

    def mark_paid(self, channel_id, tx_signature, platform_toll_lamports=0,
                  verifier=None):
        """Record an on-chain settlement. Does NOT send anything —
        the caller (devnet/mainnet step, founder go required) does
        the transfer; this only records its signature and writes
        the CONFIRMED settlement_batches row.

        Pen-test Dec 9, 2026 (M-5): rows flip to PAID ONLY on a
        verified transaction. ``verifier`` is a callable
        (tx_signature, amount_lamports, recipient) -> verification
        dict (see check_tx_verification / make_rpc_verifier). With
        no verifier, or a verifier that reports the tx unconfirmed /
        failed / mismatched, the rows stay PENDING_SETTLEMENT —
        the unverified-pending state, never PAID — and the caller
        gets {"paid": False, "reason": "tx_verification_required"}
        or "tx_not_verified". Verification is checked AFTER the
        submitted-signature mismatch guard, so a mismatched
        signature still refuses loudly first.
        """
        agg = self._aggregate(channel_id)
        if agg is None or agg["claim_status"] != PENDING_SETTLEMENT:
            return {"paid": False, "reason": "not_pending_settlement"}
        amount = agg["balance_lamports"]
        binding = self._binding(channel_id)
        submitted = self._conn.execute(
            "SELECT batch_id, tx_signature FROM settlement_batches "
            "WHERE youtube_channel_id = ? AND status = 'SUBMITTED'",
            (channel_id,)).fetchone()
        if submitted is not None:
            if submitted["tx_signature"] != tx_signature:
                return {"paid": False,
                        "reason": "submitted_signature_mismatch",
                        "submitted_tx_signature": submitted["tx_signature"]}
        # M-5 gate: verify before flipping anything to PAID.
        if verifier is None:
            return {"paid": False, "reason": "tx_verification_required",
                    "note": "rows stay PENDING_SETTLEMENT (unverified-pending); "
                            "pass a verifier built on RPC get_transaction."}
        verification = verifier(tx_signature, amount,
                                binding["solana_pubkey"] if binding else None)
        ok, reason = check_tx_verification(
            verification, amount,
            binding["solana_pubkey"] if binding else None)
        if not ok:
            return {"paid": False, "reason": "tx_not_verified",
                    "verification_reason": reason,
                    "note": "rows stay PENDING_SETTLEMENT (unverified-pending); "
                            "reconcile the signature, never re-send blind."}
        if submitted is not None:
            batch_id = submitted["batch_id"]
            self._conn.execute(
                "UPDATE rewards_ledger SET status = ?, settlement_batch_id = ? "
                "WHERE youtube_channel_id = ? AND status = ?",
                (PAID, batch_id, channel_id, PENDING_SETTLEMENT))
            self._conn.execute(
                "UPDATE settlement_batches SET status = 'CONFIRMED' "
                "WHERE batch_id = ?", (batch_id,))
            self._conn.commit()
            return {"paid": True, "channel_id": channel_id,
                    "tx_signature": tx_signature, "batch_id": batch_id}
        already = self._conn.execute(
            "SELECT batch_id, status FROM settlement_batches "
            "WHERE tx_signature = ?", (tx_signature,)).fetchone()
        if already is not None:
            return {"paid": False, "reason": "tx_signature_already_recorded",
                    "batch_id": already["batch_id"],
                    "status": already["status"]}
        batch_id = str(uuid.uuid4())
        self._conn.execute(
            "UPDATE rewards_ledger SET status = ?, settlement_batch_id = ? "
            "WHERE youtube_channel_id = ? AND status = ?",
            (PAID, batch_id, channel_id, PENDING_SETTLEMENT))
        self._conn.execute(
            """INSERT INTO settlement_batches
               (batch_id, youtube_channel_id, solana_pubkey,
                total_lamports, platform_toll_lamports, tx_signature, status)
               VALUES (?, ?, ?, ?, ?, ?, 'CONFIRMED')""",
            (batch_id, channel_id, binding["solana_pubkey"], amount,
             platform_toll_lamports, tx_signature))
        self._conn.commit()
        return {"paid": True, "channel_id": channel_id,
                "tx_signature": tx_signature, "batch_id": batch_id}

    def attempt_settlement(self, channel_id, pay_enabled=False,
                           platform_toll_lamports=0, tx_signature=None,
                           verifier=None):
        """Settlement attempt path with the pay-guard (Test 1).

        - Pay disabled (PAY_ENABLED=False): the attempt is logged
          to settlement_batches as SIMULATED_BLOCKED with
          tx_signature NULL, and the rewards_ledger rows are left
          untouched. Nothing moves.
        - Pay enabled: only proceeds when the caller supplies the
          on-chain tx_signature (the caller does the transfer, not
          this module). Without one the attempt is refused.
          (M-5): the tx is verified via ``verifier`` before any row
          flips to PAID; without a verifier the rows stay
          PENDING_SETTLEMENT (unverified-pending).
        """
        agg = self._aggregate(channel_id)
        if agg is None or not agg["claimable"]:
            return {"attempted": False, "reason": "not_claimable"}
        if not pay_enabled:
            batch_id = str(uuid.uuid4())
            self._conn.execute(
                """INSERT INTO settlement_batches
                   (batch_id, youtube_channel_id, solana_pubkey,
                    total_lamports, platform_toll_lamports, tx_signature, status)
                   VALUES (?, ?, ?, ?, ?, NULL, 'SIMULATED_BLOCKED')""",
                (batch_id, channel_id, agg["pubkey"],
                 agg["balance_lamports"], platform_toll_lamports))
            self._conn.commit()
            return {"attempted": True, "blocked": True,
                    "status": "SIMULATED_BLOCKED", "batch_id": batch_id}
        if tx_signature is None:
            return {"attempted": False,
                    "reason": "pay_enabled_requires_tx_signature"}
        started = self.begin_settlement(channel_id)
        if not started["started"]:
            return {"attempted": False, "reason": started["reason"]}
        return self.mark_paid(channel_id, tx_signature,
                              platform_toll_lamports, verifier=verifier)

    # -- cap accounting ----------------------------------------------
    def reserved_cap(self, day):
        """Lamports reserved against the daily cap for one date —
        the founder's query verbatim. PAID rows still count toward
        the day they were earned (that day's budget stays consumed);
        EXPIRED rows are excluded automatically."""
        row = self._conn.execute(DAILY_CAP_QUERY, (day,)).fetchone()
        return row[0]

    def total_reserved(self):
        """Live escrow still held (UNCLAIMED + PENDING only).
        Drops to 0 when a channel is paid or expires."""
        row = self._conn.execute(
            "SELECT COALESCE(SUM(amount_lamports), 0) FROM rewards_ledger "
            "WHERE status IN ('UNCLAIMED', 'PENDING_SETTLEMENT')").fetchone()
        return row[0]

    # -- expiry --------------------------------------------------------
    def expire_unclaimed(self, as_of=None):
        """Expire unclaimed balances older than 45 days.

        Expiry clock runs off LAST ACTIVITY (the channel's latest
        accrual), per the earlier founder-recorded decision: a
        channel that keeps earning never expires, only fully idle
        balances do. Expired rows flip to EXPIRED and their
        reserved cap returns to the pool (the founder's cap query
        excludes EXPIRED automatically). Returns the expired
        channel_ids. Run before settlement, never during it.
        """
        as_of = as_of or self._today
        cutoff = (as_of - timedelta(days=CLAIM_EXPIRY_DAYS)).isoformat()
        expired = []
        for (cid,) in self._conn.execute(
                "SELECT DISTINCT youtube_channel_id FROM rewards_ledger "
                "WHERE status = ?", (UNCLAIMED,)).fetchall():
            latest = self._conn.execute(
                "SELECT MAX(created_at) FROM rewards_ledger "
                "WHERE youtube_channel_id = ? AND status = ?",
                (cid, UNCLAIMED)).fetchone()[0]
            if latest is not None and latest < cutoff:
                self._conn.execute(
                    "UPDATE rewards_ledger SET status = ? "
                    "WHERE youtube_channel_id = ? AND status = ?",
                    (EXPIRED, cid, UNCLAIMED))
                expired.append(cid)
        if expired:
            self._conn.commit()
        return expired


def _cli(argv=None):
    """CLI — currently only the M-6 verify command.

    Usage:
        LLAMAXIA_HMAC_KEY='<key>' python3 rewards_ledger.py verify [path/to/rewards.db]
    Exit 0 only when the chain verifies; unsigned rows or a missing
    key exit 1. Read-only: verifies, never writes.
    """
    import json as _json

    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) >= 1 and args[0] == "verify":
        db_path = args[1] if len(args) > 1 else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "rewards.db")
        res = verify_ledger(db_path)
        print(_json.dumps(res, indent=2))
        return 0 if res["ok"] else 1
    print("Usage: LLAMAXIA_HMAC_KEY='<key>' python3 rewards_ledger.py "
          "verify [path/to/rewards.db]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli())
