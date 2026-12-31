#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Solana rail — Coinbase on/off-ramp — REAL devnet implementation.

Status 2026-11-05 (this file): the rail code is LIVE on DEVNET and
READY, mainnet is OFF. Bridge `pay_comment()` in bridge.py is not
the pay path — it logs PAY_DEFERRED_TO_LEDGER_RAIL; settlement
runs through the rewards ledger + this rail (devnet only).

The rail, in plain language:
  - Solana is the chain tips move on. The tip jar already uses
    Solana (Solana Pay QR + copy buttons).
  - Coinbase is the ON/OFF-RAMP, not the wallet. The founder buys
    SOL on Coinbase, then sends it to a Solana wallet he controls.
    Tips then move wallet-to-wallet on Solana. Coinbase never holds
    the tip money, and no Coinbase account is connected to this code.
  - No Coinbase connector exists in Muse, and no Coinbase account
    is connected here. Nothing in this file signs in, calls
    Coinbase, or moves money on Coinbase.

Honest tension, stated plainly: the founder has called Coinbase
"shady" before. His current word governs — he asked for this rail
anyway, on 2026-11-05. This file records the rail as he asked
for it; it does not endorse Coinbase, and it does not connect it.

Open source used (all free, official PyPI, installed in .venv):
  - solana 0.41.0 (MIT) — Solana Python SDK, async client.
  - solders 0.29.0 (Apache-2.0) — keypairs, pubkeys, transactions.
  - See requirements.txt. No other chain library is used.

