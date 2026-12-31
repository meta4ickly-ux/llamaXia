#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Test 3 — Solana devnet settlement harness (llamaXia, Nov 28 2026).

WHAT THIS IS: the interactive run for Test 3. It settles ONE simulated
channel's accrued rewards on Solana DEVNET ONLY and records the result
in a fresh temp SQLite rewards ledger.

WHAT IT IS NOT: it does not touch production code, the bridge's
pay_comment() (which stays PAY_DISABLED), mainnet, or any real SOL.
Devnet SOL is $0 test money. Nothing here reads a production payer
key (SOLANA_PAYER_KEYPAIR is never read) or any mainnet flag.

PAYER KEYPERSISTENCE (Nov 28 2026 hardening): the devnet payer is
NOT purely ephemeral anymore. After generating it, the harness
writes its 64-byte secret (standard Solana CLI keypair format:
json.dumps(list(bytes(payer)))) to .tmp/devnet-payer.json with 0600
permissions, BEFORE printing the pubkey or asking for the airdrop,
and reloads it on restart (Keypair.from_bytes(bytes(json.loads(
path.read_text())))) unless --new-payer is passed. A crash no
longer strands the funded balance or burns a faucet request.
DEVNET-ONLY throwaway key, test money only, NEVER a mainnet key.
The file is gitignored (.tmp/) — delete it when Test 3 work is
done. The secret is never printed or logged, only the pubkey.

TWO-PHASE LEDGER UPDATE (Nov 28 2026 hardening): after send
returns a signature and BEFORE awaiting confirmation, the harness
calls begin_settlement(channel, tx_signature=sig), which flips the
rows to PENDING_SETTLEMENT and records the in-flight SUBMITTED
batch row. A crash between send and confirmation leaves PENDING
rows + a SUBMITTED signature — recovery is just the
reconciliation check, never a blind re-send. Only after the
transaction is confirmed AND fetched clean (meta.err is None)
does mark_paid flip the same batch to CONFIRMED. The in-flight
signature is also mirrored to .tmp/test3-inflight.json; on
startup the harness refuses to start a new run while an
in-flight SUBMITTED record exists (unless --ignore-inflight is
passed after hand reconciliation).

