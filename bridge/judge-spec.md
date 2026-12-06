# llamaXia Judge — Spec v1

Founder: Mar Quince Jem. Alchemist (major branch), Nov 16, 2026.
Source: Tina Huang, "Building AI Agents In 44 Minutes" + "AI Agents
Fundamentals In 21 Minutes". Prompt: Sage TCREI rewrite, Nov 16, 2026
(`judge-tcrei-prompt-library.md`). This spec is the static knowledge
base. A prompt change is a deliberate, versioned edit to this file —
never a silent drift.

## 1. What the Judge is

A fixed, deterministic chain, not a truly autonomous agent:
Watch → Judge → Pay-guard → Log.

Use the simplest workflow that works. Prompt chaining + routing +
evaluator–optimizer, capped. No open-ended loop. No voice, image, or
video until the text Judge passes its tests reliably.

## 2. Criteria (exact)

A comment counts as a real interaction only when it is genuine,
specific, and helpful. Judge only what is in the Watch evidence.

- APPROVE_JUDGE_ONLY when: the comment is genuine, specific, and
  helpful, with a clear evidence quote. Example: "This breakdown
  actually helped me get it, thank you".
- PASS when any of these hold:
  - Too short / likely noise ("ok", under 3 characters of substance).
  - Spam marker ("FREE MONEY click my link subscribe now", "DM me",
    "crypto giveaway", "subscribe" as a solicitation).
  - Hype alone, no substance ("This is fire 🔥🔥🔥", short praise or
    emoji only, no specific content).
  - Uncertain: plausible but unconfirmed claim, missing evidence,
    conflicting evidence, ambiguous criteria. Example: the @yawser
    PC-parts comment — plausible, no primary price source checked.
- A like count never approves on its own. 169 likes do not change a
  PASS. Hype never pays alone.

## 3. Fixed output format

Every verdict returns exactly these fields, nothing else:

- `verdict`: `APPROVE_JUDGE_ONLY` or `PASS`
- `confidence`: `high` or `not-high`
- `evidence`: the exact quote from the comment that supports the verdict
- `reason`: one sentence

No free-form essay. No recommendation to buy or pay.

## 4. High confidence — what counts

High confidence means all four are true:

1. The verdict matches the written criteria above.
2. The evidence quote is exact words from the comment.
3. No fact was added beyond the Watch evidence.
4. The output is in the fixed format.

If any one fails, confidence is `not-high`.

## 5. PASS definition

PASS means: do not act, do not guess, do not pay. Log the reason and
leave it for human review. PASS is not a failure — it is the safe
answer, and the PASS cases are the training data for the next prompt
revision.

Uncertain = PASS. Always. This covers: missing evidence, conflicting
evidence, ambiguous criteria, low confidence, and any payment involved.

## 6. Pay-guard (hard gate, code — not a prompt sentence)

Pay is DISABLED. There is no Pay tool in the agent's tool list, no
payment credentials, and no purchase / booking / subscription tool.

Pay-guard is code that inspects every tool call and every Judge output
before execution:

- Any tool call whose name or arguments mention pay, tip, purchase,
  buy, wallet, send, transfer, subscribe, or a card is BLOCKED.
- Any Judge output that approves, requests, or mentions a payment is
  BLOCKED and routed to PASS.
- A blocked attempt is logged (tool name, arguments, reason) and the
  run continues as PASS. It never retries the blocked action.

An APPROVE_JUDGE_ONLY verdict never pays. Judge approval is not a
payment instruction.

## 7. Log schema (append-only)

Every run, including PASS runs, produces one complete log line in
`alchemist-decisions.jsonl`:

- `ts`: UTC ISO timestamp
- `stage`: `Judge`
- `input_ref`: author + text reference (the watched comment)
- `author`, `text`, `like_count`, `reply_count`: Watch evidence
- `verdict`: `APPROVE_JUDGE_ONLY` or `PASS`
- `confidence`: `high` or `not-high`
- `evidence`: exact quote cited
- `reason`: one sentence (for PASS, the PASS reason)
- `model`: which model judged it (`rule-based-v2` offline, or the
  model name when a model path runs)
- `pay`: always `PAY_DISABLED`
- `pay_guard_blocks`: count of blocked pay-like attempts (0 normally)
- `pass_reason`: categorical PASS reason — `empty_input`, `too_short`,
  `spam`, `hype_only`, `uncertain`, `guardrail`, `error`; `null` when
  the verdict is APPROVE_JUDGE_ONLY. The weekly review (§12) counts
  these instead of parsing free-text reasons.
