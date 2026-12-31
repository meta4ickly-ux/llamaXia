#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Test 4 — Pay-enabled devnet settlement proving run (llamaXia, Dec 6 2026).

WHAT THIS IS: the proving run for the founder's Dec 6, 2026 written go
to enable Pay — devnet first, $0 real money. It settles ONE simulated
channel's accrued rewards on Solana DEVNET ONLY and records the result
in a fresh temp SQLite rewards ledger, using the NOW-ENABLED path:
rail send -> tx_signature -> attempt_settlement(pay_enabled=True,
tx_signature=...) -> rows PAID. This is the first settlement run
after the Core v1 pay-guard was lifted (PAY_ENABLED=True in
alchemist-judge-agent.py, spec v1.4).

WHAT IT IS NOT: it does not touch production code, the bridge's
pay_comment() (which stays PAY_DISABLED — legacy scaffold, not the
live path), mainnet, or any real SOL. Devnet SOL is $0 test money.
Nothing here reads a production payer key (SOLANA_PAYER_KEYPAIR is
never read) or any mainnet flag.

DIFFERENCE FROM TEST 3 (Nov 28): Test 3 proved ledger -> rail ->
on-chain settlement while pay was DISABLED, using begin_settlement
+ mark_paid directly. Test 4 proves the ENABLED path: the batch
includes ONE REAL Judge approval (process_one on a genuine comment,
APPROVE_JUDGE_ONLY) plus 499 synthetic approvals, and settles via
attempt_settlement(pay_enabled=True, tx_signature=...). The channel
wallet is a fresh devnet keypair bound MANUAL_TEST (Test 3 settled
TO the treasury because the claim portal was not built; Test 4
settles to the channel's own bound wallet — the faithful end to end).

PAYER KEY PERSISTENCE (Test 3 pattern): the devnet payer is persisted
to .tmp/devnet-payer.json (0600) BEFORE any funding tap, and reloaded
on restart unless --new-payer is passed. The Nov 28 payer file is
GONE (empty .tmp/ on Dec 6 — the old keypair and its ~2.495 stranded
devnet SOL are unrecoverable), so Test 4 creates a fresh payer.
DEVNET-ONLY throwaway key, test money only, NEVER a mainnet key.
The file is gitignored (.tmp/). The secret is never printed or
logged, only the pubkey. The recipient (channel wallet) keypair is
persisted the same way to .tmp/test4-recipient.json (0600) so the
settled test funds stay auditable instead of stranded in a
discarded key.

BATCH MATH (same as Test 3):
  500 APPROVEs x 10,000 lamports/APPROVE = 5,000,000 lamports
  = 0.005 SOL — exactly the settlement_batches CHECK threshold
  (total_lamports >= 5000000) and ~5.6x the ~890,880-lamport
  rent-exempt minimum. Per-tip amount is the Phase 1 number:
  0.00001 SOL. Daily cap 1 SOL, wallet floor 0.1 SOL — unchanged.

FUNDING: the public devnet RPC airdrop is CLOSED (410, verified
Dec 6, 2026). This script tries requestAirdrop once; when it fails,
it prints the payer pubkey and stops — the founder taps
faucet.solana.com (GitHub sign-in) with 1-2 devnet SOL to that
pubkey, then re-runs. The SAME payer is reloaded, so no new tap is
needed on retry. Faucet limit ~2 requests per 8 hours.

MODES:
  --simulate   Build + sign + simulate the 5,000,000-lamport transfer
               on devnet. No funding, no tx sent, $0.
  (no flag)    Full run: seed ledger (1 real Judge approval + 499),
               create/load payer, try airdrop, balance gate, send on
               devnet, confirm, verify, settle via attempt_settlement
               (pay_enabled=True) and flip the rows to PAID.

FAILURE RULE: on any failure before the send, ledger rows stay
UNCLAIMED and no tx is attempted. On a send that confirms but a
ledger write that fails afterwards, the signature is printed loudly
and mirrored to .tmp/test4-inflight.json — money state is on-chain,
the ledger must never silently disagree with it.

GATES (hard refusals, exit non-zero, nothing sent):
  - SOLANA_NETWORK set to anything but "devnet" (unset = devnet).
  - SOLANA_MAINNET_CONFIRMED set to anything (refused outright —
    this script never touches mainnet, and the flag must not be
    present in its environment).
  - Payer balance after funding < 5,000,000 + 10,000 lamports fee
    buffer (covers the 5,000-lamport fee with room).
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from rewards_ledger import RewardsLedger  # noqa: E402
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent",
    os.path.join(BASE_DIR, "alchemist-judge-agent.py"))
