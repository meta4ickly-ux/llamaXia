# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""llamaXia Test 2 — duplicate handling on Xander's patterns, Nov 28, 2026.

Simulated tips in the bridge only. Pay disabled, mainnet off,
$0 moved, no deploys, no sends, no pushes, no live network calls.

Patterns mirrored from Xander's urlshortenerapi (as documented in
~/workspace/your_files/xander-payments-real-testing-plan-nov20.md,
"Test 2" section — no repo access, no new Xander facts invented):
  1. Background logging via bounded Channel + batch inserts:
     mirrored as a bounded queue (maxsize 25) with a worker thread
     draining it and calling accrue() — the producer blocks when
     the queue is full, exactly like a bounded Channel, and no
     event is lost if the worker is slow.
  2. HybridCache / idempotent key lookup before write: mirrored
     as a local seen-key cache checked before the ledger insert —
     a replay hits the cache and returns duplicate_decision
     without touching the DB; evicting the cache falls through to
     the DB, which still rejects the replay (DB is source of
     truth, cache is only an accelerator).
  3. Timezone-grouped stats: the ledger buckets by UTC date
     (reserved_cap_date, per the founder's schema). NOTE: the
     plan also says "Phoenix time first" for the stats endpoint —
     that is a display-layer concern, not ledger behavior; the
     ledger's cap date is UTC, so this run verifies UTC bucketing
     and flags the Phoenix-first display as untested here.

Fixture (unit math checked up front):
  - Locked rate: 10,000 lamports (0.00001 SOL) per APPROVE.
    100 tips at one APPROVE each, both roles = 200 rows x 10,000
    = 2,000,000 lamports = 0.002 SOL total — far under the
    1 SOL/day cap, so cap-blocking CANNOT interfere with the
    dedup signal on the main fixture. (Test 1's brief got this
    wrong once: 80 APPROVEs = 0.0008 SOL, not 0.8 SOL.)
  - 100 tip events: 10 creators x 10 videos each, 100 distinct
    commenters (one per event). Every event accrues BOTH a
    CREATOR row and a COMMENTER row (distinct idempotency keys).
  - Expected unique rows, day 1: 200 (main feed) + 2 (same
    comment under a different video) + 40 (crash-retry batch:
    20 events x 2 roles) = 242 rows, 2,420,000 lamports
    = 0.00242 SOL reserved.
  - Hand-computed per-channel balances, day 1:
    each main creator 10 x 10,000 = 100,000 lamports;
    each main commenter 1 x 10,000 = 10,000 lamports;
    alt-video creator/commenter 10,000 each;
    each crash-batch creator 2 x 10,000 = 20,000 lamports;
    each crash-batch commenter 10,000.

Run: .venv/bin/python test2_dedup_run-nov28.py
"""

import ast
import os
import queue
import sqlite3
import sys
import tempfile
import threading
from datetime import date

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

from rewards_ledger import (  # noqa: E402
    RewardsLedger, CLAIM_THRESHOLD_LAMPORTS, LAMPORTS_PER_SOL,
    REWARD_LAMPORTS, DAILY_CAP_LAMPORTS, BLOCKED_GUARD,
)

DAY1 = date(2026, 11, 28)
DAY2 = date(2026, 11, 29)
DAY3 = date(2026, 11, 30)

PASS = []
FAIL = []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def row_count(conn, where="1=1"):
    return conn.execute(
        f"SELECT COUNT(*) FROM rewards_ledger WHERE {where}").fetchone()[0]


class IdempotencyCache:
    """HybridCache-style seen-key cache: lookup before write.

    Positive entries only (a key seen = already accrued or
    guard-written). Eviction falls through to the DB, which is
    the source of truth. Mirrors Xander's HybridCache / negative
    cache for payment-order lookups: a repeated tip must not
    double-pay, with or without the cache warm.
    """

    def __init__(self):
        self._seen = {}

    def lookup(self, key):
        return key in self._seen

    def store(self, key):
        self._seen[key] = True

    def evict_all(self):
        self._seen.clear()

    def __len__(self):
        return len(self._seen)


def make_events(n_events, creator_prefix, commenter_prefix, video_prefix,
                start=0):
    """Build (video_id, comment_id, creator_id, commenter_id, decision_id)
    tuples. 10 creators share the events round-robin; one distinct
    commenter per event."""
    events = []
    for i in range(start, start + n_events):
        creator_idx = i % 10
        events.append((
            f"{video_prefix}-{creator_idx}-{i}",
            f"SIM-CMT-T2-{i}",
            f"UC_SIM_T2_{creator_prefix}_CREATOR_{creator_idx}",
            f"UC_SIM_T2_{commenter_prefix}_COMMENTER_{i}",
            f"SIM-JUDGE-T2-{i}",
        ))
    return events


def accrue_event(ledger, ev, on_date=None):
    """Accrue both roles for one comment event. Returns (creator, commenter)."""
    vid, cid, creator, commenter, decision = ev
    r1 = ledger.accrue(creator, decision, is_creator=True,
                       on_date=on_date, video_id=vid, comment_id=cid)
    r2 = ledger.accrue(commenter, decision, is_creator=False,
                       on_date=on_date, video_id=vid, comment_id=cid)
    return r1, r2


def main():
    db_path = os.path.join(tempfile.gettempdir(), "test2_dedup-nov28.db")
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(db_path + suffix)
        except FileNotFoundError:
            pass
    print("Test 2 — duplicate handling on Xander's patterns, Nov 28, 2026")
    print(f"  temp DB: {db_path}")
    print("  Pay disabled, mainnet off, simulated tips only, $0 real\n")

    # --- 0. Static audit: no network surface -------------------------
    print("0. Static audit (no network possible in the ledger module):")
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

    ledger = RewardsLedger(db_path, today=DAY1)
    conn = sqlite3.connect(db_path)
    cache = IdempotencyCache()

    # --- 1. Pattern 1: bounded-channel ingestion, 100 events ---------
    print("\n1. Bounded-channel ingestion (Xander background-logging pattern):")
    events = make_events(100, "MAIN", "MAIN", "SIM-VID-T2")
    # Expected: 100 events x 2 roles = 200 unique rows.
    feed_q = queue.Queue(maxsize=25)  # bounded channel: producer blocks at 25
    stop = threading.Event()
    ingested = {"accrued": 0, "duplicate": 0, "other": 0}

    def worker():
        # Own connection: sqlite3 connections are thread-local by
        # default, so the worker opens its own RewardsLedger on the
        # same DB file (WAL mode lets both connections work).
        wledger = RewardsLedger(db_path, today=DAY1)
        while True:
            ev = feed_q.get()
            if ev is None:
                feed_q.task_done()
                wledger.close()
                return
            for res in accrue_event(wledger, ev):
                if res["accrued"]:
                    ingested["accrued"] += 1
                elif res.get("reason") == "duplicate_decision":
                    ingested["duplicate"] += 1
                else:
                    ingested["other"] += 1
            feed_q.task_done()

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    for ev in events:
        feed_q.put(ev)  # blocks if the bounded queue is full
    feed_q.put(None)
    t.join()
    check("bounded queue drained: 200 accrued rows from 100 events",
          ingested["accrued"] == 200 and ingested["duplicate"] == 0
          and ingested["other"] == 0, str(ingested))
    check("ledger holds exactly 200 UNCLAIMED rows after the feed",
          row_count(conn, "status = 'UNCLAIMED'") == 200,
          "rows=" + str(row_count(conn, "status = 'UNCLAIMED'")))
    check("reserved cap day 1 = 2,000,000 lamports (0.002 SOL, under cap)",
          ledger.reserved_cap(DAY1.isoformat()) == 2_000_000,
          f"{ledger.reserved_cap(DAY1.isoformat())} lamports")
    # Hand-computed per-channel balances.
    ok_cre = all(
        ledger.lookup(f"UC_SIM_T2_MAIN_CREATOR_{i}")["balance_lamports"] == 100_000
        for i in range(10))
    check("each of the 10 main creators at 100,000 lamports (10 APPROVEs)",
          ok_cre)
    ok_com = all(
        ledger.lookup(f"UC_SIM_T2_MAIN_COMMENTER_{i}")["balance_lamports"] == 10_000
        for i in range(100))
    check("each of the 100 main commenters at 10,000 lamports (1 APPROVE)",
          ok_com)

    # --- 2. Pattern 2: HybridCache lookup before write ---------------
    print("\n2. HybridCache-style idempotent lookup before write:")
    # Warm the cache with the keys we just accrued.
    for ev in events:
        vid, cid = ev[0], ev[1]
        cache.store(f"{vid}:{cid}:CREATOR")
        cache.store(f"{vid}:{cid}:COMMENTER")
    check("cache holds all 200 accrued keys", len(cache) == 200,
          f"keys={len(cache)}")
    # Replay #1 through the cache: every key is a hit, nothing reaches
    # the DB insert path, row count unchanged.
    cache_hits = 0
    for ev in events:
        vid, cid = ev[0], ev[1]
        for role in ("CREATOR", "COMMENTER"):
            if cache.lookup(f"{vid}:{cid}:{role}"):
                cache_hits += 1
    check("replay #1: all 200 keys hit the cache (no DB write attempted)",
          cache_hits == 200, f"hits={cache_hits}")
    check("ledger still exactly 200 rows after cache-served replay",
          row_count(conn) == 200, f"rows={row_count(conn)}")
    # Cache eviction (invalidation): cold cache falls through to the DB,
    # which must still reject every replay as duplicate_decision.
    cache.evict_all()
    check("cache evicted (invalidation): 0 keys cached", len(cache) == 0)
    dup = 0
    for ev in events:
        for res in accrue_event(ledger, ev):
            if not res["accrued"] and res.get("reason") == "duplicate_decision":
                dup += 1
    check("replay #2 (cold cache): all 200 re-submits duplicate_decision",
          dup == 200, f"dup={dup}")
    check("ledger still exactly 200 rows after cold-cache replay",
          row_count(conn) == 200, f"rows={row_count(conn)}")

    # --- 3. Triple delivery: subset replayed a second time ------------
    print("\n3. Triple delivery (10 events delivered a third time):")
    dup = 0
    for ev in events[:10]:
        for res in accrue_event(ledger, ev):
            if not res["accrued"] and res.get("reason") == "duplicate_decision":
                dup += 1
    check("triple delivery: all 20 re-submits duplicate_decision",
          dup == 20, f"dup={dup}")
    check("ledger still exactly 200 rows after triple delivery",
          row_count(conn) == 200, f"rows={row_count(conn)}")

    # --- 4. Same comment_id, different video_id — must accrue ---------
    print("\n4. Same comment_id under a different video_id (new key):")
    ev0 = events[0]
    alt = ("SIM-VID-T2-ALT", ev0[1], "UC_SIM_T2_ALT_CREATOR_0",
           "UC_SIM_T2_ALT_COMMENTER_0", "SIM-JUDGE-T2-ALT-0")
    r1, r2 = accrue_event(ledger, alt)
    check("same comment_id + different video_id accrues BOTH roles",
          r1["accrued"] and r2["accrued"], f"{r1} / {r2}")
    check("ledger now 202 rows", row_count(conn) == 202,
          f"rows={row_count(conn)}")
    check("alt creator and commenter each at 10,000 lamports",
          ledger.lookup("UC_SIM_T2_ALT_CREATOR_0")["balance_lamports"] == 10_000
          and ledger.lookup("UC_SIM_T2_ALT_COMMENTER_0")["balance_lamports"] == 10_000)
    # And re-submitting the alt event is a duplicate.
    r1, r2 = accrue_event(ledger, alt)
    check("alt event replay: both roles duplicate_decision",
          r1.get("reason") == "duplicate_decision"
          and r2.get("reason") == "duplicate_decision")

    # --- 5. Role rows are distinct keys; each exists exactly once -----
    print("\n5. CREATOR vs COMMENTER rows for one event (distinct keys):")
    vid, cid = events[0][0], events[0][1]
    n_cre = conn.execute(
        "SELECT COUNT(*) FROM rewards_ledger WHERE idempotency_key = ?",
        (f"{vid}:{cid}:CREATOR",)).fetchone()[0]
    n_com = conn.execute(
        "SELECT COUNT(*) FROM rewards_ledger WHERE idempotency_key = ?",
        (f"{vid}:{cid}:COMMENTER",)).fetchone()[0]
    check("event 0: exactly one CREATOR row and one COMMENTER row",
          n_cre == 1 and n_com == 1, f"creator={n_cre} commenter={n_com}")
    r1, r2 = accrue_event(ledger, events[0])
    check("event 0 re-submit: both roles duplicate_decision",
          r1.get("reason") == "duplicate_decision"
          and r2.get("reason") == "duplicate_decision")

    # --- 6. Watcher retry after a crash mid-batch --------------------
    print("\n6. Watcher crash mid-batch (first half re-submitted):")
    crash_events = make_events(20, "CRASH", "CRASH", "SIM-VID-T2-CRASH",
                               start=1000)
    # First half goes in, then the "crash": worker stops mid-batch.
    for ev in crash_events[:10]:
        r1, r2 = accrue_event(ledger, ev)
        assert r1["accrued"] and r2["accrued"], f"crash-batch seed failed: {r1} {r2}"
    check("first half of crash batch accrued (10 events = 20 rows)",
          row_count(conn) == 222, f"rows={row_count(conn)}")
    # Watcher restarts and re-submits the WHOLE batch: first half must
    # be duplicates, second half must accrue.
    dup = acc = 0
    for ev in crash_events:
        for res in accrue_event(ledger, ev):
            if res["accrued"]:
                acc += 1
            elif res.get("reason") == "duplicate_decision":
                dup += 1
    check("crash retry: first half 20 duplicate_decision, second half 20 accrued",
          dup == 20 and acc == 20, f"dup={dup} acc={acc}")
    check("ledger now 242 rows (200 + 2 alt + 40 crash-batch)",
          row_count(conn) == 242, f"rows={row_count(conn)}")
    check("reserved cap day 1 = 2,420,000 lamports (0.00242 SOL, no double-count)",
          ledger.reserved_cap(DAY1.isoformat()) == 2_420_000,
          f"{ledger.reserved_cap(DAY1.isoformat())} lamports")
    check("live escrow total_reserved = 2,420,000 lamports",
          ledger.total_reserved() == 2_420_000,
          f"{ledger.total_reserved()} lamports")
    ok_crash_cre = all(
        ledger.lookup(f"UC_SIM_T2_CRASH_CREATOR_{i}")["balance_lamports"] == 20_000
        for i in range(10))
    check("each crash-batch creator at 20,000 lamports (2 APPROVEs)",
          ok_crash_cre)
    ok_crash_com = all(
        ledger.lookup(f"UC_SIM_T2_CRASH_COMMENTER_{i}")["balance_lamports"] == 10_000
        for i in range(1000, 1020))
    check("each crash-batch commenter at 10,000 lamports", ok_crash_com)

    # --- 7. Pattern 3: UTC day bucketing (timezone-grouped stats) -----
    print("\n7. UTC day bucketing (timezone-grouped stats):")
    day2_events = make_events(5, "DAY2", "DAY2", "SIM-VID-T2-D2", start=2000)
    for ev in day2_events:
        r1, r2 = accrue_event(ledger, ev, on_date=DAY2)
        assert r1["accrued"] and r2["accrued"]
    check("day-2 events (5 x 2 roles) accrued to 2026-11-29",
          ledger.reserved_cap(DAY2.isoformat()) == 100_000,
          f"{ledger.reserved_cap(DAY2.isoformat())} lamports")
    check("day-1 cap unchanged by day-2 accruals (2,420,000 lamports)",
          ledger.reserved_cap(DAY1.isoformat()) == 2_420_000,
          f"{ledger.reserved_cap(DAY1.isoformat())} lamports")
    check("day-2 rows carry reserved_cap_date 2026-11-29",
          row_count(conn, "reserved_cap_date = '2026-11-29'") == 10,
          "rows=" + str(row_count(conn, "reserved_cap_date = '2026-11-29'")))
    # A Phoenix-time reading of the same timestamps would bucket
    # identically here only because the test clock is date-pinned;
    # the ledger itself stores UTC dates — that is the verified fact.
    # (Phoenix-first display grouping is a stats-endpoint concern,
    # not tested against the ledger in this run.)

    # --- 8. Guard + retry under the Test 2 fixture shape --------------
    print("\n8. BLOCKED_GUARD + retry (separate temp DB, partial index):")
    guard_db = os.path.join(tempfile.gettempdir(), "test2_guard-nov28.db")
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(guard_db + suffix)
        except FileNotFoundError:
            pass
    g = RewardsLedger(guard_db, today=DAY1)
    gconn = sqlite3.connect(guard_db)
    # Fill day 1 to the cap exactly: 100,000 APPROVEs' worth is too
    # many rows to write one by one, so fill with one big row per
    # channel at 10,000-lamport multiples (exact multiples of the
    # locked rate): 100 channels x 10,000,000 lamports = 1 SOL.
    for i in range(100):
        r = g.accrue(f"UC_SIM_T2_GUARD_FILL_{i}", f"SIM-JUDGE-GUARD-FILL-{i}",
                     amount_lamports=10_000_000, is_creator=False,
                     video_id=f"SIM-VID-GUARD-{i}", comment_id=f"SIM-CMT-G-{i}")
        assert r["accrued"], f"guard fill failed: {r}"
    check("guard DB day 1 filled to exactly 1 SOL (the cap)",
          g.reserved_cap(DAY1.isoformat()) == DAILY_CAP_LAMPORTS,
          f"{g.reserved_cap(DAY1.isoformat())} lamports")
    blocked = g.accrue("UC_SIM_T2_GUARD_VICTIM", "SIM-JUDGE-GUARD-VICTIM",
                       is_creator=False, video_id="SIM-VID-GUARD-V",
                       comment_id="SIM-CMT-G-V")
    check("one more APPROVE on a full cap day: daily_cap_exceeded",
          blocked == {"accrued": False, "reason": "daily_cap_exceeded"},
          str(blocked))
    guard_rows = gconn.execute(
        "SELECT COUNT(*) FROM rewards_ledger WHERE status = 'BLOCKED_GUARD'"
        ).fetchone()[0]
    guard_key = gconn.execute(
        "SELECT idempotency_key FROM rewards_ledger WHERE status = 'BLOCKED_GUARD'"
        ).fetchone()[0]
    check("guard row written with the ORIGINAL idempotency key",
          guard_rows == 1 and guard_key == "SIM-VID-GUARD-V:SIM-CMT-G-V:COMMENTER",
          f"rows={guard_rows} key={guard_key}")
    check("guard row reserved no cap (day 1 still exactly 1 SOL)",
          g.reserved_cap(DAY1.isoformat()) == DAILY_CAP_LAMPORTS)
    # Same decision retried on day 2 (cap free): must accrue.
    g2 = RewardsLedger(guard_db, today=DAY2)
    retry = g2.accrue("UC_SIM_T2_GUARD_VICTIM", "SIM-JUDGE-GUARD-VICTIM",
                      is_creator=False, video_id="SIM-VID-GUARD-V",
                      comment_id="SIM-CMT-G-V")
    check("same decision retried day 2: accrues normally (partial index)",
          retry["accrued"], str(retry))
    check("guard row still present as audit (1 guard + 1 live row, same key)",
          gconn.execute(
              "SELECT COUNT(*) FROM rewards_ledger WHERE idempotency_key = ?",
              ("SIM-VID-GUARD-V:SIM-CMT-G-V:COMMENTER",)).fetchone()[0] == 2)
    # A second guard on day 3 with the same key must also be allowed.
    g3 = RewardsLedger(guard_db, today=DAY3)
    # Fill day 3 to the cap first.
    for i in range(100):
        r = g3.accrue(f"UC_SIM_T2_GUARD_FILL3_{i}", f"SIM-JUDGE-GUARD-FILL3-{i}",
                      amount_lamports=10_000_000, is_creator=False,
                      video_id=f"SIM-VID-GUARD3-{i}", comment_id=f"SIM-CMT-G3-{i}")
        assert r["accrued"], f"guard fill day 3 failed: {r}"
    blocked3 = g3.accrue("UC_SIM_T2_GUARD_VICTIM", "SIM-JUDGE-GUARD-VICTIM",
                         is_creator=False, video_id="SIM-VID-GUARD-V",
                         comment_id="SIM-CMT-G-V")
    check("same decision blocked again on full day 3: daily_cap_exceeded",
          blocked3.get("reason") == "daily_cap_exceeded", str(blocked3))
    check("two BLOCKED_GUARD rows now share the original key (partial index)",
          gconn.execute(
              "SELECT COUNT(*) FROM rewards_ledger WHERE status = 'BLOCKED_GUARD'"
              " AND idempotency_key = ?",
              ("SIM-VID-GUARD-V:SIM-CMT-G-V:COMMENTER",)).fetchone()[0] == 2)
    g.close()
    g2.close()
    g3.close()
    gconn.close()

    # --- 9. Final tallies (main DB) ------------------------------------
    print("\n9. Final tallies (main temp DB):")
    total = row_count(conn)
    unclaimed = row_count(conn, "status = 'UNCLAIMED'")
    guard_main = row_count(conn, "status = 'BLOCKED_GUARD'")
    check("main DB: 252 rows total (242 day 1 + 10 day 2), 0 guard rows",
          total == 252 and unclaimed == 252 and guard_main == 0,
          f"total={total} unclaimed={unclaimed} guard={guard_main}")
    check("no PENDING_SETTLEMENT / PAID rows (nothing settled, $0 moved)",
          row_count(conn, "status IN ('PENDING_SETTLEMENT', 'PAID')") == 0)
    check("settlement_batches empty in the main DB ($0 moved)",
          conn.execute("SELECT COUNT(*) FROM settlement_batches").fetchone()[0] == 0)
    check("claim threshold constant intact (0.005 SOL = 5,000,000 lamports)",
          CLAIM_THRESHOLD_LAMPORTS == 5_000_000)

    ledger.close()
    conn.close()
    print(f"\nTest 2 run checks: {len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("TEST 2 PASS — 100 simulated tips, no duplicates, no lost rows, "
          "guard+retry proven, $0 moved")


if __name__ == "__main__":
    main()
