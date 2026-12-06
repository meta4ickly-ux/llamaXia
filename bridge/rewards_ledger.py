"""llamaXia Rewards Ledger — off-chain accrual for Judge APPROVE rewards.

SQLite-backed, Nov 28, 2026. Replaces the earlier JSON store; the
founder's SQL schema is implemented in SCHEMA_SQL below, with ONE
founder-directed deviation: the column-level UNIQUE on
idempotency_key was dropped in favour of the partial unique index
idx_active_idempotency (see the SCHEMA_SQL comment for why).
Local only. Pay disabled, mainnet off, $0 moved.
No network calls, no on-chain sends — this module only tracks who
earned what off-chain.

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

import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone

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
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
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
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def create_tables(conn):
    """Create the founder's schema (idempotent)."""
    conn.executescript(SCHEMA_SQL)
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
        """
        role = "CREATOR" if is_creator else "COMMENTER"
        vid = video_id or "UNKNOWN"
        cid = comment_id or decision_id
        key = f"{vid}:{cid}:{role}"
        day = (on_date or self._today).isoformat()
        expires = (datetime.fromisoformat(day).date()
                   + timedelta(days=CLAIM_EXPIRY_DAYS)).isoformat()
        if self.reserved_cap(day) + amount_lamports > DAILY_CAP_LAMPORTS:
            self._conn.execute(
                """INSERT OR IGNORE INTO rewards_ledger
                   (entry_id, idempotency_key, judge_record_id,
                    youtube_channel_id, role, amount_lamports,
                    reserved_cap_date, expires_at, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), key, decision_id, channel_id,
                 role, amount_lamports, day, expires, BLOCKED_GUARD, day))
            self._conn.commit()
            return {"accrued": False, "reason": "daily_cap_exceeded"}
        try:
            self._conn.execute(
                """INSERT INTO rewards_ledger
                   (entry_id, idempotency_key, judge_record_id,
                    youtube_channel_id, role, amount_lamports,
                    reserved_cap_date, expires_at, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), key, decision_id, channel_id,
                 role, amount_lamports, day, expires, UNCLAIMED, day))
            self._conn.commit()
        except sqlite3.IntegrityError:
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

    def mark_paid(self, channel_id, tx_signature, platform_toll_lamports=0):
        """Record an on-chain settlement. Does NOT send anything —
        the caller (devnet/mainnet step, founder go required) does
        the transfer; this only records its signature and writes
        the CONFIRMED settlement_batches row.

        Two-phase aware: if begin_settlement already recorded this
        signature as a 'SUBMITTED' batch, that batch is flipped to
        CONFIRMED (same batch_id) instead of inserting a second row
        — tx_signature is UNIQUE, so a second insert would fail.
        A 'SUBMITTED' batch holding a DIFFERENT signature, or an
        already-CONFIRMED batch with this signature, refuses loudly
        instead of silently double-recording."""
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
                           platform_toll_lamports=0, tx_signature=None):
        """Settlement attempt path with the pay-guard (Test 1).

        - Pay disabled (PAY_ENABLED=False): the attempt is logged
          to settlement_batches as SIMULATED_BLOCKED with
          tx_signature NULL, and the rewards_ledger rows are left
          untouched. Nothing moves.
        - Pay enabled: only proceeds when the caller supplies the
          on-chain tx_signature (the caller does the transfer, not
          this module). Without one the attempt is refused.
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
                              platform_toll_lamports)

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
