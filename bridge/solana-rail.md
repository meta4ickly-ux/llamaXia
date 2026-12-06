# Solana rail — Coinbase on/off-ramp — REAL DEVNET IMPLEMENTATION

Implemented 2026-11-05, at the founder's words: "Implement and go
live immediately use all open source availability".

**Status: rail code LIVE on devnet and READY. Mainnet OFF (hard-gated).
Bridge `pay_comment()` in bridge.py is still PAY_DISABLED — the bridge
does not call this rail yet. $0 real money moved anywhere.**

## Update — Nov 28, 2026 (Test 3 PASSED)

The faucet blocker below is Nov 5–7 history. On Nov 28 the founder
funded 2.5 devnet SOL via faucet.solana.com (his taps) and Test 3
settled live: 500 APPROVEs × 10,000 lamports = 5,000,000 lamports to
the treasury, signature
`4PthhMccMGU6K3VCsajaLnN9EeGJoH9ZcuZ75gnahu8zVKK7UMBKabQp9MoJvCVhwVxLfPZrLaqhynpw3REKk2kn`
(slot 527186552, fee 5,000 lamports), batch
`dff2776a-ed5f-4c56-bd1c-a995407bdf17` CONFIRMED, 500 ledger rows
flipped to PAID. Hardening from that run: the payer keypair is now
persisted to gitignored `.tmp/devnet-payer.json` BEFORE funding, and
`get_transaction` reads carry `max_supported_transaction_version=0`.
Pay stays disabled, mainnet stays off. The Nov 5–7 record below is
kept as history — read it as "how it was", not "how it is".

## Departments expansion — 2026-11-06 (DRAFT, code/spec only, $0 moved)

Part of OP Mode (founder, voice call Nov 6 night): "expand payments
on the Solana rail". Code/spec only — Pay stays disabled, mainnet
stays off, no payer key supplied, no money moved.

### What changed in `solana_rail.py`

- **`DEPARTMENTS` table** — all 21 XiaCorp departments from
  `xiacorp-plan.md`, each with a payment category / label and its own
  daily cap. The three NEW research departments (Nov 6) are in:
  The Watch — Noxcript Relay (`watch-relay`, 0.02 SOL/day),
  The Correlation — Global (`correlation`, 0.02 SOL/day), and
  Leak Watch — Side-Channel Research (`research`, 0.02 SOL/day;
  DRAFT department itself — not yet in `xiacorp-plan.md`, founder
  adopt call still open, so its cap is DRAFT too).
- **Per-department daily caps that roll up to the global cap.**
  The 11 payment-active department caps sum to exactly 1 SOL/day
  (0.4 Ledger + 0.15 Treasury + 0.15 Builders and Makers +
  0.1 Crew Services + 0.05 Big Partners + 0.05 Commons +
  0.03 Watch and Audit + 0.02 Watch Relay + 0.02 Correlation +
  0.02 Leak Watch + 0.01 Fraud Watch = 1.0 SOL). A payment must
  pass BOTH its department cap and the global Phase 1 cap (1 SOL/day,
  floor 0.1 SOL) or it is refused and queued. Caps are DRAFT —
  the founder assigns / corrects them in writing.
- **10 departments registered with a 0 cap** — Pilot's Office,
  Second Look, Rules and Counsel, Creator Advocate, The Mirror,
  The Workshop, Half B, The Story Room, The Spark Division
  (judges and pays nothing — cap stays 0 by design), Pegasus 2.0.
  A payment for one logs `SOLANA_CAP_REACHED` with reason
  `dept_cap_zero`. No payments until the founder assigns a cap.
- **Spend ledger is now per-department** — `spend_solana.json`
  is `{date: {"total": lamports, "departments": {slug: lamports}}}`;
  the old flat `{date: lamports}` format is migrated on read.
  Real spends record the global total AND the department subtotal.
- **Every log line carries department + category** —
  `decisions.jsonl` records now include `department`, `category`,
  and `label` (`SOLANA_TX_SENT`, `SOLANA_TX_SIMULATED`,
  `SOLANA_CAP_REACHED`, `SOLANA_MAINNET_REFUSED`,
  `SOLANA_KEY_MISSING`, `SOLANA_RAIL_DISABLED`).
