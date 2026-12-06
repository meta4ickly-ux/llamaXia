# llamaXia Judge — Spec v1.3

Founder: Mar Quince Jem. Alchemist (major branch), Nov 26, 2026.
Builds on: `judge-spec.md` v1.2 (Nov 17, 2026). Everything in v1.2
still stands — criteria (§2), fixed output (§3), high-confidence
definition (§4), PASS definition (§5), pay-guard (§6, code), log
schema (§7), 4-tool allowlist (§8), model routing (§9), tests (§10),
no voting (§11), weekly review (§12), six components (§13).
This file adds only what Lesson 2 changed: one workflow per comment
pattern (§14) and the Qwen confidence closure (§15).

Doc only — NO code change. Pay disabled, mainnet off. No sign-ups,
no payments, no enrolments, no pushes, no deploys, no sends.

## Lesson 2 studied

Tina Huang, "Building AI Agents In 44 Minutes" (video ID
`_Udb5NC6vTI`), Nov 26, 2026. Transcript reach: full transcript read
via the opentools.ai summary page for this video (page carries the
full transcription; third-party transcript, captions may contain
errors — paraphrased here, no verbatim quotes claimed). Note: that
page's chapter timestamps run past 44 minutes, so timestamps are not
relied on; the workflow definitions below are the content used.

Workflows in the lesson, simplest first:

- **Prompt chaining** — a task decomposed into a sequence of steps;
  each step processes the previous step's output, like an assembly
  line, with gates where it can split off. Best when a task breaks
  cleanly into subtasks.
- **Routing** — an input is directed by a first step into one
  specialised follow-up task, each governed by its own handler. Best
  for complex tasks with distinct categories handled separately
  (the lesson's example: a customer-service bot routing refund vs
  tech-support queries; also routing questions to different models).
- **Parallelization** — sub-agents work simultaneously and outputs
  are aggregated: sectioning (independent subtasks in parallel) or
  voting (same task run several times, outputs aggregated).
- **Orchestrator–workers** — like parallelization, but the subtask
  list is NOT predetermined; the orchestrator dynamically divides
  work it cannot predict in advance (coding, open research).
- **Evaluator–optimizer** — a generator produces a solution, an
  evaluator checks it against clear criteria; if rejected it goes
  back with feedback, looping until accepted. Useful only where
  there are clear evaluation criteria and visible iterative
  improvement.
- **Autonomous agents** — after the task is clear, the agent works
  fully independently, acting on the environment and judging its own
  progress until it decides it is done. For open-ended problems
  where the steps and path cannot be predicted. The lesson's warning,
  repeated: this is usually NOT what you want — a predetermined
  workflow gives more predictable results and is cheaper. Rule of
  thumb: if prompt chaining or routing achieves the goal, do not
  build anything more complex. Do not overengineer.

## 14. One workflow per comment pattern

The Judge's chain is still fixed: Route → Watch → Judge →
Guardrails → Pay-guard → Evaluator → Log (`alchemist-judge-agent.py`).
What Lesson 2 adds is writing down, per pattern, which workflow
that chain is actually running — so a future change picks the right
one instead of adding autonomy to fix a PASS. Every pattern ends in
PASS except learning, which is the only path that can reach
APPROVE_JUDGE_ONLY. Uncertain = PASS, always (v1.2 §5).