BATCH MATH (get this right — Test 1's brief was off 1000x):
  500 APPROVEs x 10,000 lamports/APPROVE = 5,000,000 lamports
  = 0.005 SOL — exactly the settlement_batches CHECK threshold
  (total_lamports >= 5000000) and ~5.6x the ~890,880-lamport
  rent-exempt minimum. The devnet treasury address currently holds
  0 lamports (uninitialized system account, checked 2026-11-28), so
  a 10,000-lamport Phase 1 transfer alone would FAIL rent — the
  5,000,000-lamport batch covers rent in one shot. That is why Test 3
  settles a full threshold batch, not a single 0.00001 SOL tip.

FUNDING: the founder taps faucet.solana.com (GitHub sign-in) and
sends 1-2 devnet SOL to the printed payer pubkey. Faucet limit is
~2 requests per 8 hours — fund once, reuse the same run. On a
re-run the SAME payer is reloaded from .tmp/devnet-payer.json, so
no new faucet tap is needed unless the balance is low; pass
--new-payer to force a fresh keypair (and fund the new pubkey).

MODES:
  --simulate   Build + sign + simulate the 5,000,000-lamport transfer
               on devnet. No funding, no pause, no tx sent, $0.
               (Unfunded payer returns InvalidAccountForFee — expected;
               the point is the tx builds and the runtime evaluates it.)
  (no flag)    Full interactive run: seed ledger, print payer pubkey,
               PAUSE for the founder's funding tap, then send on
               devnet, confirm, verify, and flip the ledger rows to
               PAID with the tx signature recorded.

FAILURE RULE: on any failure before the send, ledger rows stay
UNCLAIMED and no tx is attempted. On a send that confirms but a
ledger write that fails afterwards, the signature is printed loudly
so it can be reconciled by hand — money state is on-chain, the
ledger must never silently disagree with it.

GATES (hard refusals, exit non-zero, nothing sent):
  - SOLANA_NETWORK set to anything but "devnet" (unset = devnet).
  - Payer balance after funding < 5,000,000 + 10,000 lamports fee
    buffer (covers the 5,000-lamport fee with room).
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import uuid

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from rewards_ledger import RewardsLedger  # noqa: E402

DEVNET_RPC = "https://api.devnet.solana.com"
TREASURY_ADDRESS = "AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY"
LAMPORTS_PER_SOL = 1_000_000_000
REWARD_LAMPORTS = 10_000            # 0.00001 SOL per APPROVE (Phase 1, locked)
BATCH_APPROVES = 500                # 500 x 10,000 = 5,000,000 lamports
BATCH_LAMPORTS = BATCH_APPROVES * REWARD_LAMPORTS   # 5,000,000 = 0.005 SOL
FEE_BUFFER_LAMPORTS = 10_000        # covers the ~5,000-lamport fee with room
RENT_EXEMPT_MIN_LAMPORTS = 890_880  # Solana rent-exempt minimum
TEST_CHANNEL_ID = "UCTEST3DEVNET0001"  # simulated channel id, Test 3 only

EXPLORER = "https://explorer.solana.com/tx/{sig}?cluster=devnet"

# Devnet-only throwaway state (gitignored .tmp/, 0600 files).
# NEVER a mainnet key. Delete when Test 3 work is done.
PAYER_KEY_FILE = os.path.join(BASE_DIR, ".tmp", "devnet-payer.json")
INFLIGHT_FILE = os.path.join(BASE_DIR, ".tmp", "test3-inflight.json")


def load_or_create_payer(new_payer=False):
    """Devnet payer keypair, persisted BEFORE any funding tap.

    Saved as json.dumps(list(bytes(payer))) — the 64-byte
    secret+pubkey array in standard Solana CLI keypair format, so
    the file can also be inspected or reused with CLI tools.
    Reloaded on restart unless --new-payer is passed. The secret
    is never printed or logged; only the pubkey is."""
    from solders.keypair import Keypair

    if os.path.exists(PAYER_KEY_FILE) and not new_payer:
        try:
            secret = bytes(json.loads(open(PAYER_KEY_FILE).read()))
            if len(secret) != 64:
                raise ValueError(f"expected 64 bytes, got {len(secret)}")
            payer = Keypair.from_bytes(secret)
            print(f"Reused saved devnet payer {payer.pubkey()} "
                  f"from {PAYER_KEY_FILE} (no new faucet tap needed "
                  "unless the balance is low).")
            return payer, True
        except Exception as e:
            print(f"WARNING: saved payer file unreadable ({e}); "
                  "generating a fresh keypair.")
    payer = Keypair()
    os.makedirs(os.path.dirname(PAYER_KEY_FILE), exist_ok=True)
    fd = os.open(PAYER_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(list(bytes(payer))))
    os.chmod(PAYER_KEY_FILE, 0o600)
    print(f"Saved new devnet payer to {PAYER_KEY_FILE} (0600, "
          "devnet-only throwaway — delete when Test 3 work is done).")
    return payer, False


def write_inflight(db_path, channel_id, batch_id, sig, status):
    """Mirror the in-flight settlement to disk (0600) so a crash
    between send and confirmation is recoverable: the signature,
    batch and ledger DB path are all on record."""
    os.makedirs(os.path.dirname(INFLIGHT_FILE), exist_ok=True)
    fd = os.open(INFLIGHT_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps({
            "db_path": db_path, "channel_id": channel_id,
            "batch_id": batch_id, "tx_signature": sig, "status": status,
        }, indent=2))
    os.chmod(INFLIGHT_FILE, 0o600)


def read_inflight():
    if not os.path.exists(INFLIGHT_FILE):
        return None
    try:
        return json.loads(open(INFLIGHT_FILE).read())
    except Exception as e:
        print(f"WARNING: in-flight file unreadable ({e}); treating as absent.")
        return None


def check_inflight_startup(ignore_inflight=False):
    """Refuse a new run while a previous settlement is in flight.

    A SUBMITTED record means a tx was sent but confirmation was
    never recorded — re-sending would risk a double-spend. Reconcile
    the printed signature first (fetch it with
    max_supported_transaction_version=0, then mark_paid on the
    recorded DB), then re-run with --ignore-inflight. A PAID record
    is resolved: note it and clear it."""
    rec = read_inflight()
    if rec is None:
        return True
    if rec.get("status") == "PAID":
        print(f"Note: previous in-flight record {rec['tx_signature'][:12]}… "
              "is already PAID; clearing it.")
        os.remove(INFLIGHT_FILE)
        return True
    print()
    print("=" * 70)
    print("IN-FLIGHT SETTLEMENT FOUND — refusing to start a new run:")
    print(f"  signature: {rec.get('tx_signature')}")
    print(f"  batch:     {rec.get('batch_id')}")
    print(f"  channel:   {rec.get('channel_id')}")
    print(f"  ledger DB: {rec.get('db_path')}")
    print("  A tx was sent but confirmation was never recorded.")
    print("  Reconcile it first (verify the signature on devnet, then")
    print("  mark_paid on the recorded DB), then re-run with")
    print("  --ignore-inflight.")
    print("=" * 70)
    if ignore_inflight:
        print("Proceeding anyway (--ignore-inflight).")
        return True
    return False


def fail(msg):
    print(f"ABORT: {msg}", file=sys.stderr)
    return 1


def check_network_gate():
    """Devnet only. Anything else refuses before anything is built."""
    network = os.environ.get("SOLANA_NETWORK", "devnet").lower()
    if network != "devnet":
        return False, network
    return True, network


def seed_ledger():
    """Fresh temp SQLite DB, 500 APPROVEs, MANUAL_TEST binding to the
    devnet treasury (Test 3 settles TO the treasury on devnet — the
    destination is the treasury pubkey, not a creator wallet, because
    this test proves ledger -> rail -> on-chain settlement, not the
    claim portal, which is not built yet)."""
    tmp = tempfile.NamedTemporaryFile(prefix="test3-ledger-", suffix=".db",
                                      delete=False)
    tmp.close()
    ledger = RewardsLedger(tmp.name)
    accrued = 0
    for i in range(BATCH_APPROVES):
        res = ledger.accrue(
            TEST_CHANNEL_ID,
            decision_id=f"test3-decision-{i:03d}",
            amount_lamports=REWARD_LAMPORTS,
            is_creator=True,
            video_id="test3-video",
            comment_id=f"test3-comment-{i:03d}",
        )
        if not res["accrued"]:
            ledger.close()
            raise RuntimeError(f"seed failed at row {i}: {res}")
        accrued += REWARD_LAMPORTS
    link = ledger.link_wallet(TEST_CHANNEL_ID, TREASURY_ADDRESS, "MANUAL_TEST")
    if not link["linked"]:
        ledger.close()
        raise RuntimeError(f"wallet binding failed: {link}")
    agg = ledger.lookup(TEST_CHANNEL_ID)
    assert accrued == BATCH_LAMPORTS, (accrued, BATCH_LAMPORTS)
    assert agg["balance_lamports"] == BATCH_LAMPORTS, agg
    assert agg["claimable"] is True, agg
    print(f"Ledger seeded: {BATCH_APPROVES} APPROVEs x {REWARD_LAMPORTS} lamports "
          f"= {BATCH_LAMPORTS} lamports (0.005 SOL), channel {TEST_CHANNEL_ID}, "
          f"MANUAL_TEST binding -> devnet treasury, temp DB {tmp.name}")
    return ledger, tmp.name


async def build_transfer(payer, to_address, lamports):
    """Build + sign the transfer. Returns (client, signed txn)."""
    from solders.pubkey import Pubkey
    from solders.system_program import TransferParams, transfer
    from solders.transaction import VersionedTransaction
    from solders.message import MessageV0
    from solana.rpc.async_api import AsyncClient

    to_pubkey = Pubkey.from_string(to_address)
    client = AsyncClient(DEVNET_RPC)
    blockhash_resp = await client.get_latest_blockhash()
    ix = transfer(TransferParams(
        from_pubkey=payer.pubkey(), to_pubkey=to_pubkey, lamports=int(lamports)))
    msg = MessageV0.try_compile(payer.pubkey(), [ix], [],
                                blockhash_resp.value.blockhash)
    txn = VersionedTransaction(msg, [payer])
    return client, txn, blockhash_resp


async def simulate_batch():
    """--simulate mode: 5,000,000-lamport transfer, build + sign +
    simulate only. No funding, no tx sent."""
    from solders.keypair import Keypair

    payer = Keypair()  # in memory only, never funded, never written to disk
    print(f"Simulate payer (ephemeral, in-memory only): {payer.pubkey()}")
    print(f"Simulating {BATCH_LAMPORTS} lamports (0.005 SOL) -> "
          f"devnet treasury {TREASURY_ADDRESS}")
    client, txn, _ = await build_transfer(payer, TREASURY_ADDRESS, BATCH_LAMPORTS)
    try:
        sim = await client.simulate_transaction(txn)
    finally:
        await client.close()
    err = sim.value.err
    print(json.dumps({
        "mode": "simulate",
        "amount_lamports": BATCH_LAMPORTS,
        "amount_sol": BATCH_LAMPORTS / LAMPORTS_PER_SOL,
        "threshold_lamports": 5_000_000,
        "meets_threshold": BATCH_LAMPORTS >= 5_000_000,
        "rent_exempt_min_lamports": RENT_EXEMPT_MIN_LAMPORTS,
        "covers_rent": BATCH_LAMPORTS >= RENT_EXEMPT_MIN_LAMPORTS,
        "recipient": TREASURY_ADDRESS,
        "payer": str(payer.pubkey()),
        "simulation_error": str(err) if err else None,
        "simulation_logs": sim.value.logs or [],
        "note": "Simulation only — no funds, no faucet, no tx sent. "
                "Unfunded ephemeral payer returns InvalidAccountForFee; "
                "that is expected. The tx built, signed and was evaluated "
                "by the devnet runtime at the real 5,000,000-lamport size.",
    }, indent=2))
    print("Ephemeral keypair discarded — it was never written to disk.")
    return 0


async def run_interactive(new_payer=False, ignore_inflight=False):
    """Full Test 3 run. Pauses for the founder's funding tap."""
    from solana.rpc.async_api import AsyncClient
    from solders.signature import Signature
    from solana.rpc.commitment import Confirmed

    ok, network = check_network_gate()
    if not ok:
        return fail(f"SOLANA_NETWORK={network!r} — Test 3 runs on devnet only. "
                    "Unset it or set it to 'devnet'. Nothing sent.")
    if not check_inflight_startup(ignore_inflight):
        return fail("in-flight settlement unresolved (see above). "
                    "Nothing sent, no new ledger seeded.")
    ledger, db_path = seed_ledger()

    payer, reused = load_or_create_payer(new_payer)
    print()
    print("=" * 70)
    print("FUNDING NEEDED — founder's tap:")
    print(f"  Payer pubkey (devnet): {payer.pubkey()}")
    if reused:
        print("  (Saved payer reloaded — fund ONLY if the balance below")
        print("   comes back short; otherwise no new faucet tap needed.)")
    print("  Go to https://faucet.solana.com (GitHub sign-in), request")
    print("  1-2 devnet SOL to the pubkey above. (Faucet limit ~2 requests")
    print("  per 8 hours — fund once, this run uses it.)")
    print("=" * 70)
    print()
    input("Press Enter after funding...")
    print()

    # Balance gate: refuse to proceed on 0 / insufficient funds.
    async with AsyncClient(DEVNET_RPC) as client:
        bal = await client.get_balance(payer.pubkey())
    balance = bal.value
    needed = BATCH_LAMPORTS + FEE_BUFFER_LAMPORTS
    print(f"Payer balance: {balance} lamports "
          f"({balance / LAMPORTS_PER_SOL} SOL); need >= {needed} lamports.")
    if balance < needed:
        ledger.close()
        return fail(
            f"payer balance {balance} lamports is below the {needed} "
            "lamports needed (5,000,000 batch + 10,000 fee buffer). "
            "No tx attempted, ledger rows stay UNCLAIMED. Fund the "
            "printed pubkey and re-run — the SAME payer is reloaded "
            "from .tmp/devnet-payer.json, so the same tap funds the "
            "retry (pass --new-payer only if a fresh keypair is wanted).")

    # Build + simulate the funded tx first; abort on any error.
    client, txn, blockhash_resp = await build_transfer(
        payer, TREASURY_ADDRESS, BATCH_LAMPORTS)
    sig = None  # set the moment send returns; the except below
    # must know whether a tx is already on-chain.
    try:
        sim = await client.simulate_transaction(txn)
        if sim.value.err:
            return fail(f"funded simulation returned error: {sim.value.err}. "
                        "No tx sent, ledger rows stay UNCLAIMED.")
        print("Funded simulation clean — sending...")

        # TWO-PHASE, phase 1: send, then record the signature and
        # flip the rows to PENDING_SETTLEMENT *before* awaiting
        # confirmation. A crash from here on leaves PENDING rows +
        # a SUBMITTED signature — never UNCLAIMED ambiguity.
        resp = await client.send_transaction(txn)
        sig = str(resp.value)
        print(f"Sent. Signature: {sig}")
        print(f"Explorer: {EXPLORER.format(sig=sig)}")
        started = ledger.begin_settlement(
            TEST_CHANNEL_ID, tx_signature=sig)
        if not started["started"]:
            print(f"WARNING: tx {sig} SENT on devnet but ledger "
                  f"begin_settlement refused: {started}. The signature "
                  "is printed above — reconcile by hand; do NOT "
                  "re-send for this channel.")
            write_inflight(db_path, TEST_CHANNEL_ID, None, sig, "SUBMITTED")
            ledger.close()
            return 1
        write_inflight(db_path, TEST_CHANNEL_ID, started["batch_id"],
                       sig, "SUBMITTED")
        print(f"Phase 1 recorded: rows PENDING_SETTLEMENT, in-flight "
              f"batch {started['batch_id']} (SUBMITTED).")
        try:
            # confirm_transaction polls get_signature_statuses under
            # the hood, which does NOT parse tx bodies — v0-safe,
            # and it takes no max_supported_transaction_version.
            await client.confirm_transaction(
                resp.value, commitment=Confirmed,
                last_valid_block_height=blockhash_resp.value.last_valid_block_height)
            # Full-payload pulls DO need the version param: the
            # RPC defaults to legacy-only and raises
            # UnsupportedTransactionVersionMessage on a v0 tx
            # without it (this blew up the first Test 3 run).
            # Signature object, not a raw string; Confirmed
            # commitment; null-check + meta.err guard before any
            # row flips to PAID — resp.value is None if the node
            # hasn't indexed the tx yet at this commitment.
            tx = await client.get_transaction(
                Signature.from_string(sig), commitment=Confirmed,
                max_supported_transaction_version=0)
        except Exception as e:
            print(f"WARNING: tx {sig} SENT on devnet but confirmation / "
                  f"verification failed: {type(e).__name__}: {e}. Rows stay "
                  "PENDING_SETTLEMENT with the signature recorded — run "
                  "the reconciliation check, do NOT re-send.")
            return 1
        finally:
            await client.close()
        if not tx.value:
            print(f"WARNING: tx {sig} sent but not found on-chain at "
                  "Confirmed commitment (node hasn't indexed it yet). "
                  "Rows stay PENDING_SETTLEMENT — reconcile by hand.")
            ledger.close()
            return 1
        tx_err = tx.value.transaction.meta.err
        if tx_err is not None:
            print(f"WARNING: tx {sig} is on-chain but FAILED "
                  f"(meta.err={tx_err}). Rows stay PENDING_SETTLEMENT — "
                  "reconcile by hand; do NOT re-send blindly.")
            ledger.close()
            return 1
    except Exception as e:
        # Send itself failed (or the client died mid-flow): if a
        # signature exists, a tx IS on-chain and the rows + in-flight
        # file already hold it — reconcile, don't re-send.
        try:
            await client.close()
        except Exception:
            pass
        if sig is not None:
            print(f"WARNING: tx {sig} SENT on devnet but the flow failed "
                  f"afterwards: {type(e).__name__}: {e}. Rows are "
                  "PENDING_SETTLEMENT with the signature recorded — run "
                  "the reconciliation check, do NOT re-send.")
        else:
            print(f"ABORT: send failed before a signature existed: "
                  f"{type(e).__name__}: {e}. Ledger rows stay UNCLAIMED.")
        ledger.close()
        return 1

    # TWO-PHASE, phase 2: on-chain confirmed AND fetched clean —
    # flip the SAME batch to CONFIRMED. Any failure here is loud —
    # the money state is on-chain and the signature is already
    # recorded twice over (ledger + in-flight file).
    paid = ledger.mark_paid(TEST_CHANNEL_ID, sig)
    if not paid["paid"]:
        print(f"WARNING: tx {sig} CONFIRMED on devnet but ledger mark_paid "
              f"refused: {paid}. Reconcile by hand; signature above.")
        ledger.close()
        return 1
    write_inflight(db_path, TEST_CHANNEL_ID, paid["batch_id"], sig, "PAID")
    agg = ledger.lookup(TEST_CHANNEL_ID)
    escrow_after = ledger.total_reserved()
    ledger.close()
    print()
    print("TEST 3 COMPLETE — devnet settlement confirmed:")
    print(f"  signature: {sig}")
    print(f"  explorer:  {EXPLORER.format(sig=sig)}")
    print(f"  amount:    {BATCH_LAMPORTS} lamports (0.005 SOL)")
    print(f"  ledger:    rows PAID, batch {paid['batch_id']}, "
          f"live escrow now {escrow_after} lamports")
    print(f"  temp DB:   {db_path} (kept for the record)")
    print(f"  payer key: {PAYER_KEY_FILE} (devnet-only throwaway, 0600 —")
    print("               delete it when Test 3 work is done).")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Test 3 — Solana devnet settlement harness (devnet only)")
    parser.add_argument("--simulate", action="store_true",
                        help="Build + sign + simulate the 5,000,000-lamport "
                             "transfer only. No funding, no tx sent.")
    parser.add_argument("--new-payer", action="store_true",
                        help="Force a fresh devnet payer keypair instead of "
                             "reloading .tmp/devnet-payer.json (fund the new "
                             "pubkey).")
    parser.add_argument("--ignore-inflight", action="store_true",
                        help="Proceed even if a previous SUBMITTED in-flight "
                             "settlement is on record (only after hand "
                             "reconciliation).")
    args = parser.parse_args()
    ok, network = check_network_gate()
    if not ok:
        return fail(f"SOLANA_NETWORK={network!r} — Test 3 runs on devnet "
                    "only. Unset it or set it to 'devnet'. Nothing sent.")
    if args.simulate:
        return asyncio.run(simulate_batch())
    return asyncio.run(run_interactive(new_payer=args.new_payer,
                                       ignore_inflight=args.ignore_inflight))


if __name__ == "__main__":
    sys.exit(main())