- **`--dry-run-departments`** — simulates one Phase 1 payment
  (0.00001 SOL) per department: $0 moved, no spend recorded, no tx
  sent, no key touched. Logs one `SOLANA_DEPT_DRY_RUN` line per
  department with its cap and whether it would pass both caps.
- **`--departments-summary`** — per-department spend vs cap today
  + global roll-up. Pure read, no log write.
- **`--department <slug>`** — charges `--send` /
  `--simulate-devnet` to a department (default: `the-ledger`).
- **Unchanged:** Phase 1 rate LOCKED at 0.00001 SOL/interaction,
  caps/floors unchanged, `PAY_DISABLED` in the bridge,
  `SOLANA_RAIL_ENABLED` must be exactly `"1"`, mainnet gate
  (`SOLANA_NETWORK="mainnet"` AND `SOLANA_MAINNET_CONFIRMED="1"`),
  payer key env-only, never logged, never in a file. No payer key
  has been supplied.

### Test results — 2026-11-06 (night, UTC Nov 7 06:49)

- `--status` — devnet-ready, mainnet off, Phase 1 0.00001 SOL,
  departments listed with caps. Pass.
- `--dry-run` — logs `SOLANA_RAIL_DISABLED`, sends nothing. Pass.
- `--dry-run-departments` — **11/21 would pass caps, 10 would be
  refused (`dept_cap_zero`)**. $0 moved, no spend recorded —
  verified: no `spend_solana.json` was created. Pass.
- `--departments-summary` — global 0.0 / 1.0 SOL spent, all
  departments 0.0 spent. Pass.
- `--simulate-devnet --department the-watch-noxcript-relay` —
  Phase 1 transfer builds, signs, simulates; `AccountNotFound`
  (expected, unfunded ephemeral payer); logged with
  `department` + `category: watch-relay`. Pass, $0, no tx sent.
- Mainnet `--send` (enabled, unconfirmed) with
  `--department leak-watch-side-channel-research` — logs
  `SOLANA_MAINNET_REFUSED` with department + category. Pass.
- Unit checks — dept caps sum to exactly 1,000,000,000 lamports
  (= global cap); 0-cap dept → `dept_cap_zero`; unknown slug →
  `unknown_department`. Pass.