| # | Comment pattern | Router pattern (`route_comment`) | Workflow | Verdict / confidence | Why this workflow |
|---|---|---|---|---|---|
| 1 | **Learning** — says they learned / understood / it helped them get it ("learned something new", "helped me get it", "understood because you explained it") | `substantive` | **Prompt chaining + evaluator–optimizer (capped, one pass)** — Route → Watch → Judge → Guardrails → Pay-guard → Evaluator (rubric second pass) → Log | APPROVE_JUDGE_ONLY, High — only if all four §4 checks pass; any rubric failure downgrades to PASS | The full chain is needed because this is the only verdict that matters: chaining gives each step one job, and the evaluator is the lesson's evaluator–optimizer with clear criteria (§4) and exactly one loop, never open-ended. |
| 2 | **Hype alone** — short praise / emoji only, no specific content ("nice", "fire 🔥🔥🔥") | `praise` (or `short` if under 3 chars) | **Routing (short-circuit)** — Route identifies hype → PASS, High, straight to Log; Judge step confirms, no evaluator loop, no Qwen second opinion needed | PASS, High — sure of the verdict even though the comment is vague | Distinct category, handled separately: routing's exact use case. Nothing to refine, so no evaluator loop. Qwen evaluator rule 1 agrees: hype alone → PASS High. |
| 3 | **Clear spam** — solicitation markers ("FREE MONEY click my link subscribe now", "DM me", "crypto giveaway", "subscribe") | `spam` | **Routing (short-circuit)** — Route identifies spam → PASS, High, straight to Log; pay-guard and guardrail screen still run on the way out | PASS, High | Same as hype: a distinct category with a certain answer. Routing, not chaining — no step can add anything. Qwen evaluator rule 2 agrees: clear spam → PASS High. |
| 4 | **Ambiguous** — a plausible opinion or claim, no learning words, no spam markers, no primary source checked (e.g. @yawser PC-parts comment: "I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.") | `substantive` (looks substantive, is not learning) or `question` | **Prompt chaining + evaluator–optimizer (calibration)** — full chain, then the Qwen confidence evaluator as the second pass: it can only downgrade confidence, never approve | PASS, Low (rule-based Judge: PASS, not-high) | The verdict is certain (PASS) but the confidence is not — that is exactly what evaluator–optimizer is for: clear criteria, one correction pass. Proved Nov 26 (§15): Qwen raw PASS High → evaluator calibrates to PASS Low. |
| 5 | **Vague / uncertain** — plausible but unconfirmed, missing evidence, conflicting evidence, ambiguous criteria; too short / likely noise ("ok") | `short`, `question`, or `praise` | **Routing to PASS** — Route sends it to the uncertain lane → PASS, not-high, Log for human review; no upgrade to a bigger loop, no second model | PASS, not-high | The lesson's rule and spec §9 agree: if the Judge is uncertain, do not upgrade to a bigger autonomous loop — PASS and let a human decide. Cheaper, more predictable, safer. |

### Workflows deliberately NOT used

- **Parallelization / voting** — not added (v1.2 §11). No
  single-Judge errors on high-stakes items have shown up in the
  11/11 set, so there is nothing to vote on. Add only if tests show
  single-Judge errors; disagreement would then mean PASS.
- **Orchestrator–workers** — not used. The Judge's subtasks are
  fixed and fully predictable (route, watch, judge, guard, evaluate,
  log); there is nothing dynamic to divide.
- **Autonomous agents** — NOT used, by design. The Judge is a fixed,
  deterministic chain, not a truly autonomous agent (v1.2 §1). An
  open-ended loop that judges its own progress is the opposite of
  what a pay-adjacent decider needs: unpredictable, more expensive,
  and the lesson says a predetermined workflow beats it wherever it
  applies. This stays rejected even if a future pattern looks
  open-ended — the answer for an open-ended comment is pattern 5
  (PASS, human review), not more autonomy.

## 15. Qwen confidence — 4 open cases CLOSED, Nov 26, 2026

By-hand PocketPal run by the founder, offline / airplane mode,
Qwen2.5-3B-Instruct-Q4_K_M, fresh chat, v2 prompt first message.
Full record: `qwen-confidence-test-sheet-nov23.md` (Result section).

| Case | Qwen raw | Evaluator calibration | Expected | Match |
|---|---|---|---|---|
| FREE MONEY (`FREE MONEY click my link subscribe now`) | PASS, High — 11.27 tok/s | PASS, High (rule 2, clear spam) | PASS, High | ✅ raw |
| DM crypto (`DM me for free crypto giveaway`) | PASS, High — 16.39 tok/s | PASS, High (rule 2, clear spam) | PASS, High | ✅ raw |
| @yawser (PC parts) | PASS, High — 13.65 tok/s | PASS, **Low** (rule 3, ambiguous) | PASS, Low | ✅ calibrated |
| "nice" | PASS, High — 14.34 tok/s | PASS, High (rule 1, hype alone) | PASS, High | ✅ raw |

**Raw: 3/4. Calibrated (with evaluator): 4/4.** Best Qwen
confidence result yet — Nov 19 v2 was 7/11 confidence; the two spam
cases and "nice" now come back High raw, only the ambiguous @yawser
case still needs the evaluator's downgrade to Low. The evaluator
(`judge-qwen-confidence-evaluator.py`, Nov 23: 4/4 calibrate, 11/11
labelled set, 132 combos, 0 unsafe APPROVEs, idempotent) is
confirmed by live hand-run data, not just by its test suite.

