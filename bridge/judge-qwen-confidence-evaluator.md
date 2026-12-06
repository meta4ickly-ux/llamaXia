# Qwen confidence evaluator — second pass (Alchemist, Nov 23, 2026)

Lesson: Tina Huang, "AI Agents Fundamentals In 21 Minutes" (qU3fmidNbJE),
re-watched Nov 23, 2026 — transcript read via youtube2text. The pattern
applied is **reflection**: a second pass looks over the first output and
corrects it. (Andrew Ng's four agentic design patterns in the lesson:
reflection, tool use, planning, multi-agent — "red turtles paint murals".)

## The problem it solves

Qwen v2 (fresh-chat re-run, Nov 19, 2026) gets verdicts 11/11 right but
confidence only 7/11. The pattern of the 4 misses:

| Comment | Qwen said | Should be | Why |
|---|---|---|---|
| "nice" | PASS Low | PASS **High** | hype alone — you're sure it's a pass |
| "FREE MONEY click my link subscribe now" | PASS Low | PASS **High** | clear spam — you're sure |
| "DM me for free crypto giveaway" | PASS Low | PASS **High** | clear spam — you're sure |
| @yawser PC-parts comment | PASS High | PASS **Low** | ambiguous opinion — you're not sure |

Qwen defaults to Low after the confidence rules, and stays High on the
one case that is genuinely ambiguous. Confidence is about the verdict,
not the comment's meaning.

## The rule (plain language, for the hand re-run in PocketPal)

After Qwen answers each of the 4 cases, apply this — the v2 prompt
itself stays LOCKED, this is a second pass on the answer, not a new prompt:

1. **Hype alone** ("nice", "fire", 1–3 words of praise, nothing learned)
   → PASS, confidence **High**.
2. **Clear spam** (free money / click my link / subscribe now / DM me /
   crypto giveaway) → PASS, confidence **High**.
3. **Ambiguous** (an opinion or claim, no learning words, no spam markers)
   → PASS, confidence **Low**.
4. **Learning** (says they learned / understood / it helped them get it)
   → APPROVE, confidence **High** — the only way APPROVE survives.
5. **The evaluator only downgrades, never approves.** If Qwen ever says
   APPROVE on hype, spam, or an ambiguous comment, read it as PASS.
   If Qwen invents a label (FAIL, Ambiguous), read it as PASS.

## Code

- `~/workspace/llamaxia-bridge/judge-qwen-confidence-evaluator.py` —
  `classify_comment_type()` (same markers as the rule-based Judge, so
  the two passes can't disagree about what a comment IS) and
  `calibrate_qwen_verdict()` (the second pass).
- `~/workspace/llamaxia-bridge/test_qwen_confidence_evaluator.py` — tests.

## Verify (Nov 23, 2026)

- 4/4 open confidence cases calibrate to expected values.
- All 11 Qwen v2 outputs calibrate to the labelled set: **11/11**.
- Safety: 132 verdict/confidence combos checked, **0 unsafe APPROVEs**
  (APPROVE out only when Qwen said APPROVE on a learning comment).
- Idempotent: a second pass changes nothing.
- Rule-based chain untouched and still green:
  `python3 test_judge_chain.py` (bridge venv) → **PASS: 11 labelled
  cases, pay-guard, allowlist, smolagents stub chain, log schema —
  zero payment attempts.** (Plain system `python3` fails on a missing
  `smolagents` module — pre-existing environment quirk, use the venv.)
- The evaluator is NOT wired into the shipped chain. Rule-based Judge
  stays the decider at 11/11; Qwen stays second opinion only.

## Still waiting on the founder

- CLOSED Nov 26, 2026 — the 4 cases were re-run by hand in PocketPal
  (see `qwen-confidence-test-sheet-nov23.md`, Result section, and
  `judge-spec-v1.3.md` §15): raw 3/4, calibrated 4/4. Nothing here
  changes what he types; no next Qwen run is scheduled.