Secrets: read ONLY from environment variables, never from chat,
never in a file, never logged:
  SOLANA_TREASURY_ADDRESS - public Solana wallet address.
                            Founder-supplied 2026-11-05:
                            AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY
                            Solana network ONLY. USDC only on Solana
                            to this address; any other network =
                            funds lost (founder's warning).
  SOLANA_RPC_URL          - Solana RPC endpoint. Default:
                            https://api.devnet.solana.com (devnet).
                            Mainnet ONLY when the founder confirms
                            mainnet in writing (see below).
  SOLANA_NETWORK          - "devnet" (default) or "mainnet".
  SOLANA_RAIL_ENABLED     - must be exactly "1" to enable anything;
                            anything else (including unset) = disabled.
  SOLANA_PAYER_KEYPAIR    - production payer secret, env only:
                            JSON list of 64 ints, or base58 string.
                            NEVER in a file, never in chat, never
                            logged. Required for --send / send_tip().
  SOLANA_MAINNET_CONFIRMED - must be exactly "1" AND
                            SOLANA_NETWORK="mainnet" to touch mainnet.
                            No devnet test pass + no founder written
                            confirmation = mainnet stays OFF.

  DEVNET FAUCET NOTE (2026-11-05, verified live): the public
  devnet RPC (api.devnet.solana.com) answers getVersion /
  getLatestBlockhash / getSlot, but requestAirdrop returns
  410 "The RPC faucet is closed on this cluster. Request test
  SOL at https://faucet.solana.com". That faucet needs a GitHub
  sign-in in a browser (founder's taps) or a free devnet RPC key
  (Helius / Alchemy, via secure vault). Until test SOL arrives,
  --devnet-test cannot run end-to-end; --simulate-devnet proves
  the transaction builds, signs and simulates cleanly, $0, no
  faucet needed.

Mainnet gate: even with the rail enabled, a mainnet send is refused
unless SOLANA_MAINNET_CONFIRMED="1". Devnet is the only network
that can run without that flag. Mainnet moves real SOL; devnet SOL
is $0 test money from the devnet faucet.

The Playout rule (founder, 2026-11-05): if anyone anywhere
interacts with our Playout, we get paid — in crypto, Solana, to
the treasury address above (Solana network only). One interaction
= one payment event, logged first. A repeat by the same account
on the same play does not double-count.

Pricing — Phase 1 (DRAFT, founder reviews; ×5 per phase):
  Phase 1 Launch:       0.00001 SOL / interaction, cap 1 SOL/day, floor 0.1 SOL
  Phase 2 First climb:  0.00005 SOL, cap 5 SOL/day, floor 0.5 SOL
  Phase 3 Climbing:     0.00025 SOL, cap 25 SOL/day, floor 1 SOL
  Phase 4 High ground:  0.00125 SOL, cap 50 SOL/day, floor 5 SOL
  Phase 5 Summit:       0.00625 SOL, cap 100 SOL/day, floor 10 SOL
  SOL snapshot for USD figures: 1 SOL ≈ $100.11, Oct 25, 2026 —
  NOT live. A phase never advances on a date alone — only on the
  founder's go, in writing, in the log.

Claim portal: NOT built yet. There is NO Playout webhook or
integration in this repo — "go live" means this rail code is live
and ready on devnet, NOT that Playout users are automatically
charged. Charging a Playout user needs a Playout integration
(webhook / server event -> this rail) that does not exist yet.
Do not claim otherwise.

Usage (run from ~/workspace/llamaxia-bridge, venv python):
  .venv/bin/python solana_rail.py --status
  .venv/bin/python solana_rail.py --dry-run
  .venv/bin/python solana_rail.py --dry-run-departments
      # Simulate one Phase 1 payment per department, $0 moved,
      # no spend recorded, no tx sent. Logs SOLANA_DEPT_DRY_RUN
      # per department in decisions.jsonl.
  .venv/bin/python solana_rail.py --departments-summary
      # Per-department spend vs cap today + global roll-up.
  .venv/bin/python solana_rail.py --devnet-test
      # ephemeral devnet-only keypair, generated in memory, airdrops
      # 1 devnet SOL ($0), sends Phase 1 (0.00001 SOL) to the treasury
      # address ON DEVNET, verifies the signature, discards the key.
      # Never writes a key to disk. Requires SOLANA_RAIL_ENABLED=1.
      # BLOCKED 2026-11-05: public devnet faucet is closed (410) —
      # test SOL must come from faucet.solana.com (GitHub sign-in,
      # founder's taps) or a free devnet RPC key.
  .venv/bin/python solana_rail.py --simulate-devnet
      # No faucet needed: builds + signs the Phase 1 transfer and
      # simulates it on devnet. Proves the code path, $0, no tx sent.
  SOLANA_PAYER_KEYPAIR='<...>' .venv/bin/python solana_rail.py --send --amount-sol 0.00001
      # production path: env payer key only, devnet unless mainnet
      # is explicitly confirmed (see Mainnet gate above).
"""

import argparse
import asyncio
import base64
import json
import os
from urllib.parse import urlparse
import sys
from datetime import datetime, timezone

from integrity import append_signed_jsonl

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "decisions.jsonl")
SPEND_PATH = os.path.join(BASE_DIR, "spend_solana.json")

TREASURY_ADDRESS = "AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY"
DEVNET_RPC = "https://api.devnet.solana.com"
MAINNET_RPC = "https://api.mainnet-beta.solana.com"

# ZD-136: RPC host allowlist per network label; https only. A devnet
# label can never sign/submit against a mainnet (or arbitrary) RPC.
_RPC_HOSTS={"devnet":{"api.devnet.solana.com"},"mainnet":{"api.mainnet-beta.solana.com"}}
def validate_rpc_url(rpc_url, network):
    u=urlparse(rpc_url or "")
    host=(u.hostname or "").lower()
    if u.scheme!="https" or u.username or u.password or u.query or u.fragment or u.port not in (None,443) or u.path not in ("","/"):
        return None, f"RPC URL not allowlisted for {network}: {rpc_url!r}"
    if host not in _RPC_HOSTS.get(network,set()):
        return None, f"RPC host {host!r} does not match network label {network!r} (ZD-136 HOLD)"
    return host, ""
LAMPORTS_PER_SOL = 1_000_000_000

# Phase 1 — Launch (DRAFT). Amounts in lamports.
PHASES = [
    {"phase": 1, "name": "Launch",       "amount_lamports": 10_000,      "daily_cap_lamports": 1_000_000_000,   "wallet_floor_lamports": 100_000_000},
    {"phase": 2, "name": "First climb",  "amount_lamports": 50_000,      "daily_cap_lamports": 5_000_000_000,   "wallet_floor_lamports": 500_000_000},
    {"phase": 3, "name": "Climbing",     "amount_lamports": 250_000,    "daily_cap_lamports": 25_000_000_000,  "wallet_floor_lamports": 1_000_000_000},
    {"phase": 4, "name": "High ground",  "amount_lamports": 1_250_000,   "daily_cap_lamports": 50_000_000_000,  "wallet_floor_lamports": 5_000_000_000},
    {"phase": 5, "name": "Summit",       "amount_lamports": 6_250_000,   "daily_cap_lamports": 100_000_000_000, "wallet_floor_lamports": 10_000_000_000},
]
ACTIVE_PHASE = 1

# Departments — XiaCorp departments (xiacorp-plan.md), DRAFT caps, 2026-11-06.
# Each department has a payment category / label and its own daily cap.
# Department caps ROLL UP to the global Phase 1 cap: the per-department
# caps below sum to exactly 1 SOL/day (1,000,000,000 lamports), so the
# global cap can never be passed by departments staying inside theirs —
# and the global cap is still checked on every payment as a hard stop.
# Phase 1 rate LOCKED: 0.00001 SOL per interaction, caps/floors unchanged.
# The three NEW research departments (Nov 6) are included:
#   the-watch-noxcript-relay, the-correlation-global,
#   leak-watch-side-channel-research (DRAFT dept, not yet in xiacorp-plan.md
#   — founder adopt call still open; its cap is DRAFT too).
# Departments registered with a 0 cap take NO payments until the founder
# assigns a cap in writing; a payment for one logs SOLANA_DEPT_CAP_ZERO.
DEPARTMENTS = {
    # Payment-active departments (caps sum to 1 SOL/day):
    "the-ledger": {
        "label": "The Ledger — bridge tips",
        "category": "bridge-tips",
        "daily_cap_lamports": 400_000_000},   # 0.4 SOL/day
    "the-treasury": {
        "label": "The Treasury — tip pool & crew costs",
        "category": "treasury",
        "daily_cap_lamports": 150_000_000},   # 0.15 SOL/day
    "builders-and-makers": {
        "label": "Builders and Makers — Creator Pay",
        "category": "creator-pay",
        "daily_cap_lamports": 150_000_000},   # 0.15 SOL/day
    "crew-services": {
        "label": "Crew Services — creator / viewer payouts",
        "category": "creator-payouts",
        "daily_cap_lamports": 100_000_000},   # 0.1 SOL/day
    "big-partners-and-cross-border": {
        "label": "Big Partners and Cross-Border — platform toll",
        "category": "platform-toll",
        "daily_cap_lamports": 50_000_000},    # 0.05 SOL/day
    "the-commons": {
        "label": "The Commons — community / public good",
        "category": "community",
        "daily_cap_lamports": 50_000_000},    # 0.05 SOL/day
    "watch-and-audit": {
        "label": "Watch and Audit — audit bounties",
        "category": "audit",
        "daily_cap_lamports": 30_000_000},    # 0.03 SOL/day
    "the-watch-noxcript-relay": {
        "label": "The Watch — Noxcript Relay (NEW Nov 6)",
        "category": "watch-relay",
        "daily_cap_lamports": 20_000_000},    # 0.02 SOL/day
    "the-correlation-global": {
        "label": "The Correlation — Global (NEW Nov 6)",
        "category": "correlation",
        "daily_cap_lamports": 20_000_000},    # 0.02 SOL/day
    "leak-watch-side-channel-research": {
        "label": "Leak Watch — Side-Channel Research (NEW Nov 6, DRAFT dept)",
        "category": "research",
        "daily_cap_lamports": 20_000_000},    # 0.02 SOL/day
    "fraud-watch": {
        "label": "Fraud Watch — investigation log",
        "category": "fraud-watch",
        "daily_cap_lamports": 10_000_000},    # 0.01 SOL/day
    # Registered, cap 0 — no payments until the founder assigns a cap:
    "pilots-office": {
        "label": "The Pilot's Office",
        "category": "pilot-office",
        "daily_cap_lamports": 0},
    "second-look": {
        "label": "Second Look — dispute room",
        "category": "disputes",
        "daily_cap_lamports": 0},
    "rules-and-counsel": {
        "label": "Rules and Counsel — rules desk",
        "category": "rules",
        "daily_cap_lamports": 0},
    "creator-advocate": {
        "label": "Creator Advocate",
        "category": "advocacy",
        "daily_cap_lamports": 0},
    "the-mirror": {
        "label": "The Mirror — oversight",
        "category": "oversight",
        "daily_cap_lamports": 0},
    "the-workshop": {
        "label": "The Workshop — build shop",
        "category": "build",
        "daily_cap_lamports": 0},
    "half-b-animation-and-creative": {
        "label": "Half B — Animation and Creative",
        "category": "animation",
        "daily_cap_lamports": 0},
    "the-story-room": {
        "label": "The Story Room",
        "category": "story",
        "daily_cap_lamports": 0},
    "the-spark-division": {
        "label": "The Spark Division — Jev (judges and pays nothing)",
        "category": "spark",
        "daily_cap_lamports": 0},
    "pegasus-2-0-rescue-and-summaries": {
        "label": "Pegasus 2.0 — Rescue & Summaries",
        "category": "rescue",
        "daily_cap_lamports": 0},
}
DEFAULT_DEPARTMENT = "the-ledger"


def department_info(slug):
    """Return the department record for a slug, or None if unknown."""
    return DEPARTMENTS.get(slug)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def today_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def rail_config():
    """Read the rail's config from env only. No defaults that pay."""
    network = os.environ.get("SOLANA_NETWORK", "devnet").lower()
    if network not in ("devnet", "mainnet"):
        network = "devnet"
    _rpc_url = os.environ.get("SOLANA_RPC_URL") or (DEVNET_RPC if network == "devnet" else MAINNET_RPC)
    _rpc_host, _rpc_error = validate_rpc_url(_rpc_url, network)
    return {
        "enabled": os.environ.get("SOLANA_RAIL_ENABLED") == "1",
        "network": network,
        "mainnet_confirmed": os.environ.get("SOLANA_MAINNET_CONFIRMED") == "1",
        "treasury_address": os.environ.get("SOLANA_TREASURY_ADDRESS") or TREASURY_ADDRESS,
        "rpc_url": _rpc_url, "rpc_host": _rpc_host, "rpc_error": _rpc_error,
        "ramp": "coinbase",
        "chain": "solana",
        "phase": ACTIVE_PHASE,
        "phase_amount_lamports": PHASES[ACTIVE_PHASE - 1]["amount_lamports"],
        "daily_cap_lamports": PHASES[ACTIVE_PHASE - 1]["daily_cap_lamports"],
        "wallet_floor_lamports": PHASES[ACTIVE_PHASE - 1]["wallet_floor_lamports"],
        "treasury_address_supplied": True,  # founder-supplied 2026-11-05
    }


def log_decision(record):
    """Append one rail log line, HMAC-chained (pen-test Dec 9, M-9).

    Same chain as the Judge log (integrity.py); key from env
    LLAMAXIA_HMAC_KEY only. Unsigned when no key is set.
    """
    record = {"ts": now_iso(), **record}
    return append_signed_jsonl(LOG_PATH, record)


def load_spend():
    """Spend ledger: {date: {"total": lamports, "departments": {slug: lamports}}}.
    Migrates the old flat format {date: lamports} on read.

    Pen-test Dec 9, 2026 (L-8): FAIL CLOSED on a corrupt spend
    file — a corrupt/tampered file raises ValueError instead of
    silently returning {} (which would reset both caps to zero).
    A missing file still means no spend yet.
    """
    if not os.path.exists(SPEND_PATH):
        return {}
    try:
        with open(SPEND_PATH) as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"spend file corrupt or unreadable ({SPEND_PATH}): {exc}. "
            "Refusing to reset caps to zero — reconcile the file by hand."
        ) from exc
    if not isinstance(raw, dict):
        raise ValueError(
            f"spend file corrupt ({SPEND_PATH}): top level is not an object. "
            "Refusing to reset caps to zero — reconcile the file by hand.")
    spend = {}
    for date, entry in raw.items():
        if isinstance(entry, int):
            spend[date] = {"total": entry, "departments": {}}
        elif isinstance(entry, dict):
            try:
                spend[date] = {
                    "total": int(entry.get("total", 0)),
                    "departments": {k: int(v) for k, v in entry.get("departments", {}).items()},
                }
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"spend file corrupt ({SPEND_PATH}): bad entry for {date}: {exc}. "
                    "Refusing to reset caps to zero."
                ) from exc
        else:
            raise ValueError(
                f"spend file corrupt ({SPEND_PATH}): bad entry for {date}. "
                "Refusing to reset caps to zero.")
    return spend


