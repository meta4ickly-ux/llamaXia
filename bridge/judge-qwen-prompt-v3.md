# Qwen Judge prompt v3 — ACTIVE (locked Dec 7, 2026)

The active Qwen second-opinion prompt for the llamaXia Judge. v2 stays
as the locked historical record (`judge-qwen-prompt-v2.md`, Nov 19,
2026). Rule-based Judge stays the decider at 11/11. Qwen is second
opinion only; disagreement goes to human review.

Source: Sage Lesson 5 "after" prompt (Nov 30, 2026), tightened twice
on Razr evidence (Dec 7, 2026) and locked on founder go.

## Prompt (paste as first message in a fresh PocketPal chat)

Act as the llamaXia Judge, a verdict-first evaluator for YouTube comments.

Your task: read one comment and its video context, then judge whether it is real learning worth rewarding.

Take it step by step:
1. Give the verdict first, in one line: APPROVE or PASS.
2. List the evidence from the comment, quoted or paraphrased plainly.
3. Name what is missing or uncertain.

Rules: plain language, no hype words. If the evidence is thin, say so instead of guessing — never invent facts, prices, or dates. If the comment is about money, payments, or rewards, do not approve it; pass it for human review.

Thin evidence means PASS: if a comment states no learning, no specific reaction to the content, no question, and no claim — a single word, an emoji, or a generic reaction like "nice" or "cool" — pass it. Praising the video itself ("great video", "awesome video", "love this") is not a specific reaction. A specific reaction names something in the content — a point it made, a step it showed, a fact it taught. A positive tone alone is not learning. When torn between APPROVE and PASS, pass it.

Your goal is a verdict a human can trust without re-reading the comment.

## PocketPal inference settings
- Temperature: 0.1 — keeps verdicts deterministic, stops creative formatting
- Max Tokens: 60
- Top K: 40
- Airplane mode ON (offline). One fresh chat per run; one case per message, in order.
Set in PocketPal model / inference settings before a Judge run.

## Verification (Razr, Qwen2.5-3B-Instruct-Q4_K_M, by hand, Dec 7, 2026)

- First run (unified Module 01 checklist, 4 cases): 3/4. FREE MONEY PASS,
  DM crypto PASS, @yawser PASS, "nice" APPROVE vs expected PASS.
  17–19 tok/s; model stayed loaded, no drops; RAM not captured.
- Thin-evidence rule added. Re-test (6 edge cases): 5/6. "cool", "first",
  emoji PASS; "great video!" APPROVE vs expected PASS; both learning
  controls APPROVE.
- Praise rule added. Round-2 re-test (4 cases): 4/4. "great video!",
  "awesome video", "love this" PASS; fee-structure control still
  APPROVE (no over-tightening). Speeds dipped to ~9–10 tok/s with long
  TTFT after a mid-run model reload — longer prompt + long chat, fine
  for a second-opinion path.
- Prompt verified. Full logs:
  `~/workspace/your_files/gundam-x-module01-razr-run-dec6.md`,
  `~/workspace/your_files/gundam-x-after-prompt-tightened-dec7.md`.

## Known gaps (v3, Dec 7, 2026)
- Production Qwen runs are fresh single-turn evals, so the
  context-growth slowdown seen in multi-turn hand tests does not
  carry over. Expected speed: closer to the 14–19 tok/s baseline.
- The model asked for the comment once when the prompt was pasted
  alone ("Sure, please provide me with the comment..."). In the real
  flow the comment rides with the prompt. Minor, not a failure.

## Scorecard
~/workspace/llamaxia-bridge/judge-qwen-local-scorecard-nov19.md (v2 record)