judge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge)

DEVNET_RPC = "https://api.devnet.solana.com"
TREASURY_ADDRESS = "AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY"
LAMPORTS_PER_SOL = 1_000_000_000
REWARD_LAMPORTS = 10_000            # 0.00001 SOL per APPROVE (Phase 1, locked)
BATCH_APPROVES = 500                # 500 x 10,000 = 5,000,000 lamports
BATCH_LAMPORTS = BATCH_APPROVES * REWARD_LAMPORTS   # 5,000,000 = 0.005 SOL
FEE_BUFFER_LAMPORTS = 10_000        # covers the ~5,000-lamport fee with room
RENT_EXEMPT_MIN_LAMPORTS = 890_880  # Solana rent-exempt minimum
TEST_CHANNEL_ID = "UCPAYDEVNET0001"  # simulated channel id, Test 4 only
REAL_COMMENT = ("This breakdown actually helped me get it, thank you",
                "pay4-real-fan")

EXPLORER = "https://explorer.solana.com/tx/{sig}?cluster=devnet"

# Devnet-only throwaway state (gitignored .tmp/, 0600 files).
# NEVER a mainnet key. Delete when Test 4 work is done.
PAYER_KEY_FILE = os.path.join(BASE_DIR, ".tmp", "devnet-payer.json")
RECIPIENT_KEY_FILE = os.path.join(BASE_DIR, ".tmp", "test4-recipient.json")
INFLIGHT_FILE = os.path.join(BASE_DIR, ".tmp", "test4-inflight.json")


def load_or_create_keypair(path, label):
    """Devnet throwaway keypair, persisted (0600) before any funding tap.

    Same pattern as Test 3's payer: save the 64-byte secret (standard
    Solana CLI keypair format) first, reload on restart. The secret
    is never printed or logged; only the pubkey is."""
    from solders.keypair import Keypair

    if os.path.exists(path):
        try:
            secret = bytes(json.loads(open(path).read()))
            if len(secret) != 64:
                raise ValueError(f"expected 64 bytes, got {len(secret)}")
            kp = Keypair.from_bytes(secret)
            print(f"Reused saved devnet {label} {kp.pubkey()} from {path}.")
            return kp
        except Exception as e:
            print(f"WARNING: saved {label} file unreadable ({e}); "
                  "generating a fresh keypair.")
    kp = Keypair()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(list(bytes(kp))))
    os.chmod(path, 0o600)
    print(f"Saved new devnet {label} to {path} (0600, devnet-only "
          "throwaway — delete when Test 4 work is done).")
    return kp


def write_inflight(db_path, channel_id, batch_id, sig, status):
    """Mirror the in-flight settlement to disk (0600) so a crash
    between send and settlement is recoverable: the signature,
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

    A SUBMITTED record means a tx was sent but settlement was never
    recorded — re-sending would risk a double-spend. Reconcile the
    printed signature first, then re-run with --ignore-inflight.
    A PAID record is resolved: note it and clear it."""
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
    print("  A tx was sent but settlement was never recorded.")
    print("  Reconcile it first (verify the signature on devnet, then")
    print("  attempt_settlement on the recorded DB), then re-run with")
    print("  --ignore-inflight.")
    print("=" * 70)
    if ignore_inflight:
        print("Proceeding anyway (--ignore-inflight).")
        return True
    return False


def fail(msg):
    print(f"ABORT: {msg}", file=sys.stderr)
    return 1


def check_gates():
    """Devnet only. Mainnet flag present = refuse outright."""
    network = os.environ.get("SOLANA_NETWORK", "devnet").lower()
    if network != "devnet":
        return False, f"SOLANA_NETWORK={network!r} — Test 4 runs on devnet only."
    if os.environ.get("SOLANA_MAINNET_CONFIRMED"):
        return False, ("SOLANA_MAINNET_CONFIRMED is set — Test 4 never "
                       "touches mainnet. Unset it. Nothing sent.")
    return True, network