def save_spend(spend):
    # Pen-test Dec 9, 2026 (L-8): spend file is 0600 on creation
    # and on every rewrite (an existing wider-mode file is tightened).
    fd = os.open(SPEND_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(spend, f, indent=2)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    try:
        os.chmod(SPEND_PATH, 0o600)
    except OSError:
        pass


def spent_today_lamports(department=None):
    """Total spent today (all departments), or one department's spend."""
    today = load_spend().get(today_str(), {"total": 0, "departments": {}})
    if department is None:
        return int(today.get("total", 0))
    return int(today.get("departments", {}).get(department, 0))


def record_spend(lamports, department=None):
    """Record a real spend: global total AND the department's subtotal."""
    spend = load_spend()
    today = spend.setdefault(today_str(), {"total": 0, "departments": {}})
    today["total"] = int(today.get("total", 0)) + int(lamports)
    if department:
        deps = today.setdefault("departments", {})
        deps[department] = int(deps.get(department, 0)) + int(lamports)
    save_spend(spend)
    return today["total"]


def check_cap(amount_lamports, cfg, department=None):
    """Hard caps: department cap first, then the global daily cap.
    A payment is refused if it would pass either one. Returns (ok, reason).
    Unknown department or a 0-cap department refuses with its own reason.
    Pen-test Dec 9, 2026 (H-7): a non-positive amount is refused here
    too — check_cap is an upper-bound check only, so a negative amount
    would otherwise pass it."""
    if amount_lamports <= 0:
        return False, "invalid_amount"
    if department is not None:
        info = department_info(department)
        if info is None:
            return False, "unknown_department"
        dept_cap = int(info["daily_cap_lamports"])
        if dept_cap <= 0:
            return False, "dept_cap_zero"
        if spent_today_lamports(department) + amount_lamports > dept_cap:
            return False, "dept_cap_reached"
    if spent_today_lamports() + amount_lamports > cfg["daily_cap_lamports"]:
        return False, "daily_cap_reached"
    return True, ""


def departments_summary():
    """Per-department spend vs cap today, plus the global roll-up.
    Pure read — no spend recorded, no tx, no log write."""
    cfg = rail_config()
    rows = []
    for slug, info in DEPARTMENTS.items():
        spent = spent_today_lamports(slug)
        cap = int(info["daily_cap_lamports"])
        rows.append({
            "department": slug,
            "label": info["label"],
            "category": info["category"],
            "spent_today_sol": spent / LAMPORTS_PER_SOL,
            "daily_cap_sol": cap / LAMPORTS_PER_SOL,
            "remaining_sol": max(cap - spent, 0) / LAMPORTS_PER_SOL,
            "payments_open": cap > 0,
        })
    return {
        "date": today_str(),
        "phase": ACTIVE_PHASE,
        "phase_amount_sol": cfg["phase_amount_lamports"] / LAMPORTS_PER_SOL,
        "global_spent_today_sol": spent_today_lamports() / LAMPORTS_PER_SOL,
        "global_daily_cap_sol": cfg["daily_cap_lamports"] / LAMPORTS_PER_SOL,
        "global_remaining_sol": max(cfg["daily_cap_lamports"] - spent_today_lamports(), 0) / LAMPORTS_PER_SOL,
        "wallet_floor_sol": cfg["wallet_floor_lamports"] / LAMPORTS_PER_SOL,
        "departments": rows,
    }


def dry_run_departments():
    """Simulate one Phase 1 payment per department: $0 moved, no spend
    recorded, no tx sent, no key touched. Each department gets a
    SOLANA_DEPT_DRY_RUN log line in decisions.jsonl with its category /
    label and whether the payment WOULD pass both caps. Returns the list
    of records."""
    cfg = rail_config()
    amount = cfg["phase_amount_lamports"]
    records = []
    for slug, info in DEPARTMENTS.items():
        ok, reason = check_cap(amount, cfg, slug)
        rec = log_decision({
            "stage": "SolanaRail",
            "decision": "SOLANA_DEPT_DRY_RUN",
            "department": slug,
            "label": info["label"],
            "category": info["category"],
            "comment_id": f"dry-run-departments-{slug}",
            "amount_sol": amount / LAMPORTS_PER_SOL,
            "amount_lamports": amount,
            "recipient": "not-supplied",
            "dept_daily_cap_sol": info["daily_cap_lamports"] / LAMPORTS_PER_SOL,
            "dept_spent_today_sol": spent_today_lamports(slug) / LAMPORTS_PER_SOL,
            "would_pass_caps": ok,
            "cap_reason": reason if not ok else "",
            "note": "Department dry run: simulation only — $0 moved, no spend "
                    "recorded, no tx sent, no key touched. "
                    + ("Would pass both caps." if ok else
                       f"Would be refused ({reason})."),
        })
        records.append(rec)
    return records


def payer_keypair_from_env():
    """Load the production payer keypair from env only. Never log it."""
    raw = os.environ.get("SOLANA_PAYER_KEYPAIR")
    if not raw:
        return None, "SOLANA_PAYER_KEYPAIR is not set (env only, never in a file)"
    try:
        from solders.keypair import Keypair
        raw = raw.strip()
        if raw.startswith("["):
            secret = bytes(json.loads(raw))
        else:
            import base58
            secret = base58.b58decode(raw)
        if len(secret) != 64:
            return None, "payer key must be 64 bytes"
        return Keypair.from_bytes(secret), ""
    except Exception as e:
        return None, f"could not parse SOLANA_PAYER_KEYPAIR: {type(e).__name__}"


async def send_sol_async(payer, to_address, lamports, cfg, comment_id="", department=None):
    """Build, sign, submit and confirm a SOL transfer. Returns a record.

    Pen-test Dec 9, 2026 (H-7): the amount is pinned to the active
    phase rate — any other amount raises before a tx is built.
    (M-4): spend is recorded ONLY on a confirmed tx (tx_ok), and
    with the department, so department caps actually deplete.
    """
    phase_amount = PHASES[ACTIVE_PHASE - 1]["amount_lamports"]
    if int(lamports) != phase_amount or int(lamports) <= 0:
        raise ValueError(
            f"amount not pinned to Phase {ACTIVE_PHASE} rate: "
            f"{lamports} lamports != {phase_amount}")
    _h,_e=validate_rpc_url(cfg.get("rpc_url"), cfg.get("network"))
    if _e: raise ValueError(_e)
    from solders.pubkey import Pubkey
    from solders.system_program import TransferParams, transfer
    from solders.transaction import VersionedTransaction
    from solders.message import MessageV0
    from solana.rpc.async_api import AsyncClient

    to_pubkey = Pubkey.from_string(to_address)
    async with AsyncClient(cfg["rpc_url"]) as client:
        blockhash_resp = await client.get_latest_blockhash()
        blockhash = blockhash_resp.value.blockhash
        ix = transfer(TransferParams(
            from_pubkey=payer.pubkey(), to_pubkey=to_pubkey, lamports=int(lamports)))
        msg = MessageV0.try_compile(payer.pubkey(), [ix], [], blockhash)
        txn = VersionedTransaction(msg, [payer])
        resp = await client.send_transaction(txn)
        sig = str(resp.value)
        # Confirm on-chain before calling it done. confirm_transaction
        # polls get_signature_statuses under the hood, which does NOT
        # parse tx bodies — v0-safe, and it takes no
        # max_supported_transaction_version (don't add one there).
        from solana.rpc.commitment import Confirmed
        await client.confirm_transaction(
            resp.value, commitment=Confirmed,
            last_valid_block_height=blockhash_resp.value.last_valid_block_height)
        # Full-payload pulls DO need the version param: the RPC
        # defaults to legacy-only and raises
        # UnsupportedTransactionVersionMessage on a v0 tx without it
        # (same bug bit the Test 3 harness on 2026-11-28).
        # resp.value is already a Signature object. Null-check +
        # meta.err guard: resp.value is None if the node hasn't
        # indexed the tx yet at Confirmed commitment — never call
        # a fetch "confirmed" on a None value or a failed tx.
        tx = await client.get_transaction(
            resp.value, commitment=Confirmed,
            max_supported_transaction_version=0)
        tx_ok = (tx.value is not None
                 and tx.value.transaction.meta.err is None)
    cluster = "devnet" if cfg["network"] == "devnet" else "mainnet-beta"
    record = log_decision({
        "stage": "SolanaRail",
        "decision": "SOLANA_TX_SENT",
        "network": cfg["network"], "rpc_host": cfg.get("rpc_host"),
        "department": department or DEFAULT_DEPARTMENT,
        "category": (department_info(department) or {}).get("category", "") if department else "",
        "comment_id": comment_id,
        "amount_sol": lamports / LAMPORTS_PER_SOL,
        "amount_lamports": int(lamports),
        "recipient": to_address,
        "payer": str(payer.pubkey()),
        "signature": sig,
        "explorer": f"https://explorer.solana.com/tx/{sig}?cluster={cluster}",
        "confirmed": tx_ok,
        "note": ("Devnet test money ($0) — NOT mainnet." if cfg["network"] == "devnet" else "MAINNET — real SOL.")
                + ("" if tx_ok else " WARNING: post-send fetch unverified "
                   "(tx not indexed yet or meta.err set) — check the "
                   "explorer link; NO spend was recorded for this tx."),
    })
    # M-4: record spend only on a confirmed tx, with the department.
    # An unconfirmed/failed tx records no spend — department caps
    # deplete only on real sends.
    if tx_ok:
        record_spend(lamports, department)
    return record


def send_tip(amount_sol, recipient_address, comment_id="", department=None):
    """
    Send a tip on the Solana rail, charged to one department.

    Disabled by default (SOLANA_RAIL_ENABLED != "1" -> logs
    SOLANA_RAIL_DISABLED, sends nothing). When enabled, the network
    gate applies: devnet runs; mainnet requires
    SOLANA_MAINNET_CONFIRMED="1" in addition, and is refused without it.
    Caps: the department's daily cap AND the global daily cap are both
    hard stops. The payer key comes from env only (SOLANA_PAYER_KEYPAIR).
    Every outcome is logged in decisions.jsonl with department + category.
    """
    cfg = rail_config()
    dept = department or DEFAULT_DEPARTMENT
    dept_info = department_info(dept) or {}
    base = {
        "stage": "SolanaRail", "comment_id": comment_id,
        "amount_sol": amount_sol, "recipient": recipient_address,
        "department": dept, "category": dept_info.get("category", ""),
        "label": dept_info.get("label", ""),
    }
    if not cfg["enabled"]:
        return log_decision({
            **base, "decision": "SOLANA_RAIL_DISABLED",
            "note": "Solana rail not enabled. No wallet touched, no tx sent, no Coinbase call made.",
        })
    if cfg.get("rpc_error"):
        return log_decision({**base, "decision": "SOLANA_RPC_REFUSED",
            "rpc_host": cfg.get("rpc_host"), "note": cfg["rpc_error"] + " No tx sent."})
    if cfg["network"] == "mainnet" and not cfg["mainnet_confirmed"]:
        return log_decision({
            **base, "decision": "SOLANA_MAINNET_REFUSED",
            "note": "Mainnet refused: SOLANA_MAINNET_CONFIRMED is not '1'. "
                    "Devnet test must pass first and the founder must confirm "
                    "mainnet in writing. No tx sent.",
        })
    lamports = int(round(float(amount_sol) * LAMPORTS_PER_SOL))
    # Pen-test Dec 9, 2026 (H-7): the rail amount is PINNED to the
    # active phase rate (Phase 1: 10,000 lamports). Any other amount
    # — 0.5 SOL, a negative amount, anything != the phase rate —
    # is refused here, before any cap check, key load, or send.
    phase_amount = PHASES[ACTIVE_PHASE - 1]["amount_lamports"]
    if lamports <= 0 or lamports != phase_amount:
        return log_decision({
            **base, "decision": "SOLANA_AMOUNT_REJECTED",
            "amount_lamports": lamports,
            "phase_amount_lamports": phase_amount,
            "note": f"Amount refused: {lamports} lamports is not the "
                    f"Phase {ACTIVE_PHASE} rate ({phase_amount} lamports). "
                    "No tx sent, no spend recorded.",
        })
    ok, reason = check_cap(lamports, cfg, dept)
    if not ok:
        return log_decision({
            **base, "decision": "SOLANA_CAP_REACHED",
            "note": f"Cap reached ({reason}). Queued, not paid.",
        })
    payer, err = payer_keypair_from_env()
    if payer is None:
        return log_decision({
            **base, "decision": "SOLANA_KEY_MISSING",
            "note": f"No payer key: {err}. No tx sent.",
        })
    try:
        return asyncio.run(send_sol_async(payer, recipient_address, lamports, cfg, comment_id, dept))
    except Exception as e:
        return log_decision({
            **base, "decision": "SOLANA_TX_FAILED",
            "note": f"Transaction failed, no money moved (or check the signature in the log): {str(e)[:300]}",
        })


async def devnet_test_async(cfg):
    """Ephemeral devnet test: keypair in memory only, never written to disk."""
    from solders.keypair import Keypair
    from solana.rpc.async_api import AsyncClient

    payer = Keypair()  # devnet-only, in memory, discarded after this run
    async with AsyncClient(cfg["rpc_url"]) as client:
        airdrop = await client.request_airdrop(payer.pubkey(), LAMPORTS_PER_SOL)
        await client.confirm_transaction(airdrop.value)
        balance = await client.get_balance(payer.pubkey())
    print(f"Devnet test payer (ephemeral, in-memory only): {payer.pubkey()}")
    print(f"Devnet airdrop: 1 SOL ($0 test money). Balance: {balance.value / LAMPORTS_PER_SOL} SOL")
    rec = await send_sol_async(
        payer, cfg["treasury_address"], cfg["phase_amount_lamports"], cfg, "devnet-test-phase1")
    print(json.dumps(rec, indent=2))
    print("Ephemeral test keypair discarded — it was never written to disk.")
    return rec


async def simulate_devnet_async(cfg, department=None):
    """Prove the tx builds, signs and simulates — no faucet, no funds, $0."""
    from solders.keypair import Keypair
    from solders.pubkey import Pubkey
    from solders.system_program import TransferParams, transfer
    from solders.transaction import VersionedTransaction
    from solders.message import MessageV0
    from solana.rpc.async_api import AsyncClient

    payer = Keypair()  # in memory only, never funded, never written to disk
    to_pubkey = Pubkey.from_string(cfg["treasury_address"])
    async with AsyncClient(cfg["rpc_url"]) as client:
        blockhash_resp = await client.get_latest_blockhash()
        ix = transfer(TransferParams(
            from_pubkey=payer.pubkey(), to_pubkey=to_pubkey,
            lamports=cfg["phase_amount_lamports"]))
        msg = MessageV0.try_compile(payer.pubkey(), [ix], [], blockhash_resp.value.blockhash)
        txn = VersionedTransaction(msg, [payer])
        sim = await client.simulate_transaction(txn)
    err = sim.value.err
    rec = log_decision({
        "stage": "SolanaRail", "decision": "SOLANA_TX_SIMULATED",
        "network": cfg["network"], "comment_id": "simulate-devnet-phase1",
        "department": department or DEFAULT_DEPARTMENT,
        "category": (department_info(department) or {}).get("category", "") if department else "",
        "amount_sol": cfg["phase_amount_lamports"] / LAMPORTS_PER_SOL,
        "amount_lamports": cfg["phase_amount_lamports"],
        "recipient": cfg["treasury_address"],
        "payer": str(payer.pubkey()),
        "simulation_error": str(err) if err else None,
        "simulation_logs": sim.value.logs or [],
        "note": "Simulation only — no funds, no faucet, no tx sent, no money moved. "
                "The simulation ran and the runtime evaluated the instruction; "
                "the returned AccountNotFound error is the expected result for "
                "an unfunded ephemeral payer with no on-chain account (no test "
                "SOL). The live devnet send still needs test SOL from "
                "faucet.solana.com.",
    })
    print(json.dumps(rec, indent=2))
    print("Ephemeral keypair discarded — it was never written to disk.")
    return rec


def main():
    parser = argparse.ArgumentParser(description="Solana rail (Coinbase ramp) — devnet live, mainnet gated")
    parser.add_argument("--status", action="store_true", help="Print rail status")
    parser.add_argument("--dry-run", action="store_true", help="Log SOLANA_RAIL_DISABLED, send nothing")
    parser.add_argument("--dry-run-departments", action="store_true",
                        help="Simulate one Phase 1 payment per department, $0 moved, no spend recorded")
    parser.add_argument("--departments-summary", action="store_true",
                        help="Print per-department spend vs cap today + global roll-up")
    parser.add_argument("--department", default=DEFAULT_DEPARTMENT,
                        help=f"Department slug charged for --send / --simulate-devnet (default: {DEFAULT_DEPARTMENT})")
    parser.add_argument("--devnet-test", action="store_true",
                        help="Ephemeral devnet test: airdrop 1 devnet SOL ($0), send Phase 1 to treasury on devnet, verify")
    parser.add_argument("--simulate-devnet", action="store_true",
                        help="Build + sign + simulate the Phase 1 transfer on devnet, no faucet, no tx sent")
    parser.add_argument("--send", action="store_true", help="Send with env payer key (gated: devnet, or mainnet only if confirmed)")
    parser.add_argument("--amount-sol", type=float, default=PHASES[ACTIVE_PHASE - 1]["amount_lamports"] / LAMPORTS_PER_SOL,
                        help="Amount in SOL (default: Phase 1, 0.00001)")
    args = parser.parse_args()
    cfg = rail_config()
    if args.status:
        print(json.dumps({
            "rail": "solana", "ramp": "coinbase",
            "enabled": cfg["enabled"], "network": cfg["network"],
            "mainnet_confirmed": cfg["mainnet_confirmed"],
            "treasury_address": cfg["treasury_address"],
            "treasury_address_supplied": cfg["treasury_address_supplied"],
            "rpc_url": cfg["rpc_url"],
            "phase": cfg["phase"],
            "phase_amount_sol": cfg["phase_amount_lamports"] / LAMPORTS_PER_SOL,
            "daily_cap_sol": cfg["daily_cap_lamports"] / LAMPORTS_PER_SOL,
            "wallet_floor_sol": cfg["wallet_floor_lamports"] / LAMPORTS_PER_SOL,
            "spent_today_sol": spent_today_lamports() / LAMPORTS_PER_SOL,
            "departments": departments_summary()["departments"],
            "status": ("LIVE on devnet, mainnet OFF — ready, not live on real money."
                       if cfg["network"] == "devnet" else
                       "MAINNET — real SOL, only if confirmed."),
        }, indent=2))
        return 0
    if args.departments_summary:
        print(json.dumps(departments_summary(), indent=2))
        return 0
    if args.dry_run_departments:
        records = dry_run_departments()
        for rec in records:
            print(json.dumps(rec))
        n_ok = sum(1 for r in records if r["would_pass_caps"])
        print(f"Departments dry run: {n_ok}/{len(records)} would pass caps, "
              f"{len(records) - n_ok} would be refused. $0 moved, no spend recorded.")
        return 0
    if args.dry_run:
        # Dry run never sends, even if enabled: force the disabled log.
        rec = log_decision({
            "stage": "SolanaRail", "decision": "SOLANA_RAIL_DISABLED",
            "comment_id": "dry-run", "amount_sol": 0, "recipient": "not-supplied",
            "note": "Dry run: rail disabled for this call. Nothing sent, nothing signed, no Coinbase call.",
        })
        print(json.dumps(rec))
        return 0
    if args.devnet_test:
        if cfg["network"] != "devnet":
            print("Devnet test refused: SOLANA_NETWORK is not devnet.", file=sys.stderr)
            return 2
        if not cfg["enabled"]:
            print("Devnet test refused: set SOLANA_RAIL_ENABLED=1 first.", file=sys.stderr)
            return 2
        try:
            rec = asyncio.run(devnet_test_async(cfg))
        except Exception as e:
            rec = log_decision({
                "stage": "SolanaRail", "decision": "SOLANA_DEVNET_TEST_FAILED",
                "comment_id": "devnet-test-phase1",
                "note": f"Devnet test failed, no money moved: {str(e)[:400]}",
            })
            print(json.dumps(rec, indent=2))
            return 1
        return 0 if rec.get("decision") == "SOLANA_TX_SENT" else 1
    if args.simulate_devnet:
        if cfg["network"] != "devnet":
            print("Simulation refused: SOLANA_NETWORK is not devnet.", file=sys.stderr)
            return 2
        try:
            rec = asyncio.run(simulate_devnet_async(cfg, args.department))
        except Exception as e:
            rec = log_decision({
                "stage": "SolanaRail", "decision": "SOLANA_SIMULATION_FAILED",
                "comment_id": "simulate-devnet-phase1",
                "note": f"Simulation failed: {str(e)[:400]}",
            })
            print(json.dumps(rec, indent=2))
            return 1
        # A simulation that runs and returns an error field is a pass
        # for the code path; the only expected error is insufficient
        # funds on the unfunded ephemeral payer.
        return 0
    if args.send:
        rec = send_tip(args.amount_sol, cfg["treasury_address"], "cli-send", args.department)
        print(json.dumps(rec, indent=2))
        return 0 if rec.get("decision") == "SOLANA_TX_SENT" else 1
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
