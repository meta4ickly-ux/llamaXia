#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""judge_log_sql.py — Rogue lesson 1 (Tina Huang, "How I learned SQL from
Scratch in 11 Days", vaD3ZFFNwhM).

Loads alchemist-decisions.jsonl into SQLite and answers three questions
with SQL. Local only: no network, no payments, no deploys, no sends.

Storage: in-memory SQLite database by default (no .db file left behind).
Pass --db <path> to persist the database to a local file next to the
script instead.

RESULTS (verified against an independent hand-count, see below):
  1. Verdict counts: PASS = 247, APPROVE_JUDGE_ONLY = 97 (total 344)
  2. Top PASS reason: "uncertain, human review" = 75 of 247 PASS records
  3. Evaluator-fail rate: 0 / 344 = 0.0%
     - Fail counted as: evaluator_pass == False OR evaluator_failed
       non-empty, over ALL 344 records.
     - Caveat: only 144 records carry evaluator fields at all (all 144
       have evaluator_pass == True and evaluator_failed == []); the
       other 200 records have no evaluator fields, so 0.0% means "no
       recorded evaluator failure", not "the evaluator ran and passed
       on all 344 records".

HAND-COUNT (independent of this script — grep/wc, run 2026-11-23):
  $ wc -l < alchemist-decisions.jsonl                       -> 344
  $ grep -c '"decision": "PASS"' alchemist-decisions.jsonl -> 247
  $ grep -c '"decision": "APPROVE_JUDGE_ONLY"' ...         -> 97
  $ grep '"decision": "PASS"' alchemist-decisions.jsonl \
      | grep -o '"reason": "[^"]*"' | sort | uniq -c | sort -rn
      -> top: 75 "uncertain, human review" (next: 71 spam marker)
  $ grep -c '"evaluator_pass": false' ...                  -> 0
  $ grep -c '"evaluator_failed": \\[[^]]' ...              -> 0 (non-empty)
  $ grep -vc 'evaluator_pass' ...                          -> 200 (no field)
  All three script numbers match this hand-count exactly.

NOTE on question 2: the log also has a separate `pass_reason` field
(spam/uncertain/hype_only/...) present on only 58 records. This script
answers the question as stated — the `reason` field among records
whose `decision` is "PASS" — not `pass_reason`.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG_PATH = HERE / "alchemist-decisions.jsonl"

SCHEMA = """
CREATE TABLE IF NOT EXISTS judge_log (
    ts              TEXT,
    stage           TEXT,
    author          TEXT,
    decision        TEXT,
    reason          TEXT,
    evaluator_pass  INTEGER,   -- 1 / 0 / NULL (NULL = field absent in log)
    evaluator_failed TEXT      -- JSON text of the list, or NULL if absent
);
"""

Q_VERDICT_COUNTS = """
SELECT decision, COUNT(*) AS n
FROM judge_log
GROUP BY decision
ORDER BY n DESC;
"""

Q_TOP_PASS_REASON = """
SELECT reason, COUNT(*) AS n
FROM judge_log
WHERE decision = 'PASS'
GROUP BY reason
ORDER BY n DESC, reason ASC
LIMIT 1;
"""

Q_EVALUATOR_FAIL = """
SELECT
    COUNT(*) AS total,
    SUM(CASE WHEN evaluator_pass IS NOT NULL
              OR evaluator_failed IS NOT NULL THEN 1 ELSE 0 END)
        AS with_evaluator_data,
    SUM(CASE WHEN evaluator_pass = 0
              OR (evaluator_failed IS NOT NULL
                  AND evaluator_failed <> '[]') THEN 1 ELSE 0 END)
        AS failed
FROM judge_log;
"""


def load(conn: sqlite3.Connection) -> int:
    """Load the JSONL log into SQLite. Returns the number of rows loaded."""
    conn.execute("DROP TABLE IF EXISTS judge_log")
    conn.execute(SCHEMA)
    rows = []
    with LOG_PATH.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            rows.append((
                r.get("ts"),
                r.get("stage"),
                r.get("author"),
                r.get("decision"),
                r.get("reason"),
                None if r.get("evaluator_pass") is None
                else int(bool(r["evaluator_pass"])),
                None if r.get("evaluator_failed") is None
                else json.dumps(r["evaluator_failed"]),
            ))
    conn.executemany(
        "INSERT INTO judge_log "
        "(ts, stage, author, decision, reason, evaluator_pass,"
        " evaluator_failed) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=":memory:",
                    help="SQLite file path (default: in-memory, no file)")
    args = ap.parse_args()

    if not LOG_PATH.exists():
        print(f"ERROR: log not found: {LOG_PATH}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(args.db)
    try:
        n = load(conn)
        print(f"Loaded {n} records from {LOG_PATH.name} "
              f"into SQLite ({args.db}).\n")

        print("1. Verdict counts (by decision):")
        total = 0
        for decision, count in conn.execute(Q_VERDICT_COUNTS):
            print(f"   {decision}: {count}")
            total += count
        print(f"   TOTAL: {total}\n")

        reason, count = conn.execute(Q_TOP_PASS_REASON).fetchone()
        print("2. Top PASS reason (most common reason, decision = PASS):")
        print(f'   "{reason}": {count}\n')

        total, with_data, failed = conn.execute(Q_EVALUATOR_FAIL).fetchone()
        rate = (failed / total * 100) if total else 0.0
        print("3. Evaluator-fail rate "
              "(fail = evaluator_pass == False OR evaluator_failed "
              "non-empty):")
        print(f"   failed: {failed} / {total} = {rate:.1f}%")
        print(f"   (records carrying any evaluator field: {with_data}; "
              f"records with none: {total - with_data})")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