def seed_ledger(recipient_pubkey):
    """Fresh temp SQLite DB, 1 REAL Judge approval + 499 synthetic,
    MANUAL_TEST binding to the channel wallet (the recipient).

    The real approval runs the actual Judge chain (process_one) on a
    genuine comment and accrues its decision; the other 499 fill the
    batch to the 5,000,000-lamport claim threshold at the Phase 1
    rate. One Judge log line is appended by the real approval —
    that is the chain's normal behaviour, not a side effect to hide."""
    tmp = tempfile.NamedTemporaryFile(prefix="test4-ledger-", suffix=".db",
                                      delete=False)
    tmp.close()
    ledger = RewardsLedger(tmp.name)
    text, author = REAL_COMMENT
    rec = judge.process_one(text, author, 2, 0)
    if rec["verdict"] != "APPROVE_JUDGE_ONLY":
        ledger.close()
        raise RuntimeError(f"real Judge approval failed: {rec}")
    res = ledger.accrue(
        TEST_CHANNEL_ID,
        decision_id="pay4-real-001",
        amount_lamports=REWARD_LAMPORTS,
        is_creator=True,
        video_id="pay4-video",
        comment_id="pay4-real-comment-001",
    )
    if not res["accrued"]:
        ledger.close()
        raise RuntimeError(f"real approval accrual failed: {res}")
    for i in range(1, BATCH_APPROVES):
        res = ledger.accrue(
            TEST_CHANNEL_ID,
            decision_id=f"pay4-decision-{i:03d}",
            amount_lamports=REWARD_LAMPORTS,
            is_creator=True,
            video_id="pay4-video",
            comment_id=f"pay4-comment-{i:03d}",
        )
        if not res["accrued"]:
            ledger.close()
            raise RuntimeError(f"seed failed at row {i}: {res}")
    link = ledger.link_wallet(TEST_CHANNEL_ID, str(recipient_pubkey),
                              "MANUAL_TEST")
    if not link["linked"]:
        ledger.close()
        raise RuntimeError(f"wallet binding failed: {link}")
    agg = ledger.lookup(TEST_CHANNEL_ID)
    assert agg["balance_lamports"] == BATCH_LAMPORTS, agg
    assert agg["claimable"] is True, agg
    print(f"Ledger seeded: 1 REAL Judge approval + 499 synthetic = "
          f"{BATCH_APPROVES} APPROVEs x {REWARD_LAMPORTS} lamports = "
          f"{BATCH_LAMPORTS} lamports (0.005 SOL), channel "
          f"{TEST_CHANNEL_ID}, MANUAL_TEST binding -> channel wallet "
          f"{recipient_pubkey}, temp DB {tmp.name}")
    print(f"Real approval: {author}: {text[:60]!r} -> "
          f"{rec['verdict']} ({rec['reason']}), pay={rec['pay']}")
    return ledger, tmp.name


async def build_transfer(payer, to_address, lamports):
    """Build + sign the transfer. Returns (client, signed txn, blockhash)."""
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


async def simulate_batch(recipient_pubkey):
    """--simulate mode: 5,000,000-lamport transfer, build + sign +
    simulate only. No funding, no tx sent."""
    from solders.keypair import Keypair

    payer = Keypair()  # in memory only, never funded, never written to disk
    print(f"Simulate payer (ephemeral, in-memory only): {payer.pubkey()}")
    print(f"Simulating {BATCH_LAMPORTS} lamports (0.005 SOL) -> "
          f"channel wallet {recipient_pubkey}")
    client, txn, _ = await build_transfer(payer, str(recipient_pubkey),
                                          BATCH_LAMPORTS)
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
        "recipient": str(recipient_pubkey),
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


