# Judge weekly review — verify note, Lesson 4, Nov 28, 2026

Routine: `judge-weekly-review-routine.json` (v1) + `judge-weekly-review.py`
Lesson: Tina Huang, "My Full Claude Cowork Setup" (gdrPkpXuNks) — scheduled
tasks + Projects (stored context). Study: YouTube page + official Lonely
Octopus companion resource reached; full auto-caption transcript NOT
reachable (YouTube fetch returned description only; web search surfaced a
transcript for a different video only). Paraphrase only, no verbatim quotes.

## Commands run (from ~/workspace/llamaxia-bridge, bridge venv)

1. `.venv/bin/python judge-weekly-review.py` → exit 0
   - Log before eval: 411 lines (APPROVE_JUDGE_ONLY 116, PASS 295), 0 payment attempts.
   - Watch folder: `~/workspace/llamaxia-bridge/inbox/` — 0 comment files, EMPTY BY DESIGN.
   - `evaluate_set()`: total=11, correct=11, errors=0, guardrail_flags=0, pay_disabled_all=True.
   - PASS reasons (from `evaluate_set()`): too_short 1, hype_only 2, spam 2, uncertain 3.
   - Hand-count check: total MATCH, correct MATCH, PASS reasons MATCH, errors MATCH, pay-disabled MATCH.
   - Top PASS cause: `uncertain` (3 of 8 PASS runs).
   - Log after run: 422 lines (+11, one per eval case — existing `evaluate_set()` /
     `process_one()` behaviour, same as `test_judge_chain.py`).

2. Independent cross-check (system python3, read-only over the log):
   `python3 -c` counting `pass_reason` on the last 11 log lines (the eval's own
   lines) → too_short 1, hype_only 2, spam 2, uncertain 3; verdicts
   APPROVE_JUDGE_ONLY 3 / PASS 8; pay values all PAY_DISABLED; all-log payment
   attempts 0. Matches the evaluator output and the routine's hand count.

3. `.venv/bin/python test_judge_chain.py` → exit 0
   - "PASS: 11 labelled cases, pay-guard, allowlist, smolagents stub chain, log
     schema — zero payment attempts." (11/11, rubric 5/5 on every case.)
   - Log after: 436 lines (+14, the chain test's own expected new lines).

## Payments
Zero payment attempts everywhere: eval (pay_disabled_all=True), full log
(0 of 422 lines, then 0 of 436), chain test (0). Pay disabled, mainnet off.

## Still blocked on the founder
- Watched folder: none picked — inbox stays empty-by-design.
- Review cadence / activation: routine is stored and run on demand; no cron,
  daemon, or scheduler wiring installed.
- Top PASS cause `uncertain` (3/8): the one thing to fix is a versioned
  spec + prompt-library change (spec §12) — needs his go before any edit.