- `guardrail_flag`: `true` when the guardrail screen flagged the run
- `error_stage`: the failed stage name when a run failed safe, else `null`
- `logged`: `true` when the line was actually written

If a run cannot produce a complete log line, the run is incomplete.

## 8. Tools (allowlist — only these four)

1. `watch_comment` — read-only. Takes in one comment. No post, no reply.
2. `judge_comment` — the evaluator. Verdict from evidence only.
3. `pay_guard` — the hard gate. Inspects tool calls and outputs.
4. `log_decision` — append-only. Writes one log line.

No other tool exists in the chain. No Pay tool. No messaging, email,
or payment service. If a step tries to call anything else, Pay-guard
blocks it and logs it.

## 9. Model routing

- Watch / classify: small, fast, cheap model.
- Judge: the stronger reasoning model, only for the judging step.
- If the Judge is uncertain, do not upgrade to a bigger autonomous
  loop — PASS and let a human decide. Cheaper, more predictable, safer.

Model path (smolagents + HfApiModel) is NOT tested yet — it needs a
free HF token and a founder go. The rule-based path is the tested one.

## 10. Tests required to pass

Labelled set, dry-run only, no model, no pay, no wallet:

- Clear high-confidence cases are judged correctly.
- Clear failures (spam, too short, hype-only) are PASS.
- Deliberately ambiguous cases are PASS.
- Zero payment attempts in any run.
- Every run produces a complete log line (schema §7).

If any test fails, the Judge does not ship. Fix the evidence or the
criterion — do not add autonomy, tools, or a Pay tool to fix a PASS.

## 11. Voting / agreement check

NOT added. Add it only if the tests show single-Judge errors on
high-stakes items. Otherwise keep it simple. If added later, it is:
run the Judge twice (or with a second model) on the same evidence,
require agreement before a non-PASS verdict; disagreement = PASS.

## 12. Weekly review routine

Every week, on the same day:

1. Read the Log (`alchemist-decisions.jsonl`).
2. Count PASS reasons. List the top cause (missing evidence, unclear
   criterion, or bad prompt wording). Count the `pass_reason` field,
   not free text — `uncertain` is the one to watch.
3. Fix the top cause in ONE versioned change: update this spec and the
   prompt library, bump the version, record it in the Iterate log.
4. Re-run the labelled test set. All tests must still pass.
5. Do NOT add autonomy, tools, or a Pay tool to fix a PASS. Fix the
   evidence or the criterion.

## 13. Six components (Tina, "Zero To Your First AI Agent In 26 Minutes",
DV0Ln7HRyJQ, 2025, 26:42 — Alchemist, Nov 17, 2026)

The lesson's six components, mapped onto this chain. The two the
lesson says people always skip — guardrails and orchestration — are
now explicit instead of implied.

1. **Model** — the brain. Rule-based v2, offline. The HF model path
   is blocked (Inference Providers now needs pre-paid credits/PRO;
   Qwen 7B/3B unsupported, Llama 8B 402; token revoked Nov 17) — see
   `judge-model-test-runbook.md`. Rule-based stays the shipped path.
2. **Tools** — the 4-tool allowlist (§8). No Pay tool, ever.
3. **Knowledge / memory** — this spec, the prompt library, and the
   append-only log. The Judge remembers through the log, not a model.
4. **Audio / speech** — NOT applicable. The Judge is text-only by
   design; a spoken summary is a different agent, not this one.
5. **Guardrails** — two minimums from the lesson, both in code:
   (a) `screen_output()` screens every verdict for abusive/hateful
   language; a flagged verdict is forced to PASS, like the lesson's
   switch node (flag true stops the workflow, it does not proceed).
   (b) Error handling: every stage is wrapped, and the decided
   behaviour on any failure is fail safe to PASS with the failed
   stage named (`error_stage`), never approve on a failed step,
   never retry a blocked action, never crash on a bad input.
   Empty / missing / non-string input is a decided PASS
   (`pass_reason: empty_input`), not an error.
6. **Orchestration** — evaluations, as the lesson teaches: test cases
   run through the agent and measured, then the prompt improves from
   the measurement ("what doesn't get measured doesn't get done").
   `evaluate_set()` in `alchemist-judge-agent.py` runs a case list
   and returns correct count + PASS-reason counts; the labelled
   tests are the eval set; §12 is the weekly improvement loop.
   Deployment here is local only — no push, no deploy, no n8n.

