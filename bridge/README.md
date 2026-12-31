# llamaXia bridge — YouTube comments → blockchain

Phase 1 scaffold, started 2026-11-03. Read-only. **Pay: enabled on devnet only (founder written go, Dec 6, 2026); mainnet off.** (Before Dec 6, 2026, pay was disabled.)

## Status — verified Nov 28, 2026

- **Judge:** rule-based Judge is the decider — **11/11** on the labelled chain test. Qwen 2.5 3B (local, Razr) is second opinion only; its confidence evaluator calibrates 11/11. Spec: `judge-spec-v1.3.md`.
- **Rewards ledger:** SQLite, founder's schema verbatim, **67/67** checks. Cap reserved at evaluation, 45-day expiry, claim threshold 0.005 SOL. `rewards_ledger.py`.
- **Pay-guard (Test 1): 57/57.** Dedup (Test 2): **42/42.** Devnet settlement (Test 3): **PASSED** — 500 APPROVEs × 10,000 lamports = 5,000,000 lamports settled on devnet, signature `4PthhMccMGU6K3VCsajaLnN9EeGJoH9ZcuZ75gnahu8zVKK7UMBKabQp9MoJvCVhwVxLfPZrLaqhynpw3REKk2kn` ([explorer](https://explorer.solana.com/tx/4PthhMccMGU6K3VCsajaLnN9EeGJoH9ZcuZ75gnahu8zVKK7UMBKabQp9MoJvCVhwVxLfPZrLaqhynpw3REKk2kn?cluster=devnet)), batch `dff2776a-ed5f-4c56-bd1c-a995407bdf17` CONFIRMED, 500 rows flipped to PAID. $0 real money — devnet test SOL only.
- **Claim portal:** design only (`claim-portal-design-nov28.md`), not built. **Pay enabled on devnet only (founder go, Dec 6, 2026); mainnet off.** Nothing moves on mainnet without the founder's written go + funded treasury.

## What it does today

- `Watch`: polls YouTube Data API comment threads for video IDs in `targets.json`
- `Judge`: the rule-based Judge decides (11/11 on the labelled set); Qwen is second opinion only. Uncertain = PASS with human review. No approval, no pay, until the Judge approves — and settlement runs through the ledger + rail, devnet only.
- `Log`: every decision (pay-guard state in the `pay` field) goes to `decisions.jsonl`, with a state file of seen comment IDs so nothing is double-processed
- `Rest`: it logs and stops. No pings, no alerts, per Codex Entry 001 (Quiet)

## What it does NOT do

- No Solana transaction on mainnet. The Judge touches no wallet/key; settlement rail loads an env-only payer keypair (`SOLANA_PAYER_KEYPAIR`, never in a file/chat) and sends devnet only while `PAY_ENABLED=True` (Dec 6, 2026 go) — mainnet additionally requires `SOLANA_MAINNET_CONFIRMED=1`
- No hard-coded tipping rule (no "first comment wins")
- No posting, no soliciting, no rewarding spam

## YouTube comment → blockchain: worked example (@yawser)

**Selling demo, not a live integration.** There is no YouTube webhook
and no Playout integration in this repo yet — nothing auto-charges
anyone. This example shows a buyer exactly what the bridge does
with one real public comment.

**The comment** (founder screenshot, 2026-11-06 05:52 MST):
> @yawser, 4d ago, 169 likes, 23 replies
> "I'm tired of AI running up PC parts prices. We need a cheap
> secondary market consisting of last gen parts."

**The blue suggestion box** — under the comment, YouTube asks
"How would you rate the above comment? Help us improve YouTube",
5 points: Terrible (1) / sad (2) / neutral (3) / happy (4) /
Excellent (5). The bridge stores this as `community_rating`
(1–5) or `null` = unrated, with `rating_source:
"youtube_suggestion_box"`. **The YouTube Data API does NOT return
this rating** — no API field exists for it — so it is a separate
signal, captured alongside the comment, never fetched live.
In the screenshot no rating had been submitted, so the honest
value is `null` (unrated). Do not invent a rating.

**The flow** (Codex: Quiet → Watch → Hype → Judge → Pay → Log → Rest):
1. **Watch** — read-only, public comment. No post, no reply.
2. **Judge queue** — `QUEUED_NEEDS_JUDGE`. Verdict for the demo:
   **LIKELY** — the claim (AI demand running up PC parts prices)
   is plausible and widely reported, but no primary price source
   was checked here, so it is "likely, not confirmed", missing
   evidence named. The rating is a signal only: a 5 never approves
   on its own, a 1 never auto-rejects. Hype never pays alone.
3. **Log** — the Judge record carries `like_count: 169`,
   `reply_count: 23`, `community_rating: null`,
   `community_rating_label: "unrated"`. Noxcript-ready line:
   plain `watch crew market likely` → encoded (demo key only)
   `a전스y닥춤fp함n하pf멈바춤53l위` (round-trip verified;
   demo key `noxcript-demo-2026`, never the live key).
4. **Pay** — `PAY_ENABLED_DEVNET` (since Dec 6, 2026, founder go; was
   `PAY_DISABLED` before). Phase 1 = **0.00001 SOL** per interaction,
   daily cap 1 SOL, wallet floor 0.1 SOL — only after judge approval,
   cap check, and founder go in writing. The Judge itself touches no
   wallet and sends no tx; settlement runs through the ledger + rail.

Fixture: `sample_comments_yawser.json` (also in `bridge.py`
`SAMPLE_COMMENTS` as `example-yawser-2026-11-06`). Run it with
`python3 bridge.py --dry-run-sample` — offline, no API call, no key.

## The Solana rail — live on devnet, mainnet OFF (2026-11-05)

`solana_rail.py` is now a real implementation, not a stub. Open source
only: `solana==0.41.0` (MIT) + `solders==0.29.0` (Apache-2.0), installed
in `.venv` (see `requirements.txt`). Run it with the venv python.

- Phase 1: 0.00001 SOL per interaction, daily cap 1 SOL, wallet floor
  0.1 SOL, ×5 per phase to 0.00625 SOL (Phase 5). DRAFT, founder reviews.
- Treasury: `AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY` (Solana only).
- Devnet test: **PASSED Nov 28, 2026 (Test 3)** — 500 APPROVEs × 10,000 lamports settled on devnet, signature `4PthhMccMGU6K3VCsajaLnN9EeGJoH9ZcuZ75gnahu8zVKK7UMBKabQp9MoJvCVhwVxLfPZrLaqhynpw3REKk2kn`, batch CONFIRMED, 500 rows PAID. The public faucet was closed (410); test SOL came from faucet.solana.com on the founder's taps. $0 real money moved.
- What DID pass: `--simulate-devnet` — the Phase 1 transfer builds,
  signs and simulates on devnet; the runtime returned AccountNotFound,
  the expected result for an unfunded ephemeral payer. Mainnet send
  is refused without `SOLANA_MAINNET_CONFIRMED=1` (verified).
- `bridge.py` is still PAY_DISABLED — the bridge does not call this
  rail yet. "Go live" means this rail code is live and ready on
  devnet, NOT that Playout users are automatically charged: there is
  no Playout webhook / integration in this repo yet.

## Run it

```bash
python3 bridge.py --dry-run-sample   # offline test, sample comments only
python3 bridge.py --watch            # needs YOUTUBE_API_KEY + targets.json
python3 bridge.py --show-log         # print the decision log
```

Keys come from environment only (`YOUTUBE_API_KEY`, `OPENROUTER_API_KEY`), via the secure vault — never in code, never in chat.

## Still founder decisions (nothing invented here)

1. Which channels/videos to watch → fill `targets.json`
2. LLM judge brain → OpenRouter key + spending cap, set on the OpenRouter side first
3. Tip amount + daily cap + wallet floor
4. Payout rail (direct Solana vs. a bot rail) + commenter wallet claim portal — YouTube usernames are not wallets, so tips can't land until a commenter links their identity to a Solana address out-of-band. The rail is now a real devnet implementation: `solana_rail.py` (Solana chain, Coinbase on/off-ramp — buy SOL on Coinbase → Solana wallet; no Coinbase account connected, no Coinbase call in code). Devnet live-tx passed Nov 28 (Test 3, signature above); `--simulate-devnet` passed; mainnet is hard-gated off. Treasury wallet address, supplied 2026-11-05: `AhD6nmwNGUWi8E8wTCnwxZk3rW7p4Cu3caLDVoxiN8ZY` (Solana only; USDC only on Solana).
5. Log summariser candidate — Google PEGASUS (`google/pegasus-xsum`,
   568M, abstractive summarisation) as a candidate to turn long
   REA / audit logs into short verdict-first summaries. Candidate
   only, not installed, not wired in; a summary never replaces the
   log. See `~/workspace/goals/llamaxia/files/pegasus-2.0.md`.

Next step after this scaffold: wire the judge (LLM, high confidence only, uncertain = pass), then — only with an explicit go, a cap, and a rail — build the pay stage behind an explicit enable flag.

**Correction — LOCKED IN 2026-11-05:** Phase 1 is 0.00001 SOL (10,000 lamports), NOT 0.0001 SOL. Founder's reason: going 10× faster. Code verified: `PHASES` = 10,000 / 50,000 / 250,000 / 1,250,000 / 6,250,000 lamports, `--status` shows 1e-05 SOL, `--simulate-devnet` simulates 0.00001 SOL. Caps/floors unchanged in SOL. `decisions.jsonl` old 0.0001 entries are write-only history, not edited. Full trajectories: `~/workspace/goals/llamaxia/files/numbers-trajectories-nov5.md`.
