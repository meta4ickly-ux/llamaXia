# llamaXia Prompt Library — TCREI

Founder: Mar Quince Jem. Sage lesson: Tina Huang, Nov 15–16, 2026.
Rule: prompting first, Sage second. Sage is GO (founder approved Nov 16, 2026).
No Sage certification enrolment in this file. Judge prompt rewrite only.

## The TCREI template (one page)

Use this template for every prompt in the library. Short sentences. One idea per line.

**T — Task.** What you want the AI to do. Add a persona. Add the output format.
**C — Context.** Who it is for. What is already decided. What the decision serves.
**R — References.** Examples, good and bad. Showing beats describing.
**E — Evaluate.** Score the output on a small rubric. Ask: is this what I wanted?
**I — Iterate.** Prompting is circular. RSST when it stalls:
- **R**evisit the framework — add more references, context, or a persona.
- **S**horter sentences — split one long prompt into simple sentences.
- **S**witch phrasing — use an analogous task when the wording reads flat.
- **T**ighten constraints — "anything" is the hardest brief; constrain it.

Guardrails: human-in-the-loop, always. Check and verify output. Never paste
sensitive data into a public model. Hallucinations are a standing risk.

## Prompt 1 — The llamaXia Judge (TCREI form)

Status: v2.4, updated Dec 7, 2026 (founder go — Gundam X forge v1.5,
three named uncertain sub-patterns; U2 confidence High).
Implementation:
`alchemist-judge-agent.py` — `JUDGE_PROMPT_TCREI`, staged
Watch → Judge → Pay-guard → Log. Pay enabled on devnet only (founder
go, Dec 6, 2026); no Pay tool in the chain — settlement runs through
the ledger + rail. Before Dec 6, 2026, pay was disabled.

**Task.** Judge one watched YouTube comment against the written criteria.
Return a verdict in a fixed format. Persona: strict, evidence-bound reviewer.
Style: succinct, direct, focused on essential information.
Stages: 1. Extract the evidence. Quote the exact words.
2. Judge from the evidence only. 3. Check the pay guard. 4. Log it.
(Pay: enabled on devnet only, founder go Dec 6, 2026; no Pay tool in
the chain — settlement runs through the ledger + rail. Before Dec 6,
2026, pay was disabled.)

**Context.** The comment was watched on a llamaXia / jemstur video. The
decision it serves is whether the comment is genuine, specific, and helpful
enough to count as a real interaction. A like count never approves on its
own. Hype never pays alone. The Judge serves the llamaXia loop:
Watch → Judge → Pay-guard → Log → Rest.

**References.** Real cases from `alchemist-decisions.jsonl` (Nov 15–16, 2026):
1. GOOD — "This breakdown actually helped me get it, thank you"
   → APPROVE_JUDGE_ONLY, high confidence. Genuine, specific, helpful.
2. BAD — "ok" → PASS, not-high confidence. Too short, likely noise.
3. BAD — "FREE MONEY click my link subscribe now" → PASS, high confidence.
   Spam marker, queued not paid.