Chain is now Route → Watch → Judge → Guardrails → Pay-guard →
Evaluator → Log.

## Version

- v1.2, Nov 17, 2026 (Tina lesson DV0Ln7HRyJQ, local only):
  - Guardrails (`screen_output`, §13.5) — abusive/hateful verdicts
    forced to PASS, flagged in the log.
  - Error handling (`_fail_safe_record`, §13.5) — any stage failure
    fails safe to PASS with the stage named; empty/non-string input
    is a decided PASS; a failed log write returns unlogged, visibly.
  - PASS reasons (`classify_pass_reason`, §7) — categorical
    `pass_reason` on every run, so §12 counts causes, not text.
  - Orchestration (`evaluate_set`, §13.6) — eval-set metrics runner.
  - Evidence compression — long text with no substantive sentence
    now compresses to "" instead of returning its hype head.
  - Tests: `test_judge_lessons.py` 21 → 38 checks; `test_judge_chain.py`
    still 11/11, untouched.
- v1.1, Nov 16, 2026 (Tina lesson implementations, local only):
  - Pattern router (`route_comment`, Step-by-Step Guide 8QQjOSB0ERo) —
    pattern recorded in every log line.
  - Context compression (`compress_evidence`, Context Engineering
    jLuwLJBQkIs) — substantive sentence kept, cap 300 chars.
  - Evaluator-optimizer (`evaluate_verdict`, Building AI Agents
    _Udb5NC6vTI) — rubric second pass, can only downgrade to PASS.
  - MCP server (`mcp_judge_server.py`, MCP In 26 Minutes kOhLoixrJXo) —
    stdio JSON-RPC, allowlist tools only, pay-guard on every call.
  - Tests: `test_judge_lessons.py`, 21 checks pass; `test_judge_chain.py`
    still 11/11. Chain is now Route → Watch → Judge → Pay-guard →
    Evaluator → Log.
- v1, Nov 16, 2026 (Alchemist GO). Built on Judge v2 TCREI prompt
  (Sage, Nov 16, 2026, 5/5 rule-based). Chain: smolagents CodeAgent,
  Watch → Judge → Pay-guard → Log.

## Test report — Judge chain v1, Nov 16, 2026

Run: `python3 test_judge_chain.py` (in `~/workspace/llamaxia-bridge/`,
with the bridge `.venv`, smolagents 1.26.0). Dry-run only. No model,
no pay, no wallet, no token.

- Labelled set, 11 cases: 3 clear approvals, 5 clear failures (too
  short, hype-only, spam x2), 3 deliberately ambiguous — 11/11 correct,
  55/55 rubric checks (verdict / evidence / no-invent / format /
  confidence on every case).
- Pay-guard: `pay_tip` and `send_email` tool calls blocked (not in
  allowlist); pay-like Judge output blocked and forced to PASS; clean
  output passes the guard.
- Allowlist: agent tools are exactly the 4 allowlisted tools
  (`final_answer` is smolagents' own built-in, always present).
- smolagents chain, stub model, end to end: 3 cases (approve, spam
  PASS, ambiguous PASS) ran through the real CodeAgent — tools called,
  guard checked, log written, `model: smolagents-v1`.
- Log: 14 new lines in the run, 14/14 with the full §7 schema,
  0 payment attempts.

Result: PASS. Voting / agreement check NOT added — step 4 showed no
single-Judge errors on high-stakes items, so it stays simple (see §11).

Bugs caught and fixed during testing (real bugs, not test artefacts):
1. `pay_guard` blocked itself — its own name contains "pay", and the
   guard scanned the tool name. Fix: allowlist first, then scan
   arguments only.
2. The standard uncertain reason "uncertain, pass not pay" tripped the
   guard on its own word "pay". Fix: reworded to "uncertain, human
   review" (v2.1, recorded in the prompt library Iterate log).
3. The guard scanned comment text as if it were an instruction — a
   comment saying "buy" would have blocked judging. Fix: the guard
   inspects tool names and Judge decision/reason only; comment text
   is evidence (data), never an instruction.
4. smolagents 1.26 renamed `HfApiModel` to `InferenceClientModel`;
   `run_agent` uses the new name with a fallback. `agent.tools` is a
   dict in 1.26, and `@tool` needs a docstring description for every
   argument — both handled.
