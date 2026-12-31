# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Create (or open) the llamaXia rewards ledger database.

Usage:
    .venv/bin/python init_rewards_db.py [path/to/rewards.db]

Default path: rewards.db next to this script. Local only — creates
the founder's exact schema (rewards_ledger, wallet_bindings,
settlement_batches + indexes) and nothing else. No payments, no
network, no SOL moved. Run it once per fresh database; the ledger
module creates the same tables on first open, so this script is
mainly the explicit harness / migration entry point.

Every connection is opened with PRAGMA foreign_keys = ON and
PRAGMA journal_mode = WAL (same as rewards_ledger._connect).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rewards_ledger import _connect, create_tables  # noqa: E402


def main():
    db_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "rewards.db")
    conn = _connect(db_path)
    create_tables(conn)
    fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    print(f"ledger db: {db_path}")
    print(f"foreign_keys: {fk} (1 = ON)")
    print(f"journal_mode: {journal}")
    print(f"tables: {', '.join(tables)}")
    conn.close()
    print("OK — schema ready, $0 moved")


if __name__ == "__main__":
    main()