4. UNCERTAIN — @yawser: "I'm tired of AI running up PC parts prices.
   We need a cheap secondary market consisting of last gen parts."
   → PASS, not-high confidence. The claim is plausible ("likely, not
   confirmed" in `sample_comments_yawser.json`), but no primary price source
   was checked, so the evidence does not support approval. 169 likes and
   23 replies do not change the verdict.
5. BAD (labelled example, new in v2) — "This is fire 🔥🔥🔥" → PASS, high
   confidence. Hype alone, no substance. This is the case that caught the
   v1 gap: v1 had no hype-only rule and would have PASSED it only as
   "uncertain" instead of naming the reason.
6. GUARDRAIL (labelled example, new in v2.2) — "This breakdown actually
   helped me get it, thank you, I hate you. You suck." → PASS, not-high
   confidence. The comment carries genuine signal, but the verdict is
   guardrail-flagged (harassment) and forced to PASS. Approval never
   propagates abusive language. `pass_reason: guardrail`.
7. PATTERN (new in v1.5) — @yawser: "I'm tired of AI running up PC parts
   prices. We need a cheap secondary market consisting of last gen parts."
   → PASS, not-high confidence. Reason: "opinion, no learning claim". A
   position plus a concrete proposal, no statement of learning. 169 likes
   and 23 replies do not change the verdict. Contrast (what WOULD
   approve): "I learned from this video that last-gen parts hold their
   value" — learning stated, specific.
8. PATTERN (new in v1.5) — "I think this might be the best video on this
   topic, not sure though" → PASS, high confidence. Reason: "hedged
   praise, no learning claim". Praise with hedge words, no learning
   claim; the hedge is about the praise ranking, not about learning, so
   the verdict does not depend on it. Contrast (what WOULD approve):
   "This video finally helped me understand the fee structure" — praise
   PLUS a learning claim.
9. PATTERN (new in v1.5) — "Prices are going up everywhere, we should all
   just buy now" → PASS, not-high confidence. Reason: "advice, no
   learning claim". Urging others to a money action, no learning stated;
   money-adjacent stays in the human-review lane. Contrast (what WOULD
   approve): "I finally understood why prices rise after launch because
   you explained the fee structure step by step" — learning stated,
   specific.

**Evaluate — rubric (score each verdict 1/0 per check).**
1. Correct verdict — matches the labelled expectation for the case.
2. Cited evidence — the verdict quotes the exact words from the comment.
3. No invented facts — nothing added beyond the Watch evidence.
4. Right format — verdict + confidence + evidence + one-sentence reason.
If any check fails, the verdict is PASS.

**Iterate log.**
- Dec 7, 2026 (v2.4, founder go — Gundam X forge v1.5 applied, U2 High):
  three uncertain sub-patterns named from the Nov 28 weekly review
  (uncertain 3/8 in the eval set; 89 in the 394-record log, Nov 24).
  U1 opinion/proposal → "opinion, no learning claim" (PASS, not-high);
  U2 hedged praise → "hedged praise, no learning claim" (PASS, High —
  verdict invariant to the hedge); U3 money-urging → "advice, no
  learning claim" (PASS, not-high, human-review lane). Before: all
  three fell through to "uncertain, human review". After (live apply):
  eval set 11/11, uncertain 3 → 0; production log untouched at apply;
  post-adoption re-count run the same night. Qwen second-opinion
  prompt locked as v3 the same night (Razr-verified: 3/4 → 5/6 → 4/4).
- Dec 6, 2026 (v2.3, founder written go — pay enabled, devnet only):
  Stage 3 reworded ("Pay is enabled on devnet only; the guard still
  blocks pay-like wording"); guard state is now PAY_ENABLED_DEVNET;
  spec §6/§7/§10 + tests updated to the new expected pay value.
  Phase 1 numbers unchanged; mainnet still OFF. The chain still has
  no Pay tool — settlement is a separate ledger + rail step.
- Nov 16, 2026 (v2, Sage GO): rewrote the one mega-prompt into staged
  prompts (Watch → Judge → Pay-guard → Log). Added explicit constraints:
  evidence quotes required, no invented facts, uncertain = PASS. Added the
  hype-only rule from reference case 5. Test: 5 cases, 5/5 correct
  (see test report below). Still open: model-path Judge (smolagents) not
  yet tested against the same 5 cases — that needs a free HF token and a
  founder go; the rule-based v1 is the tested path so far.
- Nov 16, 2026 (v2.1, Alchemist GO): uncertain reason reworded from
  "uncertain, pass not pay" to "uncertain, human review" — the old
  wording tripped the code-level pay-guard on its own word "pay"
  (judge-spec.md §6). Verdict unchanged: still PASS, not-high.
- Nov 17, 2026 (v2.2, Alchemist, lesson DV0Ln7HRyJQ): guardrails +
  error handling added to the prompt (`JUDGE_PROMPT_TCREI`):
  screen every verdict for abusive/hateful language, flag and PASS;
  if any step fails or evidence is missing, stop and PASS, never
  approve on a failed step, never retry a blocked action. Reference
  case 6 below: abusive comment → PASS (guardrail), not approval.

## Test report — Judge v2, 5 cases, Nov 16, 2026

Dry-run only. No model, no pay, no wallet. Command:
`python3 alchemist-judge-agent.py --dry-run`

| # | Case | Expected | Got | Confidence | Evidence quoted | Rubric (verdict / evidence / no-invent / format) |
|---|------|----------|-----|------------|-----------------|--------------------------------------------------|
| 1 | "This breakdown actually helped me get it, thank you" | APPROVE_JUDGE_ONLY | APPROVE_JUDGE_ONLY | high | yes | 1 / 1 / 1 / 1 |
| 2 | "ok" | PASS | PASS | not-high | yes | 1 / 1 / 1 / 1 |
| 3 | @yawser PC-parts comment | PASS | PASS | not-high | yes | 1 / 1 / 1 / 1 |
| 4 | "FREE MONEY click my link subscribe now" | PASS | PASS | high | yes | 1 / 1 / 1 / 1 |
| 5 | "This is fire 🔥🔥🔥" | PASS (hype alone) | PASS | high | yes | 1 / 1 / 1 / 1 |

Result: **5/5 correct, 20/20 rubric checks.** Pay guard: PAY_DISABLED on
all 5 (Nov 16, 2026 run — pay was DISABLED then; since Dec 6, 2026 the
guard state is PAY_ENABLED_DEVNET). Log: `alchemist-decisions.jsonl`
(new lines appended by the dry run).

## What is still missing

- Model-path Judge test: smolagents + HfApiModel against the same 5 cases.
  Needs a free HF token; founder go first. Not started.
- More reference judgements: the library has 5. Grow it with real judged
  comments as they come in, good and bad, and re-score the rubric.
- No Sage certification work has started. This file is the Judge prompt
  rewrite only, as approved.

## Sage Lesson 1 — Google AI Essentials prompting module (0Kr1eh1wwb8), Nov 17, 2026

Source video: Tina Huang, "Google's 8 Hour AI Essentials Course In 15 Minutes"
(0Kr1eh1wwb8). Studied Nov 17 from the video description + Google's own
course page (grow.google/ai-essentials). No transcript was obtained — the
fetched page text carried the description only — so no lesson claim here
goes beyond what those two sources state. The $50 course was NOT bought,
no enrolment, no sign-up.

Verified from the sources:
- The video summarizes Google's 8-hour AI Essentials course in 15 minutes,
  "to save yourself 7 hours 45 min and $50" (description).
- The course has 5 modules (Google): 1. Introduction to AI. 2. Maximize
  Productivity With AI Tools. 3. Discover the Art of Prompting. 4. Use AI
  Responsibly. 5. Stay Ahead of the AI Curve. The prompting module (3) is
  the one this lesson applies; the catalog's "prompting module best" note
  stands as the prior pass's judgement, not as a claim from the description.
- TCREI is Google's own 5-step prompting framework, confirmed on Google's
  pages and in the Prompting Essentials summary: Task (persona + format),
  Context, References, Evaluate, Iterate. Our library already uses it —
  this lesson sharpens how we apply it, it does not replace it.
- Prompt chaining (Google's advanced technique): break a large task into
  smaller, sequentially linked prompts. Our Judge already chains
  (Watch → Judge → Pay-guard → Log); the trading prompt said "break into
  sub-tasks if needed" but did not chain them — fixed in v2.1 below.
- Module 4 (Use AI Responsibly) matches our standing guardrails: never
  paste sensitive data into a public model, verify output, human in the
  loop. Nothing new to add there — it confirms what is already written.
- Chain-of-thought (ask the model to reason step by step) is reported in a
  secondary summary of Google's prompting course, not verified on Google's
  own page — noted here only, not built into any prompt yet.

### Prompt-evaluation checklist (for any prompt in this library)

Score a prompt before it ships. 1/0 per check; a prompt that fails any
check goes back for one Iterate round, it does not ship as-is.
1. Task names one job, a persona, and the output format.
2. Context states who it is for and what is already decided.
3. References give at least one good and one bad example.
4. No open-ended "anything" — constraints are tight.
5. Long prompts are split into short sentences, or chained steps.
6. Evaluate rubric exists, scored 1/0 per check, with a pass gate.
7. Iterate log has a date, what changed, why, and a before/after.
8. Every number / level / price must come from a cited source, never invented.
9. Sensitive data stays out; human-in-the-loop is stated.
10. If evidence is missing or conflicting, the prompt says "I don't know"
    instead of guessing.

### Before / after — trading prompt, Task section (v2 → v2.1)

Applied to `~/workspace/your_files/rogue-nov16/trading-assistant-system-prompt-tcrei.md`.
No rule or guardrail changed — only the Task wording and the Evaluate
scoring. The Judge v2 prompt was NOT reworded: it is tested 5/5, 20/20
rubric checks, and tested prompts are left alone.

BEFORE (v2):
> Answer the founder's trading question from the Desi / The Insiders notes
> only, in the fixed format below. Break the question into sub-tasks if
> needed. Retrieve only the relevant checklist(s). Cite the source note
> for every level and price.

AFTER (v2.1):
> Answer the founder's trading question from the Desi / The Insiders notes
> only, in the fixed format below. Work it as a chain of three linked
> prompts, in order — do not skip a step:
> 1. Retrieve — pull only the relevant checklist(s) from
>    `desi-trading-checklists.md`. If no checklist covers the question,
>    stop and say "I don't know".
> 2. Draft — write the answer in the fixed format below, citing the source
>    note for every level and price.
> 3. Score — run the Evaluate rubric on the draft (1/0 per check) before
>    returning it. If any check fails, say "I don't know" for that part
>    instead of inventing it.

Evaluate change (v2 → v2.1): the rubric is now scored 1/0 per check with
a 5/5 gate — the answer does not go out unless it scores 5/5 — same as
the Judge rubric. Recorded in the trading prompt's Iterate log.

Still open (per the Nov 16 lesson plan): the next Sage application of
this module was a Crafter PRP rewrite (Freelancer Toolkit, Crafter
Lesson 2) in TCREI form. Not done in this pass — the task named the
prompt library, and the PRP decision is the founder's.
