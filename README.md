# llamaXia

Multi-agent LLM systems with automated Solana rewards for YouTube engagement — and a Minecraft break room.

## The system

Three layers, one machine:

1. **Social tipping & engagement bots** — crypto micro-rewards (Solana) distributed to YouTube commenters through automated bots + web wallet infrastructure. A middle layer of Python automation bridges YouTube's API to the chain, since there's no native link between them.
2. **Visual workflow automation** — n8n-powered workflows with pre-built integration nodes for basic LLM chains. The plumbing that turns agent decisions into real actions.
3. **Structured multi-agent operations** — CrewAI-style agent teams running on a linear operational blueprint. A coordinated crew that picks up tasks and gets work done — then kicks back in the Minecraft break room when off the clock.

## Status — verified Nov 28, 2026

- **Judge:** rule-based Judge is the decider — 11/11 on the labelled chain test. Qwen 2.5 3B (local, Razr) is second opinion only. Spec: `bridge/judge-spec-v1.3.md`.
- **Rewards ledger:** SQLite, 67/67 checks. Cap reserved at evaluation, 45-day expiry, claim threshold 0.005 SOL.
- **Tests:** pay-guard 57/57, dedup 42/42, devnet settlement PASSED — 500 APPROVEs × 10,000 lamports settled on devnet, batch CONFIRMED, 500 rows PAID.
- **Pay is disabled, mainnet is off.** $0 real money moved. Nothing moves without the founder's written go.
- **Open decision:** [Issue #1](https://github.com/meta4ickly-ux/llamaXia/issues/1) — step 2 proposal: watch targets and tipping rules (draft, founder's call on each line).

## Code

- `bridge/` — the YouTube → Solana bridge: Watch, Judge, rewards ledger, Solana rail (devnet), tests, Noxcript log language. See `bridge/README.md`.
- [Crocbot X](https://github.com/meta4ickly-ux/crocbot-X) — the self-hosted bot shell for the Judge (separate repo).

## The playlist

The official llamaXia playlist on YouTube — the sound of the build:
https://www.youtube.com/playlist?list=PLCkhxoFgwVbk

First tracks in: Falling In Reverse — "God Is A Weapon (feat. Marilyn Manson)" and Majestic Sounds Radio (24/7 live radio).

## Research directions

- **Next-Concept Modeling (NCM)** — Stanford / Together AI hierarchical generation: sketch first, words last, instead of one token at a time. Interesting for local agent brains because it cuts weight reads (the VRAM bottleneck) instead of just adding compute.
  - Paper: https://arxiv.org/abs/2610.14162
  - Code: https://github.com/HazyResearch/ncm
  - Status: watching, not wired in — the released code is evaluation-only, CUDA-only, and the web-text checkpoint is not usable yet.

## Inspiration

Tina Huang — ex-Meta data scientist, YouTuber, founder of Lonely Octopus. Motto: "Always minimize effort and maximize outcome!" — the same spirit as maxxEFF, and a guide for building the team: minimum effort, maximum outcome.

## Ownership

All rights reserved. Copyright (c) 2026 Jose Marquez / Nox Agency / llamaXia. NOXELS(TM) sealed — see LICENSE and OWNERSHIP.md.

## Status, ENDS, and house rules

Publish: HOLD. Pay: OFF. Nothing in this repo authorizes publishing,
payments, payouts, purchases, or spending; each of those needs the
owner's exact, per-surface go.

- **Creators first.** Creators keep their name, credit, and ownership.
  Credit is recorded before any distribution.
- **Receipts before claims.** Every claim here points to a commit, a
  test run, a dated log entry, or a linked public artifact.
  No receipt, no claim.
- **Dual cannon (Twin Cannon):** Jev = evil/build lane, Pikachu =
  good/counter-check lane, Jem = pilot and only verdict. Jev builds;
  Pikachu independently re-reads the same receipts. Both cannons must
  state the same facts, the same holds, and the same next step before
  anything moves. If they disagree, everything holds — publish HOLD,
  Pay OFF — until Jem decides. Neither cannon is Judge/Pay.
- Current state: see `STATUS.md`. End states required before any
  public move: see `ENDS.md`. MemPalace new-version plan (plan only,
  no migration run): see `docs/MEMPALACE-VNEXT.md`.
- No secrets, private, family, or financial information belongs in
  this repository.