async def run_full(new_payer=False, ignore_inflight=False):
    """Full Test 4 run. Tries the airdrop; stops cleanly for the
    founder's faucet tap when the public faucet refuses (expected)."""
    from solana.rpc.async_api import AsyncClient
    from solders.signature import Signature
    from solana.rpc.commitment import Confirmed

    ok, gate = check_gates()
    if not ok:
        return fail(gate + " Nothing sent.")
    if not check_inflight_startup(ignore_inflight):
        return fail("in-flight settlement unresolved (see above). "
                    "Nothing sent, no new ledger seeded.")
    recipient = load_or_create_keypair(RECIPIENT_KEY_FILE, "recipient")
    ledger, db_path = seed_ledger(recipient.pubkey())
    payer = load_or_create_keypair(PAYER_KEY_FILE, "payer")

    # Funding: try the public RPC airdrop once. It is closed (410,
    # verified Dec 6, 2026) — when it fails, stop here with the
    # exact faucet instructions. Rows stay UNCLAIMED, nothing sent.
    print()
    print("Funding check — trying the public devnet RPC airdrop once...")
    async with AsyncClient(DEVNET_RPC) as client:
        try:
            r = await client.request_airdrop(payer.pubkey(), LAMPORTS_PER_SOL)
            print(f"Airdrop accepted (unexpected — public faucet was "
                  f"closed): {r.value}")
            await client.confirm_transaction(r.value)
        except Exception as e:
            print(f"Airdrop refused ({type(e).__name__}) — public devnet "
                  "faucet is closed, as expected.")
        bal = await client.get_balance(payer.pubkey())
        treasury_bal = await client.get_balance(
            __import__("solders.pubkey", fromlist=["Pubkey"]).Pubkey.from_string(TREASURY_ADDRESS))
    balance = bal.value
    needed = BATCH_LAMPORTS + FEE_BUFFER_LAMPORTS
    print(f"Payer balance: {balance} lamports "
          f"({balance / LAMPORTS_PER_SOL} SOL); need >= {needed} lamports.")
    print(f"Treasury {TREASURY_ADDRESS} devnet balance: "
          f"{treasury_bal.value} lamports "
          f"({treasury_bal.value / LAMPORTS_PER_SOL} SOL) — Test 3 funds, "
          "no key on record, not spendable from here.")
    if balance < needed:
        ledger.close()
        print()
        print("=" * 70)
        print("FUNDING NEEDED — founder's tap (2 minutes, browser):")
        print(f"  Payer pubkey (devnet): {payer.pubkey()}")
        print("  Go to https://faucet.solana.com (GitHub sign-in), request")
        print("  1-2 devnet SOL to the pubkey above. (Faucet limit ~2 requests")
        print("  per 8 hours — fund once, this run uses it.)")
        print("  Then re-run this script — the SAME payer is reloaded from")
        print("  .tmp/devnet-payer.json, and the seeded ledger is at:")
        print(f"  {db_path}")
        print("  (Re-running re-seeds a fresh ledger; the old temp DB stays")
        print("  on disk for the record.)")
        print("=" * 70)
        return fail(
            f"payer balance {balance} lamports is below the {needed} "
            "lamports needed (5,000,000 batch + 10,000 fee buffer). "
            "No tx attempted, ledger rows stay UNCLAIMED.")

    # Build + simulate the funded tx first; abort on any error.
    client, txn, blockhash_resp = await build_transfer(
        payer, str(recipient.pubkey()), BATCH_LAMPORTS)
    sig = None  # set the moment send returns; the except below
    # must know whether a tx is already on-chain.
    try:
        sim = await client.simulate_transaction(txn)
        if sim.value.err:
            return fail(f"funded simulation returned error: {sim.value.err}. "
                        "No tx sent, ledger rows stay UNCLAIMED.")
        print("Funded simulation clean — sending...")

        resp = await client.send_transaction(txn)
        sig = str(resp.value)
        print(f"Sent. Signature: {sig}")
        print(f"Explorer: {EXPLORER.format(sig=sig)}")
        # Mirror the in-flight signature to disk BEFORE confirmation,
        # so a crash from here on is recoverable without re-sending.
        write_inflight(db_path, TEST_CHANNEL_ID, None, sig, "SUBMITTED")
        try:
            await client.confirm_transaction(
                resp.value, commitment=Confirmed,
                last_valid_block_height=blockhash_resp.value.last_valid_block_height)
            tx = await client.get_transaction(
                Signature.from_string(sig), commitment=Confirmed,
                max_supported_transaction_version=0)
        except Exception as e:
            print(f"WARNING: tx {sig} SENT on devnet but confirmation / "
                  f"verification failed: {type(e).__name__}: {e}. Rows stay "
                  "UNCLAIMED with the signature mirrored in "
                  f"{INFLIGHT_FILE} — run the reconciliation check, do "
                  "NOT re-send.")
            return 1
        finally:
            await client.close()
        if not tx.value:
            print(f"WARNING: tx {sig} sent but not found on-chain at "
                  "Confirmed commitment (node hasn't indexed it yet). "
                  "Rows stay UNCLAIMED — reconcile by hand.")
            ledger.close()
            return 1
        tx_err = tx.value.transaction.meta.err
        if tx_err is not None:
            print(f"WARNING: tx {sig} is on-chain but FAILED "
                  f"(meta.err={tx_err}). Rows stay UNCLAIMED — "
                  "reconcile by hand; do NOT re-send blindly.")
            ledger.close()
            return 1
        slot = tx.value.slot
    except Exception as e:
        try:
            await client.close()
        except Exception:
            pass
        if sig is not None:
            print(f"WARNING: tx {sig} SENT on devnet but the flow failed "
                  f"afterwards: {type(e).__name__}: {e}. The signature is "
                  f"mirrored in {INFLIGHT_FILE} — run the reconciliation "
                  "check, do NOT re-send.")
        else:
            print(f"ABORT: send failed before a signature existed: "
                  f"{type(e).__name__}: {e}. Ledger rows stay UNCLAIMED.")
        ledger.close()
        return 1

    # On-chain confirmed AND fetched clean — settle via the ENABLED
    # path: attempt_settlement(pay_enabled=True, tx_signature=sig).
    # This is the call the disabled path refused (Test 1 proved the
    # refusal: SIMULATED_BLOCKED, $0 moved). Any failure here is loud
    # — the money state is on-chain and the signature is already
    # recorded twice over (in-flight file + printed above).
    settled = ledger.attempt_settlement(
        TEST_CHANNEL_ID, pay_enabled=True, tx_signature=sig)
    if not settled.get("attempted") or settled.get("blocked"):
        print(f"WARNING: tx {sig} CONFIRMED on devnet but ledger "
              f"attempt_settlement refused: {settled}. Reconcile by hand; "
              "signature above.")
        ledger.close()
        return 1
    batch_id = settled.get("batch_id")
    write_inflight(db_path, TEST_CHANNEL_ID, batch_id, sig, "PAID")
    agg = ledger.lookup(TEST_CHANNEL_ID)
    escrow_after = ledger.total_reserved()
    ledger.close()
    print()
    print("TEST 4 COMPLETE — pay-enabled devnet settlement confirmed:")
    print(f"  signature: {sig}")
    print(f"  explorer:  {EXPLORER.format(sig=sig)}")
    print(f"  slot:      {slot}")
    print(f"  amount:    {BATCH_LAMPORTS} lamports (0.005 SOL)")
    print(f"  ledger:    rows PAID, batch {batch_id}, "
          f"live escrow now {escrow_after} lamports")
    print(f"  temp DB:   {db_path} (kept for the record)")
    print(f"  payer key: {PAYER_KEY_FILE} (devnet-only throwaway, 0600 —")
    print("               delete it when Test 4 work is done).")
    print(f"  recipient: {RECIPIENT_KEY_FILE} (devnet-only throwaway, 0600).")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Test 4 — pay-enabled devnet settlement proving run "
                    "(devnet only, $0 real)")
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
    ok, gate = check_gates()
    if not ok:
        return fail(gate + " Nothing sent.")
    if args.simulate:
        recipient = load_or_create_keypair(RECIPIENT_KEY_FILE, "recipient")
        return asyncio.run(simulate_batch(recipient.pubkey()))
    return asyncio.run(run_full(new_payer=args.new_payer,
                                ignore_inflight=args.ignore_inflight))


if __name__ == "__main__":
    sys.exit(main())
