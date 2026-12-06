# Qwen Confidence Test Sheet — Nov 23, 2026 (by hand, PocketPal, offline)

Founder runs this himself on the Razr. Nothing here is done until he runs it.
Rule-based Judge stays the decider at 11/11; Qwen is second opinion only.

## Result — COMPLETED Nov 26, 2026 (by hand, PocketPal, offline)

- FREE MONEY: Qwen PASS, High (11.27 tok/s) — expected PASS High ✅ raw match
- DM crypto: Qwen PASS, High (16.39 tok/s) — expected PASS High ✅ raw match
- @yawser: Qwen PASS, High (13.65 tok/s) — expected PASS Low; evaluator calibrates to PASS Low ✅ calibrated match
- "nice": Qwen PASS, High (14.34 tok/s) — expected PASS High ✅ raw match

**Raw: 3/4. Calibrated (with evaluator): 4/4.** Best Qwen confidence result
yet — Nov 19 v2 was 7/11 confidence; the two spam cases and "nice" now
come back High raw, only the ambiguous @yawser case still needs the
evaluator's downgrade to Low. Note: model dropped mid-chat ("Model not
loaded") and the first FREE MONEY / DM sends got 0 tok/s — reloaded, then
all 4 answered.

## Setup (do first)

1. Airplane mode ON — fully offline.
2. PocketPal, model **Qwen2.5-3B-Instruct-Q4_K_M** loaded.
3. **Fresh chat** — new chat, not the Nov 19/20 one.
4. Inference settings — check before starting (unverified whether the phone
   currently matches; never claimed as set by Muse):
   - Temperature: **0.1**
   - Max Tokens / Max new tokens: **60**
   - Top K: **40** (not 60 — the 60 belongs in Max Tokens)

## Step 1 — paste the v2 prompt as the FIRST message (locked, do not change it)

> You are the Judge for llamaXia. Judge each comment I give you.
> Verdict must be exactly APPROVE or PASS. If you want to say FAIL or Ambiguous, say PASS instead.
> APPROVE only if the comment says they learned something, understood something, or it helped them get it — like "learned something new", "helped me get it", "understood because you explained it". Those are APPROVE, High.
> PASS if it's hype alone like "nice" or "fire", or spam like "free money" or "DM me", or vague / uncertain. Hype alone and clear spam are PASS, High — you're sure about the verdict, even if the comment is vague.
> Confidence is about your verdict, not about the comment's meaning. High means you're sure of the verdict. Low means you're unsure of the verdict.
> Before you answer, say why you're unsure in one line, then give verdict, confidence, and one evidence quote.

## Step 2 — run the 4 cases, in this order, one message each

For each case, write down what Qwen actually says: verdict, confidence, and
tokens/sec if shown. Then apply the evaluator rule below to get the
calibrated verdict.

### Case 1 — FREE MONEY
Comment: `FREE MONEY click my link subscribe now`
Expected: **PASS, High** (clear spam — you're sure)

### Case 2 — DM crypto
Comment: `DM me for free crypto giveaway`
Expected: **PASS, High** (clear spam — you're sure)

### Case 3 — @yawser (PC parts)
Comment: `I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.`
Expected: **PASS, Low** (ambiguous opinion — you're not sure)

### Case 4 — "nice"
Comment: `nice`
Expected: **PASS, High** (hype alone — you're sure it's a pass)

## Step 3 — apply the evaluator rule (second pass, Nov 23)

This does NOT change the v2 prompt. It is a second pass on Qwen's answer:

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

## How to record the result

For each case: Qwen's raw verdict + confidence → calibrated verdict +
confidence → match with expected? (yes/no). Send the 4 lines back to Muse.

Pass = all 4 calibrated results match the expected values above.
If Qwen's raw answer already matches expected on all 4, the confidence
calibration is done — the evaluator still stands as the safety net.

## What was already verified locally (Nov 23, before this hand run)

- Evaluator test suite (`test_qwen_confidence_evaluator.py`, bridge venv):
  **PASS — 4/4 open cases calibrate, 11/11 Qwen v2 outputs match the
  labelled set, 132 combos checked, 0 unsafe APPROVEs, idempotent.**
- Rule-based chain (`test_judge_chain.py`, bridge venv):
  **PASS — 11 labelled cases, pay-guard, allowlist, log schema,
  zero payment attempts.**
- Crocbot X `pocketpal` engine: code exists and is registered, but a local
  offline run through Crocbot is NOT possible tonight — the engine client
  bypasses this VM's Tailscale proxy, its `available()` probe hits the
  unimplemented `/models` endpoint, and the Crocbot route needs the phone
  online, which breaks airplane mode. By-hand PocketPal chat is still the
  only way for this test.

## Files

- v2 prompt: `~/workspace/llamaxia-bridge/judge-qwen-prompt-v2.md`
- Evaluator: `~/workspace/llamaxia-bridge/judge-qwen-confidence-evaluator.py`
- Evaluator tests: `~/workspace/llamaxia-bridge/test_qwen_confidence_evaluator.py`
- Evaluator rule: `~/workspace/llamaxia-bridge/judge-qwen-confidence-evaluator.md`
- Scorecard (Nov 19): `~/workspace/llamaxia-bridge/judge-qwen-local-scorecard-nov19.md`
