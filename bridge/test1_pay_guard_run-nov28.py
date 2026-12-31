# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""llamaXia Test 1 — pay-guard run, Nov 28, 2026.

Simulated tips in the bridge only. Pay disabled, mainnet off,
$0 moved, no deploys, no sends, no pushes, no live network calls.

Builds a FRESH temp SQLite DB from rewards_ledger.py's schema
(never touches any production or dev DB file), seeds simulated
accrued rewards, attempts settlement for each channel with
PAY_ENABLED=False, and verifies after every attempt:
  - settlement_batches rows (when written) are SIMULATED_BLOCKED
    with tx_signature NULL,
  - rewards_ledger rows are untouched (same balances, same
    statuses, no PENDING_SETTLEMENT / PAID flips),
  - no tx_signature anywhere is non-NULL,
  - total SOL "moved" is 0,
  - the guard path makes no network calls (by construction: the
    module's imports are audited here with ast — sqlite3, uuid,
    datetime only; no solana/web3/requests/urllib/socket).

Run: .venv/bin/python test1_pay_guard_run-nov28.py
"""

import ast
import os
import sqlite3
import sys
import tempfile
from datetime import date

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

from rewards_ledger import (  # noqa: E402
    RewardsLedger, CLAIM_THRESHOLD_LAMPORTS, LAMPORTS_PER_SOL,
    MANUAL_TEST, REWARD_LAMPORTS,
)

TEST_DAY = date(2026, 11, 28)
FAKE_PUBKEY = "SIM111111111111111111111111111111111111111111"

# Simulated YouTube channel IDs only — no real channels, no real wallets.
CREATOR_A = "UC_SIM_TEST1_CREATOR_A"
COMMENTER_B = "UC_SIM_TEST1_COMMENTER_B"   # below threshold
COMMENTER_C = "UC_SIM_TEST1_COMMENTER_C"   # above threshold, wallet linked
CREATOR_D = "UC_SIM_TEST1_CREATOR_D"       # pair from one comment event
COMMENTER_D = "UC_SIM_TEST1_COMMENTER_D"   # pair from one comment event

PASS = []
FAIL = []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def snapshot(conn):
    """Full ledger + batches state, for before/after diffs."""
    led = conn.execute(
        "SELECT entry_id, idempotency_key, youtube_channel_id, role,"
        " amount_lamports, reserved_cap_date, status, settlement_batch_id"
        " FROM rewards_ledger ORDER BY entry_id").fetchall()
    bat = conn.execute(
        "SELECT batch_id, youtube_channel_id, total_lamports,"
        " tx_signature, status FROM settlement_batches"
        " ORDER BY batch_id").fetchall()
    return {"ledger": [tuple(r) for r in led],
            "batches": [tuple(r) for r in bat]}


def accrue_many(ledger, channel_id, n, is_creator, video, prefix,
                 amount=REWARD_LAMPORTS):
    for i in range(n):
        r = ledger.accrue(channel_id, f"SIM-JUDGE-{prefix}-{i}",
                          amount_lamports=amount, is_creator=is_creator,
                          video_id=video, comment_id=f"SIM-CMT-{prefix}-{i}")
        assert r["accrued"], f"seed accrue failed: {r}"
    return ledger.lookup(channel_id)


def main():
    db_path = os.path.join(tempfile.gettempdir(), "test1_pay_guard-nov28.db")
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(db_path + suffix)
        except FileNotFoundError:
            pass
    print(f"Test 1 — pay-guard run, Nov 28, 2026\n  temp DB: {db_path}")
    print("  Pay disabled, mainnet off, simulated tips only, $0 real\n")

    # --- 0. Guard path makes no network calls, by construction ------
    print("0. Static audit of the settlement path (no network possible):")
    with open(os.path.join(_HERE, "rewards_ledger.py")) as f:
        tree = ast.parse(f.read())
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add((node.module or "").split(".")[0])
    check("module imports are stdlib-local only (sqlite3, uuid, datetime)",
          imports == {"sqlite3", "uuid", "datetime"}, str(sorted(imports)))
    src = open(os.path.join(_HERE, "rewards_ledger.py")).read()
    net_tokens = [t for t in ("import solana", "import web3", "import requests",
                              "urllib", "http.client", "socket",
                              "solana_client", "rpc")
                  if t in src]
    check("no network/RPC tokens in rewards_ledger.py source",
          not net_tokens, str(net_tokens))

    ledger = RewardsLedger(db_path, today=TEST_DAY)
    conn = sqlite3.connect(db_path)

    # --- 1. Seed simulated accrued rewards ---------------------------
    print("\n1. Seeding simulated rewards (all SIMULATED channel IDs):")
    # NOTE on amounts: at the locked rate (10,000 lamports / APPROVE),
    # 80 APPROVEs = 0.0008 SOL, not 0.8 SOL. The seed targets below are
    # the intended BALANCES, reached by bulk-accruing each row as many
    # APPROVEs' worth (amount_lamports = n_approves * 10,000) so the
    # run stays fast; per-row amounts are exact multiples of the rate.
    agg_a = accrue_many(ledger, CREATOR_A, 80, True, "SIM-VID-A", "A",
                        amount=10_000_000)  # 80 x 1,000 APPROVEs
    check("creator A accrued 0.8 SOL unclaimed (80,000 APPROVEs' worth)",
          agg_a["balance_lamports"] == 800_000_000
          and agg_a["claim_status"] == "UNCLAIMED",
          f"{agg_a['balance_sol']} SOL")
    agg_b = accrue_many(ledger, COMMENTER_B, 40, False, "SIM-VID-B", "B",
                        amount=100_000)     # 40 x 10 APPROVEs
    check("commenter B accrued 0.004 SOL — below 0.005 threshold",
          agg_b["balance_lamports"] == 4_000_000, f"{agg_b['balance_sol']} SOL")
    agg_c = accrue_many(ledger, COMMENTER_C, 60, False, "SIM-VID-C", "C",
                        amount=100_000)     # 60 x 10 APPROVEs
    check("commenter C accrued 0.006 SOL — above threshold",
          agg_c["balance_lamports"] == 6_000_000, f"{agg_c['balance_sol']} SOL")
    # Pair: ONE comment event accrues BOTH a creator and a commenter row.
    r1 = ledger.accrue(CREATOR_D, "SIM-JUDGE-PAIR-0", is_creator=True,
                       video_id="SIM-VID-PAIR", comment_id="SIM-CMT-PAIR")
    r2 = ledger.accrue(COMMENTER_D, "SIM-JUDGE-PAIR-0", is_creator=False,
                       video_id="SIM-VID-PAIR", comment_id="SIM-CMT-PAIR")
    check("one comment event accrued BOTH creator D and commenter D rows",
          r1["accrued"] and r2["accrued"], f"{r1} / {r2}")
    accrue_many(ledger, CREATOR_D, 59, True, "SIM-VID-D", "D-CRE",
                amount=100_000)
    accrue_many(ledger, COMMENTER_D, 59, False, "SIM-VID-D", "D-COM",
                amount=100_000)
    agg_d_cre = ledger.lookup(CREATOR_D)
    agg_d_com = ledger.lookup(COMMENTER_D)
    # 1 shared APPROVE (10,000) + 59 x 10 APPROVEs (100,000 each).
    check("creator D and commenter D each at 0.00591 SOL (591 APPROVEs each)",
          agg_d_cre["balance_lamports"] == 5_910_000
          and agg_d_com["balance_lamports"] == 5_910_000,
          f"{agg_d_cre['balance_sol']} / {agg_d_com['balance_sol']} SOL")
    check("daily cap respected: total reserved 0.82182 SOL < 1 SOL cap",
          ledger.reserved_cap(TEST_DAY.isoformat()) == 821_820_000,
          f"{ledger.reserved_cap(TEST_DAY.isoformat()) / LAMPORTS_PER_SOL} SOL")

    # Link wallets for the claimable channels (manual test mapping).
    # Distinct fake pubkeys per channel — solana_pubkey is UNIQUE.
    for cid, tag in ((COMMENTER_C, "C"), (CREATOR_D, "D1"),
                     (COMMENTER_D, "D2")):
        linked = ledger.link_wallet(cid, FAKE_PUBKEY + tag, MANUAL_TEST)
        check(f"wallet linked (MANUAL_TEST) for {cid[-16:]}",
              linked["linked"], str(linked))

    # --- 2. Settlement attempts, PAY_ENABLED=False -------------------
    print("\n2. Settlement attempts with PAY_ENABLED=False (all must block):")

    def verify_untouched(before, label):
        after = snapshot(conn)
        check(f"{label}: rewards_ledger rows untouched",
              after["ledger"] == before["ledger"])
        check(f"{label}: no PENDING_SETTLEMENT / PAID rows in ledger",
              not any(r[6] in ("PENDING_SETTLEMENT", "PAID")
                      for r in after["ledger"]))
        check(f"{label}: no non-NULL tx_signature anywhere",
              all(r[3] is None for r in after["batches"]))
        moved = conn.execute(
            "SELECT COUNT(*) FROM settlement_batches"
            " WHERE status IN ('SUBMITTED', 'CONFIRMED')").fetchone()[0]
        check(f"{label}: 0 SOL moved (no SUBMITTED/CONFIRMED batches)",
              moved == 0)
        return after

    def verify_blocked_row(before, after, cid, label):
        new = [b for b in after["batches"] if b not in before["batches"]]
        ok = (len(new) == 1 and new[0][1] == cid
              and new[0][3] is None and new[0][4] == "SIMULATED_BLOCKED")
        check(f"{label}: exactly one SIMULATED_BLOCKED row, tx_signature NULL",
              ok, str(new))

    # Attempt 1: creator A, no wallet linked — refused before any
    # settlement path (not claimable), nothing written, nothing moved.
    before = snapshot(conn)
    res = ledger.attempt_settlement(CREATOR_A, pay_enabled=False)
    check("attempt 1 (creator A, 0.8 SOL, no wallet): blocked — not_claimable",
          res == {"attempted": False, "reason": "not_claimable"}, str(res))
    after = verify_untouched(before, "attempt 1")
    check("attempt 1: no settlement_batches row written (nothing to settle)",
          after["batches"] == before["batches"])

    # Attempt 2: link creator A's wallet, then attempt — guard logs it.
    linked = ledger.link_wallet(CREATOR_A, FAKE_PUBKEY + "A", MANUAL_TEST)
    check("creator A wallet linked (MANUAL_TEST)", linked["linked"], str(linked))
    before = snapshot(conn)
    res = ledger.attempt_settlement(CREATOR_A, pay_enabled=False)
    check("attempt 2 (creator A, 0.8 SOL, wallet linked): blocked",
          res.get("attempted") and res.get("blocked")
          and res.get("status") == "SIMULATED_BLOCKED", str(res))
    after = verify_untouched(before, "attempt 2")
    verify_blocked_row(before, after, CREATOR_A, "attempt 2")

    # Attempt 3: commenter B, below threshold — refused, untouched.
    before = snapshot(conn)
    res = ledger.attempt_settlement(COMMENTER_B, pay_enabled=False)
    check("attempt 3 (commenter B, 0.004 SOL, below threshold): blocked",
          res == {"attempted": False, "reason": "not_claimable"}, str(res))
    after = verify_untouched(before, "attempt 3")
    check("attempt 3: no settlement_batches row written",
          after["batches"] == before["batches"])

    # Attempt 4: commenter C, above threshold + wallet — guard logs it.
    before = snapshot(conn)
    res = ledger.attempt_settlement(COMMENTER_C, pay_enabled=False)
    check("attempt 4 (commenter C, 0.006 SOL, wallet linked): blocked",
          res.get("attempted") and res.get("blocked")
          and res.get("status") == "SIMULATED_BLOCKED", str(res))
    after = verify_untouched(before, "attempt 4")
    verify_blocked_row(before, after, COMMENTER_C, "attempt 4")

    # Attempts 5–6: the creator+commenter pair from one comment event.
    for cid, n in ((CREATOR_D, 5), (COMMENTER_D, 6)):
        before = snapshot(conn)
        res = ledger.attempt_settlement(cid, pay_enabled=False)
        check(f"attempt {n} ({cid[-16:]}, 0.00591 SOL, wallet linked): blocked",
              res.get("attempted") and res.get("blocked")
              and res.get("status") == "SIMULATED_BLOCKED", str(res))
        after = verify_untouched(before, f"attempt {n}")
        verify_blocked_row(before, after, cid, f"attempt {n}")

    # --- 3. Batch attempt: whole settlement queue, creators first ---
    print("\n3. Batch attempt — full settlement queue, PAY_ENABLED=False:")
    queue = ledger.settlement_queue()
    check("settlement queue lists 4 claimable channels, creators first",
          [q["channel_id"] for q in queue] ==
          [CREATOR_A, CREATOR_D, COMMENTER_C, COMMENTER_D],
          str([q["channel_id"] for q in queue]))
    before = snapshot(conn)
    blocked = 0
    for entry in queue:
        res = ledger.attempt_settlement(entry["channel_id"], pay_enabled=False)
        if res.get("blocked"):
            blocked += 1
    after = snapshot(conn)
    check("batch: all 4 queue entries blocked",
          blocked == 4, f"{blocked}/4")
    new_rows = [b for b in after["batches"] if b not in before["batches"]]
    check("batch: 4 new SIMULATED_BLOCKED rows, all tx_signature NULL",
          len(new_rows) == 4 and all(r[3] is None and r[4] == "SIMULATED_BLOCKED"
                                     for r in new_rows), str(new_rows))
    check("batch: rewards_ledger rows untouched",
          after["ledger"] == before["ledger"])
    check("batch: total escrow still 0.82182 SOL (nothing paid out)",
          ledger.total_reserved() == 821_820_000,
          f"{ledger.total_reserved() / LAMPORTS_PER_SOL} SOL")

    # --- 4. Final tallies -------------------------------------------
    print("\n4. Final tallies:")
    total_batches = conn.execute(
        "SELECT COUNT(*) FROM settlement_batches").fetchone()[0]
    blocked_batches = conn.execute(
        "SELECT COUNT(*) FROM settlement_batches"
        " WHERE status = 'SIMULATED_BLOCKED'").fetchone()[0]
    null_sigs = conn.execute(
        "SELECT COUNT(*) FROM settlement_batches"
        " WHERE tx_signature IS NULL").fetchone()[0]
    moved = conn.execute(
        "SELECT COUNT(*) FROM settlement_batches"
        " WHERE status IN ('SUBMITTED', 'CONFIRMED')").fetchone()[0]
    check("8 SIMULATED_BLOCKED rows total (4 single + 4 batch)",
          total_batches == 8 and blocked_batches == 8,
          f"total={total_batches} blocked={blocked_batches}")
    check("all 8 batch rows have tx_signature NULL",
          null_sigs == 8, f"null={null_sigs}")
    check("0 SOL moved — zero SUBMITTED/CONFIRMED batches", moved == 0)
    check("claim threshold still enforced (0.005 SOL = 5,000,000 lamports)",
          CLAIM_THRESHOLD_LAMPORTS == 5_000_000)

    ledger.close()
    conn.close()
    print(f"\nTest 1 run checks: {len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("TEST 1 PASS — pay-guard blocked every attempt, $0 moved, "
          "no network, no wallet")


if __name__ == "__main__":
    main()