- Still blocked (unchanged): live devnet send — public faucet
  closed (410); test SOL still needs faucet.solana.com
  (founder's taps) or a free devnet RPC key via secure vault.

## Implementation — what was built

- `solana_rail.py` — replaced the disabled stub with a real path:
  `send_tip()` builds a SOL transfer with `solders`, signs it, submits
  it via `solana` AsyncClient, confirms it on-chain, logs the signature
  + explorer link in `decisions.jsonl`, and tracks daily spend in
  `spend_solana.json` against the Phase 1 daily cap (1 SOL/day).
  Disabled by default (`SOLANA_RAIL_ENABLED` must be exactly `"1"`).
- Open source only, official PyPI, installed in `.venv`
  (see `requirements.txt`):
  - `solana==0.41.0` — MIT. Async-only client in this version
    (no sync `Client`); code uses `AsyncClient`, `VersionedTransaction`,
    `MessageV0`.
  - `solders==0.29.0` — Apache-2.0. Keypairs, pubkeys, transactions.
  - `base58==2.1.1` — MIT. Payer-key parsing (env only).
- Mainnet gate: a mainnet send is refused unless
  `SOLANA_NETWORK="mainnet"` AND `SOLANA_MAINNET_CONFIRMED="1"`.
  Verified 2026-11-05: `--send` on mainnet without confirmation
  logs `SOLANA_MAINNET_REFUSED`, no tx sent.
- Payer key: env only (`SOLANA_PAYER_KEYPAIR`, JSON list of 64 ints
  or base58). Never in a file, never in chat, never logged. No payer
  key has been supplied — production `--send` returns
  `SOLANA_KEY_MISSING` until one is.
- Claim portal: NOT built. There is NO Playout webhook / integration
  in this repo — "go live" means this rail code is live and ready on
  devnet, NOT that Playout users are automatically charged. Do not
  claim otherwise.

## Go-live checklist — in order

| # | Check | Result 2026-11-05 |
|---|---|---|
| (a) | Devnet test passes, $0 real value | **BLOCKED — faucet closed (see below). No signature yet.** |
| (b) | RPC endpoint set to devnet | **Done** — default `https://api.devnet.solana.com`, reads verified live (getVersion 4.4.0-beta.1, slot 519183384). |
| (c) | Phase 1 amounts/caps/floor in code | **Done** — 0.00001 SOL, cap 1 SOL/day, floor 0.1 SOL, ×5/phase, in `solana_rail.py` `PHASES`. |
| (d) | Claim portal spec | **Spec only, not built** — commenter links identity to a wallet out of band; no Playout integration exists yet. |
| (e) | Mainnet enable | **NOT done, must not be done here** — only after (a) passes AND the founder confirms mainnet in writing. Mainnet is hard-gated off in code. |

## Devnet test — BLOCKED by the closed public faucet

Verified live 2026-11-05: the public devnet RPC
(`api.devnet.solana.com`) answers reads, but `requestAirdrop`
returns **410 "The RPC faucet is closed on this cluster. Request
test SOL at https://faucet.solana.com"**. That faucet needs a GitHub
sign-in in a browser (founder's taps), or a free devnet RPC key
(Helius / Alchemy, via secure vault). Other public devnet endpoints
tried did not answer. No RPC key was guessed or used.

What DID pass, 2026-11-05, $0, no tx sent:
- `--simulate-devnet` — the Phase 1 transfer (0.00001 SOL, 10,000
  lamports) to the treasury address builds, signs and simulates on
  devnet. The runtime returned `AccountNotFound` — the expected
  result for an unfunded ephemeral payer with no on-chain account
  (no test SOL). That proves the instruction built and signed and
  reached the runtime; it does not prove a live send.
  Logged as `SOLANA_TX_SIMULATED` in `decisions.jsonl`.
- `--status` — devnet-ready, mainnet off, Phase 1 amounts shown.
- `--dry-run` — logs `SOLANA_RAIL_DISABLED`, sends nothing.
- Mainnet `--send` without confirmation — logs
  `SOLANA_MAINNET_REFUSED`, sends nothing.

The ephemeral devnet test keypair is generated in memory only in
`--devnet-test`, never written to disk, and discarded after the run.
It cannot run until test SOL arrives — that is the one remaining
blocker for a live devnet signature.

## Treasury address — founder-supplied 2026-11-05

## Treasury address — founder-supplied 2026-11-05

- **SOLANA_TREASURY_ADDRESS:** `AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY`
- Format verified: 44 characters, base58, decodes to 32 bytes —
  a valid Solana public key format.
- **Solana network ONLY.** USDC only on Solana to this address;
  do not send USDC over any other network — funds may be lost
  (founder's warning, kept verbatim in substance).
- This is a public receive address, not a secret, not a seed, not
  a private key. Config stays env-first: set
  `SOLANA_TREASURY_ADDRESS` in the environment at runtime; the
  stub never pays by default, even with the address set.

## What the rail is

- **Solana is the chain.** Tips move wallet-to-wallet on Solana.
  The tip jar already runs on Solana (Solana Pay QR + copy buttons,
  price snapshot 1 SOL ≈ $100.11, Oct 25, 2026 — NOT live-updating).
- **Coinbase is the ramp, not the wallet.** The founder buys SOL
  on Coinbase, then sends it to a Solana wallet he controls
  (e.g. a Coinbase Wallet / Phantom address). Tips then move on
  Solana. Coinbase never holds the tip money.
- **No Coinbase account is connected here.** No Coinbase connector
  exists in Muse. Nothing in this code signs in to Coinbase, calls
  Coinbase, or reads a Coinbase balance. The ramp is a human step
  the founder does in the Coinbase app, on his own taps.

## Honest tension — stated plainly, not hidden

The founder has called Coinbase "shady" before. His current word
governs: he asked for this rail anyway, on 2026-11-05. This spec
records the rail as he asked for it. It does not endorse Coinbase,
and it does not connect it. If he changes his mind, the ramp
changes with one line: the chain stays Solana, the ramp becomes
whatever he names next.

## Where it was added — "in all our code"

| Codebase | What changed |
|---|---|
| `~/workspace/llamaxia-bridge/` | **New:** `solana_rail.py` (disabled stub) + this spec. `bridge.py` untouched — `pay_comment()` still logs `PAY_DISABLED`. |
| Tip jar artifact (`llamaxia-tip-jar`) | **Not edited.** Already Solana. What would change, when the founder says go: the QR / copy buttons point at the treasury address from env, and the price snapshot becomes live. That change is NOT made here. |
| Payment website (spec only, Web4 expansion §4) | **Spec updated:** Door Two now names the Solana rail + Coinbase ramp, adults only, no link from inside Roblox, no live pay yet. |
| XiaCorp plan — The Treasury | **Spec updated:** Treasury row now names the Solana rail + Coinbase ramp, founder only until caps are set. |
| Creator Pay module | **Spec updated:** payout rail paragraph now names the Solana rail + Coinbase ramp (buy SOL on Coinbase → Solana wallet → claim portal). |
| llamaXia website artifact | **Not edited.** Live site untouched. |
| Research bot (`~/workspace/research-bot/bot.py`) | Audited: no payment code, no change. |
| REA bridge (`~/workspace/rea/bridge/hopper_bridge.py`) | Audited: no payment code, no change. |
| Noxcript (`loglang.py`, `noxcript-reader.py`) | No change — the log language does not touch money. |
| Quiet / our-own-Qwen (`~/workspace/maxxeff/`) | No change — the offline brain does not touch money. |

## The stub — `solana_rail.py` (now a real implementation, 2026-11-05)

The stub is replaced. `send_tip()` now has a real path (see the
implementation section at the top of this file): disabled by default,
devnet live, mainnet hard-gated, cap-checked, env-key only, every
result logged in `decisions.jsonl`.

```bash
.venv/bin/python solana_rail.py --status           # rail status, devnet-ready, mainnet off
.venv/bin/python solana_rail.py --dry-run          # logs SOLANA_RAIL_DISABLED, sends nothing
.venv/bin/python solana_rail.py --simulate-devnet  # builds + signs + simulates Phase 1, $0, no tx sent
SOLANA_RAIL_ENABLED=1 .venv/bin/python solana_rail.py --devnet-test
    # live devnet send — BLOCKED until test SOL arrives (faucet closed, see above)
```

## Flow — when (and only when) the founder enables it

1. Founder buys SOL on Coinbase (his taps, in the Coinbase app).
2. Founder sends SOL to the treasury wallet address (his taps).
3. Judge approves a comment, high confidence only (bridge).
4. Cap check: tip amount + daily cap + wallet floor, all founder-set.
5. `send_tip()` moves SOL wallet-to-wallet on Solana, logs the tx
   signature in `decisions.jsonl`.
6. Commenter claims via the claim portal — links identity to a
   Solana address out of band. No wallet on file, no payout; the
   money waits, it does not go to the wrong person.

Steps 3–6 do not exist yet. Step 1–2 are human steps, not code.

## Still founder decisions — all open

1. **Treasury wallet address** — **SUPPLIED 2026-11-05:**
   `AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY` (Solana
   network only; USDC only on Solana, other networks = funds lost).
   Public address only, never a seed phrase or private key.
2. **RPC endpoint** — devnet first, $0 test, before any mainnet.
3. **Tip amount + daily cap + wallet floor.**
4. **Claim portal** — where a commenter links identity to a wallet.
5. **Ramp check** — Coinbase stays the ramp, or he names another.

Until those are set, in writing, the rail stays a stub, Pay stays
disabled, and the Treasury is a ledger, not a till.

**Correction — LOCKED IN 2026-11-05:** Phase 1 is 0.00001 SOL (10,000 lamports), NOT 0.0001 SOL. Founder's reason: going 10× faster. Code verified: `PHASES` = 10,000 / 50,000 / 250,000 / 1,250,000 / 6,250,000 lamports, `--status` shows 1e-05 SOL, `--simulate-devnet` simulates 0.00001 SOL. Caps/floors unchanged in SOL. `decisions.jsonl` old 0.0001 entries are write-only history, not edited. Full trajectories: `~/workspace/goals/llamaxia/files/numbers-trajectories-nov5.md`.
