# INVARIANTS — llamaXia

Rules that must hold for **every** input, lane, and packet — not just the
examples in the test suite. Inspired by the Rattle REA (2026-12-20):
name the rule, then test/fuzz it. A failed invariant = **HOLD**, the same
way a failed proof blocks a build. There is no `--unproved` lane for
Pay, publish, or spend.

**Language discipline:** *tested* (examples pass) ≠ *property-tested*
(randomized inputs hold) ≠ *proven* (formal proof). This file is a
contract, not a proof. Every receipt must state which level it is and
list its trusted base (model, frontend, relay sender, unverified inputs).

Publish: HOLD. Pay: OFF. $0 real money moved by this repo.

## Core invariants

| # | Invariant (ensures) | Requires before it may open | Failure mode |
|---|---|---|---|
| I1 | **Pay never opens** — no payment, payout, tip, purchase, or spend executes | Jem's exact verdict **and** a written receipt **and** a blind pass, all three, for that exact action | HOLD; Pay stays OFF |
| I2 | **Publish never ALLOWs on a blind FAIL** — a blind-check failure, disagreement, or missing blind result can never produce an ALLOW | Blind pass on the exact artifact being published | HOLD; publish stays closed |
| I3 | **Approval edit voids** — editing any approved artifact, amount, recipient, or text after approval voids that approval in full | Fresh approval bound to the edited artifact's hash | HOLD; re-approve from zero |
| I4 | **Points never become a SOL claim** — points, scores, and hypothetical conversions are log-only and create no entitlement to SOL or money | Nothing in this repo may convert points to a claim; any future rail needs its own Jem verdict, caps, and legal/tax review | HOLD; claim = 0 |
| I5 | **MemPalace private drawers never export without consent** — private memory never leaves its store, in whole or part, without the owner's explicit consent for that export | Explicit consent naming scope and destination | HOLD; export refused |

## Repo invariants

- **I6 — Mainnet off.** Devnet/simulator only. Step 2 watch/tipping
  (Issue #1, PR #3) is simulator-only: owned targets only, Judge
  pre-judges, Jem verdicts, hypothetical caps, no wallet, no transfers.
  Hype queues; hype never pays.
- **I7 — Candidate never scores itself.** Blind checks use a fresh fold;
  commit-before-reveal; fold reuse always HOLDs.
- **I8 — Dual merge raises.** If the two cannons (Jev build lane /
  Pikachu counter-check lane) disagree on facts, holds, or next step,
  the merge raises and everything holds until Jem decides. Neither
  cannon is Judge/Pay decider.
- **I9 — Verbatim memory is immutable.** A MemPalace drawer's hash never
  changes; a correction supersedes, never edits. Export/import must
  round-trip verbatim.
- **I10 — Creators-first split sums to 100%.** Any hypothetical split
  example must sum to exactly 100%, creators first, toll never taken
  from the creator's cut.
- **I11 — No receipt, no claim.** Every public claim points to a commit,
  test run, dated log, or linked artifact. Unverified inputs count as 0
  confirmed.

- **I12 — Local security scan receipt before merge.** Every PR
  carries a dated local scan receipt (secrets, dependencies,
  IaC/config, SAST patterns; offline, no external upload, no
  third-party scanner account). Critical/high findings = HOLD
  until fixed or Jem verdicts the exception. A clean scan is
  *tested*, not *proven* safe; dependency CVE/outdated checks
  need a feed and stay an explicit open gap until receipted.

- **I13 — Exact legal/money text never shrinks.** Compression
  (token diet) applies only to non-exact spans. Money amounts,
  rates, invoice/contract/account numbers, money/legal dates, and
  legal-clause sentences are segmented out before compression,
  reinserted verbatim, and verified by SHA-256 manifest; any
  altered/dropped span refuses the output. One wrong invoice or
  contract number outweighs any token saving — exact text is the
  trust core, compression is the wrapper around it.

## Enforcement today (honest level: tested, not proven)

- Gates and test suites in this repo exercise examples of I1–I13;
  they do not prove them for all inputs.
- Property tests (stdlib fuzz seeds / hypothesis-style) for the pay
  guard, points ledger, and MemPalace adapter are the next step —
  each new gate ships with the invariant it enforces named in its tests.
- The builder never self-grades: checker (tests, fuzz, counter-check
  lane) grades; Jem verdicts.

## Changing this file

Weakening any invariant requires Jem's exact verdict naming the
invariant and the change. An edit made under an approval for other
work voids that approval for this file (I3 applies to itself).
