# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Tests for rewards_ledger.py — SQLite-backed off-chain accrual,
threshold, cap reservation at evaluation, 45-day expiry,
creator-first queue, pay-guard SIMULATED_BLOCKED, and the founder's
schema as amended by the Nov 28 partial-index fix (uniqueness
enforced ONLY by idx_active_idempotency, WHERE status !=
'BLOCKED_GUARD'; no column-level UNIQUE on idempotency_key).

Local only, no network, no wallet, no SOL moved. Run with the
bridge venv: .venv/bin/python test_rewards_ledger.py
(plain system python3 fails on missing smolagents — pre-existing
quirk — this file itself needs no smolagents, but run it in the
venv anyway so every bridge test uses one runner.)
"""

import contextlib
import os
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

import rewards_ledger as _rl_module

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rewards_ledger import (  # noqa: E402
    BLOCKED_GUARD,
    CLAIM_THRESHOLD_LAMPORTS,
    DAILY_CAP_LAMPORTS,
    EXPIRED,
    PAID,
    PENDING_SETTLEMENT,
    REWARD_LAMPORTS,
    UNCLAIMED,
    RewardsLedger,
    _connect,
)

PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))


def new_ledger(today=None):
    tmp = tempfile.mkdtemp()
    return RewardsLedger(os.path.join(tmp, "ledger.db"),
                         today=today or date(2026, 11, 28))


def _fake_verifier_ok(tx_signature, amount_lamports, recipient):
    """Mock RPC verifier (pen-test Dec 9, 2026, M-5): no live network.
    Reports the tx confirmed, no error, amount + recipient matching
    whatever mark_paid() asked about — the settlement-flow tests
    prove the ledger plumbing, not the RPC parse (that is covered
    by the dedicated M-5 tests in test_pen_test_fixes.py)."""
    return {"verified": True, "confirmed": True, "err": None,
            "amount_lamports": amount_lamports, "recipient": recipient}


@contextlib.contextmanager
def _patched_cap(value):
    """Temporarily lower the daily cap (M-8 test support, Dec 9, 2026).

    accrue() now accepts ONLY the locked phase rate (10,000 lamports),
    so a test that used to fill the 1 SOL cap with one bulk accrual
    must instead fill a SMALLER cap with phase-rate accruals. The
    cap behaviour under test is unchanged; only the scale shrinks.
    Restores the real cap afterwards, even on failure.
    """
    old = _rl_module.DAILY_CAP_LAMPORTS
    _rl_module.DAILY_CAP_LAMPORTS = value
    try:
        yield
    finally:
        _rl_module.DAILY_CAP_LAMPORTS = old


def _accrue_n(led, channel_id, n, prefix, **kw):
    """Accrue n phase-rate rewards for one channel (distinct decisions)."""
    results = []
    for i in range(n):
        results.append(led.accrue(channel_id, f"{prefix}-{i}", **kw))
    return results


def test_accrue_one_reward():
    led = new_ledger()
    r = led.accrue("UC-creator-1", "dec-001", is_creator=True)
    check("accrue adds 0.00001 SOL", r["accrued"] and r["balance_lamports"] == REWARD_LAMPORTS,
          str(r))
    look = led.lookup("UC-creator-1")
    check("lookup works with no wallet (unclaimed escrow)",
          look is not None and look["claim_status"] == UNCLAIMED and look["pubkey"] is None,
          str(look))
    check("below threshold, not claimable", look["claimable"] is False)


def test_threshold_needs_500_approves():
    led = new_ledger()
    for i in range(499):
        led.accrue("UC-fan-1", f"dec-{i:03d}")
    look = led.lookup("UC-fan-1")
    check("499 approves = 0.00499 SOL, still below 0.005 threshold",
          look["balance_lamports"] == 499 * REWARD_LAMPORTS and not look["claimable"],
          str(look["balance_lamports"]))
    led.accrue("UC-fan-1", "dec-499")
    look = led.lookup("UC-fan-1")
    check("500 approves = 0.005 SOL, at threshold but no wallet yet",
          look["balance_lamports"] == CLAIM_THRESHOLD_LAMPORTS and not look["claimable"]
          and "UC-fan-1" in led.pending_verification(),
          str(look))
    led.link_wallet("UC-fan-1", "4vJ9JU1bJJE96FWSJKvHsmmFADCg4gpZQff4P3bkLKi", "REPLY_HASH")
    look = led.lookup("UC-fan-1")
    check("threshold + linked wallet = claimable",
          look["claimable"] is True and look["verification_method"] == "REPLY_HASH")


def test_cap_reserved_at_evaluation_creator_0_8_sol():
    # Pressure-test scenario: a creator earns most of the day's cap
    # from viral engagement and has NOT linked a wallet yet.
    # M-8 rewrite (Dec 9, 2026): accrue() now accepts ONLY the locked
    # phase rate (10,000 lamports), so the old single 800,000,000-
    # lamport accrual is refused as invalid_amount. Intent preserved
    # at phase rate against a temporarily lowered cap (10 rewards =
    # the whole day): 8 rewards = 80% of the day, 2 more fill it, a
    # further reward the same day is CAP-BLOCKED.
    led = new_ledger()
    with _patched_cap(100_000):
        results = _accrue_n(led, "UC-big-creator", 8, "dec-viral-1",
                            is_creator=True)
        check("8 phase-rate creator accruals land (80% of the test cap)",
              all(r["accrued"] for r in results)
              and led.lookup("UC-big-creator")["balance_lamports"] == 80_000,
              str(results[-1]))
        check("80,000 lamports reserved against the cap at evaluation",
              led.reserved_cap("2026-11-28") == 80_000,
              str(led.reserved_cap("2026-11-28")))
        check("cap left that day is 20,000 lamports",
              _rl_module.DAILY_CAP_LAMPORTS - led.reserved_cap("2026-11-28") == 20_000)
        _accrue_n(led, "UC-other", 2, "dec-viral-2")
        r2 = led.accrue("UC-other", "dec-viral-2-extra")
        check("a further reward the same day is CAP-BLOCKED (cap full)",
              r2["accrued"] is False and r2["reason"] == "daily_cap_exceeded", str(r2))
        check("blocked accrual adds no balance (stays 20,000 lamports)",
              led.lookup("UC-other")["balance_lamports"] == 20_000)


def test_duplicate_decision_idempotent():
    # Test 2 dedup aligns with this schema: one decision id pays once.
    led = new_ledger()
    led.accrue("UC-fan-2", "dec-dup-1")
    r = led.accrue("UC-fan-2", "dec-dup-1")
    check("same decision id twice accrues once",
          r["accrued"] is False and r["reason"] == "duplicate_decision", str(r))
    check("balance is one reward only",
          led.lookup("UC-fan-2")["balance_lamports"] == REWARD_LAMPORTS)


def test_expiry_45_days_releases_cap():
    start = date(2026, 11, 28)
    led = new_ledger(today=start)
    # M-8 (Dec 9, 2026): phase-rate accrual only (was 500,000,000 in
    # one call); intent unchanged — one reward reserved, then expiry.
    led.accrue("UC-gone-1", "dec-old-1")
    check("one reward reserved before expiry",
          led.total_reserved() == REWARD_LAMPORTS)
    # 44 days later: still alive.
    expired = led.expire_unclaimed(as_of=start + timedelta(days=44))
    check("44 days old: NOT expired", expired == [], str(expired))
    # 46 days later: expired, cap released.
    expired = led.expire_unclaimed(as_of=start + timedelta(days=46))
    check("46 days old: expired", expired == ["UC-gone-1"], str(expired))
    look = led.lookup("UC-gone-1")
    check("expired balance is zero, status EXPIRED",
          look["balance_lamports"] == 0 and look["claim_status"] == EXPIRED, str(look))
    check("expired reserve returns to the pool (total reserved 0)",
          led.total_reserved() == 0, str(led.total_reserved()))
    # A fresh accrual after expiry starts a clean cycle.
    r = led.accrue("UC-gone-1", "dec-new-1", on_date=start + timedelta(days=46))
    check("channel can earn again after expiry",
          r["accrued"] is True and r["balance_lamports"] == REWARD_LAMPORTS
          and led.lookup("UC-gone-1")["claim_status"] == UNCLAIMED, str(r))


def test_creators_first_settlement_queue():
    led = new_ledger()
    for i in range(500):
        led.accrue("UC-fan-3", f"fan-{i}")
        led.accrue("UC-creator-2", f"cre-{i}", is_creator=True)
    led.link_wallet("UC-fan-3", "CktRuQ2mttgRGkXJtyksdKHjUdc2C4TgDzyB98oEzy8", "REPLY_HASH")
    led.link_wallet("UC-creator-2", "8qbHbw2BbbTHBW1sbeqakYXVKRQM8Ne7pLK7m6CVfeR", "BIO_CODE")
    q = led.settlement_queue()
    check("queue has both claimable channels", len(q) == 2, str(q))
    check("creator settles first (Creator Pay rule)",
          q[0]["channel_id"] == "UC-creator-2" and q[1]["channel_id"] == "UC-fan-3",
          str([x["channel_id"] for x in q]))


def test_settlement_flow_marks_paid_only_from_pending():
    led = new_ledger()
    for i in range(500):
        led.accrue("UC-fan-4", f"set-{i}")
    led.link_wallet("UC-fan-4", "GgBaCs3NCBuZN12kCJgAW63ydqohFkHEdfdEXBPzLHq", "REPLY_HASH")
    r = led.mark_paid("UC-fan-4", "tx-sig-1", verifier=_fake_verifier_ok)
    check("mark_paid before begin_settlement is refused",
          r["paid"] is False and r["reason"] == "not_pending_settlement", str(r))
    r = led.begin_settlement("UC-fan-4")
    check("begin_settlement starts", r["started"] is True, str(r))
    check("status is PENDING_SETTLEMENT",
          led.lookup("UC-fan-4")["claim_status"] == PENDING_SETTLEMENT)
    r = led.mark_paid("UC-fan-4", "tx-sig-1", verifier=_fake_verifier_ok)
    check("mark_paid records the signature and zeroes the balance",
          r["paid"] is True and led.lookup("UC-fan-4")["claim_status"] == PAID
          and led.lookup("UC-fan-4")["balance_lamports"] == 0, str(r))
    check("paid channel's reserved cap is released",
          led.total_reserved() == 0)


def test_two_phase_settlement_records_signature_before_confirmation():
    # Two-phase settlement (Nov 28 2026 hardening): begin_settlement
    # with a tx signature records the in-flight SUBMITTED batch
    # BEFORE confirmation; mark_paid flips that same batch to
    # CONFIRMED instead of inserting a second row (tx_signature is
    # UNIQUE). A crash between send and confirmation leaves PENDING
    # rows + a SUBMITTED signature — never UNCLAIMED ambiguity.
    led = new_ledger()
    for i in range(500):
        led.accrue("UC-fan-7", f"2ph-{i}")
    led.link_wallet("UC-fan-7", "LbUiWL3xVV8hTFYBVdbTNrpDo41NKS6o3LHHuDzjfcY", "REPLY_HASH")
    r = led.begin_settlement("UC-fan-7", tx_signature="tx-sig-2ph")
    check("begin_settlement with signature starts and returns batch_id",
          r["started"] is True and r.get("batch_id") is not None
          and r.get("status") == "SUBMITTED", str(r))
    batch_id = r["batch_id"]
    check("rows are PENDING_SETTLEMENT after phase one",
          led.lookup("UC-fan-7")["claim_status"] == PENDING_SETTLEMENT)
    row = led._conn.execute(
        "SELECT status, tx_signature, total_lamports FROM settlement_batches "
        "WHERE batch_id = ?", (batch_id,)).fetchone()
    check("in-flight SUBMITTED batch row holds the signature",
          row is not None and row["status"] == "SUBMITTED"
          and row["tx_signature"] == "tx-sig-2ph"
          and row["total_lamports"] == 5_000_000, str(dict(row) if row else None))
    check("live escrow still counts PENDING rows before confirmation",
          led.total_reserved() == 5_000_000)
    r2 = led.mark_paid("UC-fan-7", "tx-sig-2ph", verifier=_fake_verifier_ok)
    check("mark_paid flips the SAME batch to CONFIRMED (no second row)",
          r2["paid"] is True and r2["batch_id"] == batch_id, str(r2))
    count = led._conn.execute(
        "SELECT COUNT(*) FROM settlement_batches "
        "WHERE tx_signature = 'tx-sig-2ph'").fetchone()[0]
    check("exactly one batch row for the signature", count == 1, str(count))
    check("rows PAID and escrow zero after confirmation",
          led.lookup("UC-fan-7")["claim_status"] == PAID
          and led.total_reserved() == 0)
    # Double-record guards: same signature twice, and a mismatched
    # signature against an in-flight SUBMITTED batch, both refuse
    # loudly instead of raising IntegrityError.
    led2 = new_ledger()
    for i in range(500):
        led2.accrue("UC-fan-8", f"2phb-{i}")
    led2.link_wallet("UC-fan-8", "QWmroo4YnnMqYW3cnxWkFdaTxGD3P7vMSzwMHGbUzwF", "REPLY_HASH")
    led2.begin_settlement("UC-fan-8", tx_signature="tx-sig-2ph-b")
    r3 = led2.mark_paid("UC-fan-8", "tx-sig-OTHER")
    check("mark_paid with a mismatched signature is refused",
          r3["paid"] is False
          and r3["reason"] == "submitted_signature_mismatch", str(r3))
    led3 = new_ledger()
    for i in range(500):
        led3.accrue("UC-fan-9", f"2phc-{i}")
    led3.link_wallet("UC-fan-9", "US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx", "REPLY_HASH")
    led3.begin_settlement("UC-fan-9", tx_signature="tx-sig-2ph-c")
    led3.mark_paid("UC-fan-9", "tx-sig-2ph-c", verifier=_fake_verifier_ok)
    r4 = led3.mark_paid("UC-fan-9", "tx-sig-2ph-c", verifier=_fake_verifier_ok)
    check("mark_paid twice on the same signature is refused",
          r4["paid"] is False, str(r4))


def test_rent_math_threshold_covers_rent():
    # 0.005 SOL threshold vs ~0.00089 SOL rent-exempt minimum.
    check("threshold is ~5.6x the rent-exempt minimum",
          abs(CLAIM_THRESHOLD_LAMPORTS / 890_880 - 5.6) < 0.05,
          str(CLAIM_THRESHOLD_LAMPORTS / 890_880))
    check("one 0.00001 SOL reward alone is far below rent",
          REWARD_LAMPORTS < 890_880)


# --- New SQLite-schema tests (founder's exact schema) ----------------

def test_unique_idempotency_key_rejects_replay():
    # Same video + comment + role twice: second is a replay, rejected.
    led = new_ledger()
    r1 = led.accrue("UC-fan-5", "dec-replay-1", video_id="vid-1", comment_id="cmt-1")
    r2 = led.accrue("UC-fan-5", "dec-replay-1", video_id="vid-1", comment_id="cmt-1")
    check("same idempotency_key twice accrues once",
          r1["accrued"] is True and r2["accrued"] is False
          and r2["reason"] == "duplicate_decision", str(r2))
    check("UNIQUE constraint holds one row for that key",
          led._conn.execute(
              "SELECT COUNT(*) FROM rewards_ledger "
              "WHERE idempotency_key = 'vid-1:cmt-1:COMMENTER'").fetchone()[0] == 1)


def test_same_comment_two_roles_both_valid():
    # One comment event: CREATOR row + COMMENTER row both valid
    # (Creator Pay rule); different keys, no clash.
    led = new_ledger()
    r1 = led.accrue("UC-creator-3", "dec-dual-1", is_creator=True,
                    video_id="vid-2", comment_id="cmt-2")
    r2 = led.accrue("UC-fan-6", "dec-dual-1", is_creator=False,
                    video_id="vid-2", comment_id="cmt-2")
    check("same comment, CREATOR row accrues", r1["accrued"] is True, str(r1))
    check("same comment, COMMENTER row accrues", r2["accrued"] is True, str(r2))
    check("two rows, one per role",
          led._conn.execute(
              "SELECT COUNT(*) FROM rewards_ledger "
              "WHERE idempotency_key IN ('vid-2:cmt-2:CREATOR',"
              " 'vid-2:cmt-2:COMMENTER')").fetchone()[0] == 2)


def test_pay_guard_simulated_blocked():
    # Test 1: payout attempt while PAY_ENABLED=False logs
    # SIMULATED_BLOCKED with tx_signature NULL; ledger untouched.
    led = new_ledger()
    for i in range(500):
        led.accrue("UC-fan-7", f"guard-{i}")
    led.link_wallet("UC-fan-7", "LbUiWL3xVV8hTFYBVdbTNrpDo41NKS6o3LHHuDzjfcY", "REPLY_HASH")
    before = led.lookup("UC-fan-7")
    r = led.attempt_settlement("UC-fan-7", pay_enabled=False)
    check("pay-guard blocks the attempt",
          r["attempted"] is True and r["blocked"] is True
          and r["status"] == "SIMULATED_BLOCKED", str(r))
    row = led._conn.execute(
        "SELECT * FROM settlement_batches WHERE batch_id = ?",
        (r["batch_id"],)).fetchone()
    check("batch logged SIMULATED_BLOCKED with tx_signature NULL",
          row["status"] == "SIMULATED_BLOCKED" and row["tx_signature"] is None
          and row["total_lamports"] == CLAIM_THRESHOLD_LAMPORTS, dict(row))
    after = led.lookup("UC-fan-7")
    check("ledger rows untouched by the blocked attempt",
          after["claim_status"] == UNCLAIMED
          and after["balance_lamports"] == before["balance_lamports"],
          str(after))
    r2 = led.attempt_settlement("UC-fan-7", pay_enabled=True)
    check("pay enabled without a tx signature is refused",
          r2["attempted"] is False
          and r2["reason"] == "pay_enabled_requires_tx_signature", str(r2))


def test_daily_cap_query_excludes_expired():
    # Founder's cap query: EXPIRED rows excluded automatically.
    start = date(2026, 11, 28)
    led = new_ledger(today=start)
    # M-8 (Dec 9, 2026): phase-rate accrual only (was 500,000,000 in
    # one call); intent unchanged — cap reserved, then released.
    led.accrue("UC-gone-2", "dec-cap-1")
    check("cap reserved before expiry",
          led.reserved_cap("2026-11-28") == REWARD_LAMPORTS)
    led.expire_unclaimed(as_of=start + timedelta(days=46))
    check("cap query returns 0 after expiry (EXPIRED excluded)",
          led.reserved_cap("2026-11-28") == 0,
          str(led.reserved_cap("2026-11-28")))


def test_threshold_check_rejects_small_batch():
    # settlement_batches CHECK: total_lamports >= 5,000,000.
    led = new_ledger()
    try:
        led._conn.execute(
            """INSERT INTO settlement_batches
               (batch_id, youtube_channel_id, solana_pubkey,
                total_lamports, status)
               VALUES ('batch-small', 'UC-x', 'So1anaX', 4999999, 'SUBMITTED')""")
        led._conn.commit()
        check("batch under 0.005 SOL is rejected by the CHECK", False,
              "insert unexpectedly succeeded")
    except sqlite3.IntegrityError:
        check("batch under 0.005 SOL is rejected by the CHECK", True)
    led._conn.execute(
        """INSERT INTO settlement_batches
           (batch_id, youtube_channel_id, solana_pubkey,
            total_lamports, status)
           VALUES ('batch-ok', 'UC-x', 'So1anaX', 5000000, 'SUBMITTED')""")
    led._conn.commit()
    check("batch at exactly 0.005 SOL is accepted",
          led._conn.execute(
              "SELECT COUNT(*) FROM settlement_batches "
              "WHERE batch_id = 'batch-ok'").fetchone()[0] == 1)


def test_cap_blocked_guard_row_retryable():
    # Cap-blocked accruals are written as BLOCKED_GUARD rows (audit)
    # carrying the ORIGINAL idempotency key — the partial unique
    # index excludes BLOCKED_GUARD rows, so they do NOT block a
    # later retry of the same decision.
    led = new_ledger()
    # M-8 (Dec 9, 2026): the cap is filled with phase-rate accruals
    # against a temporarily lowered cap (2 rewards = the whole day),
    # not one 1,000,000,000-lamport accrual. Intent unchanged: a full
    # cap blocks, the block is recorded as a guard row, and the same
    # decision retries fine the next day.
    with _patched_cap(20_000):
        _accrue_n(led, "UC-big-2", 2, "dec-fill-1", is_creator=True)
        r = led.accrue("UC-retry-1", "dec-retry-1")
        check("accrual over a full cap is blocked",
              r["accrued"] is False and r["reason"] == "daily_cap_exceeded", str(r))
    rows = led._conn.execute(
        "SELECT idempotency_key, status FROM rewards_ledger "
        "WHERE status = ?", (BLOCKED_GUARD,)).fetchall()
    check("blocked attempt is recorded as a BLOCKED_GUARD row", len(rows) == 1,
          str([dict(x) for x in rows]))
    check("guard row carries the ORIGINAL key (no :BLOCKED: suffix)",
          rows[0]["idempotency_key"] == "UNKNOWN:dec-retry-1:COMMENTER",
          str(rows[0]["idempotency_key"]))
    r2 = led.accrue("UC-retry-1", "dec-retry-1",
                    on_date=date(2026, 11, 29))
    check("same decision retries fine the next day",
          r2["accrued"] is True, str(r2))
    check("retry wrote a normal UNCLAIMED row with the same key",
          led._conn.execute(
              "SELECT COUNT(*) FROM rewards_ledger "
              "WHERE idempotency_key = 'UNKNOWN:dec-retry-1:COMMENTER' "
              "AND status = ?", (UNCLAIMED,)).fetchone()[0] == 1)


def test_guard_rows_same_key_multiple_days():
    # Two BLOCKED_GUARD rows with the same key on different days
    # are both allowed — the partial index excludes them. The
    # decision never accrues in between, so each attempt is a
    # fresh block, not a duplicate.
    led = new_ledger()
    # M-8 (Dec 9, 2026): caps filled with phase-rate accruals
    # against a temporarily lowered cap (2 rewards = a whole day),
    # not 1,000,000,000-lamport bulk accruals. Intent unchanged.
    with _patched_cap(20_000):
        _accrue_n(led, "UC-big-3", 2, "dec-fill-2", is_creator=True)
        r1 = led.accrue("UC-retry-2", "dec-retry-2")
        check("day 1: cap-blocked", r1["accrued"] is False
              and r1["reason"] == "daily_cap_exceeded", str(r1))
        _accrue_n(led, "UC-big-4", 2, "dec-fill-3", is_creator=True,
                  on_date=date(2026, 11, 29))
        r2 = led.accrue("UC-retry-2", "dec-retry-2",
                        on_date=date(2026, 11, 29))
        check("day 2: cap-blocked again, second guard row allowed",
              r2["accrued"] is False and r2["reason"] == "daily_cap_exceeded",
              str(r2))
    guards = led._conn.execute(
        "SELECT COUNT(*) FROM rewards_ledger WHERE status = ? "
        "AND idempotency_key = 'UNKNOWN:dec-retry-2:COMMENTER'",
        (BLOCKED_GUARD,)).fetchone()[0]
    check("two BLOCKED_GUARD rows share the same original key",
          guards == 2, str(guards))
    r3 = led.accrue("UC-retry-2", "dec-retry-2",
                    on_date=date(2026, 11, 30))
    check("day 3: cap free, same decision accrues past both guard rows",
          r3["accrued"] is True, str(r3))


def test_partial_unique_index_shape():
    # The fix itself: uniqueness lives ONLY in the partial index,
    # not in a column-level UNIQUE (which would create an autoindex).
    led = new_ledger()
    sql = led._conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' "
        "AND name = 'idx_active_idempotency'").fetchone()[0]
    check("partial unique index exists on idempotency_key",
          "CREATE UNIQUE INDEX" in sql and "WHERE status != 'BLOCKED_GUARD'" in sql,
          str(sql))
    # PRAGMA index_list reports each index's origin: 'pk' (the TEXT
    # PRIMARY KEY on entry_id), 'c' (created indexes), 'u' (a
    # column-level UNIQUE constraint). The fix must leave no 'u'.
    origins = [dict(r)["origin"] for r in led._conn.execute(
        "PRAGMA index_list('rewards_ledger')").fetchall()]
    check("no column-level UNIQUE remains (no origin 'u' index)",
          "u" not in origins, str(origins))


def test_reserved_cap_date_never_recomputed_from_expiry():
    # Flag 5: reserved_cap_date is set once at accrual from the
    # accrual date. Rolling expires_at forward must never shift
    # which day's cap a past reward belongs to.
    led = new_ledger()
    # M-8 (Dec 9, 2026): phase-rate accrual only (was 500,000,000 in
    # one call); intent unchanged — reserved_cap_date is set once.
    led.accrue("UC-flag5", "dec-flag5-1")
    check("cap reserved on the accrual day",
          led.reserved_cap("2026-11-28") == REWARD_LAMPORTS)
    led._conn.execute(
        "UPDATE rewards_ledger SET expires_at = '2027-01-15' "
        "WHERE youtube_channel_id = 'UC-flag5'")
    led._conn.commit()
    row = led._conn.execute(
        "SELECT reserved_cap_date, expires_at FROM rewards_ledger "
        "WHERE youtube_channel_id = 'UC-flag5'").fetchone()
    check("expires_at rolled forward, reserved_cap_date untouched",
          row["reserved_cap_date"] == "2026-11-28"
          and row["expires_at"] == "2027-01-15", str(dict(row)))
    check("cap query for the original day is unchanged after the roll",
          led.reserved_cap("2026-11-28") == REWARD_LAMPORTS
          and led.reserved_cap("2027-01-15") == 0,
          str(led.reserved_cap("2026-11-28")))


def test_connection_pragmas():
    # Founder note: every connection opens with foreign_keys ON,
    # journal_mode WAL, and busy_timeout 5000.
    tmp = tempfile.mkdtemp()
    conn = _connect(os.path.join(tmp, "pragma.db"))
    fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
    timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    check("PRAGMA foreign_keys is ON for a fresh connection", fk == 1, str(fk))
    check("PRAGMA journal_mode is WAL for a fresh connection",
          journal == "wal", str(journal))
    check("PRAGMA busy_timeout is 5000 for a fresh connection",
          timeout == 5000, str(timeout))
    conn.close()


if __name__ == "__main__":
    test_accrue_one_reward()
    test_threshold_needs_500_approves()
    test_cap_reserved_at_evaluation_creator_0_8_sol()
    test_duplicate_decision_idempotent()
    test_expiry_45_days_releases_cap()
    test_creators_first_settlement_queue()
    test_settlement_flow_marks_paid_only_from_pending()
    test_two_phase_settlement_records_signature_before_confirmation()
    test_rent_math_threshold_covers_rent()
    test_unique_idempotency_key_rejects_replay()
    test_same_comment_two_roles_both_valid()
    test_pay_guard_simulated_blocked()
    test_daily_cap_query_excludes_expired()
    test_threshold_check_rejects_small_batch()
    test_cap_blocked_guard_row_retryable()
    test_guard_rows_same_key_multiple_days()
    test_partial_unique_index_shape()
    test_reserved_cap_date_never_recomputed_from_expiry()
    test_connection_pragmas()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("PASS — SQLite rewards ledger green, $0 moved, no network, no wallet")