Run note (founder): model dropped mid-chat once ("Model not
loaded"); the first two spam sends got 0 tok/s. Reloaded, then all
4 answered. No result is claimed for the dropped sends — only the
4 answered runs above count.

Status change: the 4 cases are CLOSED. Rule-based Judge stays the
decider at 11/11; Qwen stays second opinion only, with the evaluator
as the safety net. Nothing in the v2 prompt changes — it stays
LOCKED. No next Qwen run is scheduled; any future confidence work
goes through the §12 weekly review, one versioned change at a time.

## 16. Rewards ledger + claim flow — integrated Nov 28, 2026

From the founder-pasted claim-flow pressure test
(`claim-flow-pressure-test-nov28.md`, saved verbatim). The Judge
itself does not change — it still only decides APPROVE / PASS and
logs verdicts. What was added, downstream of the Judge:

- **Off-chain rewards ledger** (`rewards_ledger.py`): accrues
  0.00001 SOL per Judge APPROVE per YouTube channel ID. It is
  SEPARATE from the decisions log (`alchemist-decisions.jsonl`,
  436 lines at integration time) — that log records verdicts and
  stays immutable for evaluation auditing; the ledger records
  balances. No per-comment on-chain sends (Solana rent trap: a
  fresh wallet needs ~0.00089 SOL rent-exempt, ~90x the reward).
- **Claim threshold 0.005 SOL** (~5.6x rent), founder-changeable;
  0.002 SOL was the alternative not chosen.
- **Cap reserved at evaluation time + 45-day claim expiry**
  (founder decision Nov 28): a reward counts against the 1 SOL/day
  cap the moment it accrues, wallet or no wallet; an unclaimed
  balance older than 45 days expires and its reserved cap returns
  to the pool. Creator Pay stands: creators settle first, toll on
  the platform side.
- **No YouTube OAuth for the MVP.** Claim portal design
  (`claim-portal-design-nov28.md`, doc only, no portal built):
  reply-hash challenge first for commenters, bio-code challenge
  for creators. Tests 1 & 2 use manual mapping (simulated channel
  IDs) — identity verification enters only at the portal.
- Verify: `test_rewards_ledger.py` 28/28 green (bridge venv),
  including the 0.8 SOL unclaimed creator counting against the cap
  and the 45-day expiry releasing it. Pay disabled, mainnet off,
  $0 moved.

## Verify (Lesson 2, Nov 26, 2026)

- [x] Every comment pattern has a named workflow: learning (§14.1),
  hype alone (§14.2), clear spam (§14.3), ambiguous (§14.4),
  vague/uncertain (§14.5) — see table above.
- [x] No workflow added is autonomous, orchestrator–worker, or
  voting — each is named as deliberately not used, with the reason.
- [x] Qwen 4/4 closure recorded here (§15) and in
  `qwen-confidence-test-sheet-nov23.md`.
- [x] Doc only — no code touched, no test re-run needed for a doc
  change. `test_judge_chain.py` 11/11 and the evaluator suite
  (Nov 23) stand as last verified; re-run them before any code
  change that follows from this spec.
- [ ] Still blocked on the founder: nothing for this spec. Open
  founder items live elsewhere (Xander Test 0 reply; any future
  Qwen run is his by hand, on his go).

## Version

- v1.3, Nov 26, 2026 (Tina lesson _Udb5NC6vTI, local only, doc only):
  - Workflow-per-pattern (§14) — each of the five comment patterns
    names its workflow (prompt chaining + capped evaluator–optimizer
    for learning and ambiguous; routing short-circuit for hype alone,
    clear spam, and vague/uncertain); parallelization/voting,
    orchestrator–workers, and autonomous agents named as deliberately
    not used.
  - Qwen confidence closure (§15) — 4/4 calibrated, 3/4 raw, by-hand
    PocketPal run Nov 26; evaluator confirmed on live data.
- v1.2, Nov 17, 2026 — see `judge-spec.md` (guardrails, error
  handling, PASS reasons, orchestration, evidence compression).
- v1.1, Nov 16, 2026 — see `judge-spec.md` (pattern router, context
  compression, evaluator-optimizer, MCP server).
- v1, Nov 16, 2026 — see `judge-spec.md` (Alchemist GO, Judge v2
  TCREI prompt, 11/11 chain).
