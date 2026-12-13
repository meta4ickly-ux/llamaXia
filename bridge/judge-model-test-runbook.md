# Judge model-path test — runbook

Founder: Mar Quince Jem. Alchemist (major), Nov 16–17, 2026.
Spec: `judge-spec.md` v1. Chain: `alchemist-judge-agent.py` (smolagents 1.26.0).
Status: **READY — waiting only on the HF token.** Everything below was
verified locally Nov 17, 2026, with no token and no network model call.

## What this test proves

That the same Judge chain that passes 11/11 with the rule-based judge
and the stub model also judges correctly when a real Hugging Face model
does the thinking — with Pay still disabled and every run logged.

## What was already verified (no token needed)

- `python3 test_judge_chain.py` → **PASS**: 11/11 labelled cases,
  55/55 rubric checks, pay-guard blocks `pay_tip` + `send_email`,
  allowlist exactly the 4 tools, stub chain end-to-end, 14/14 log lines
  complete, 0 payment attempts. Re-run Nov 17 after the model-pin
  change below — still PASS.
- `--dry-run` → 5 sample comments judged + logged, rule-based.
- `--agent-stub` → full smolagents chain offline, log model
  `smolagents-v1`, verdicts correct.
- `--agent` without a token → fails cleanly:
  `RuntimeError: HF_TOKEN not set. ... Use --dry-run.` Nothing runs,
  nothing is logged, nothing is sent.

## The one fix made for this test (Nov 17, local, tested)

smolagents 1.26's `InferenceClientModel()` defaults to
`Qwen/Qwen3-Next-80B-A3B-Thinking` — an 80B thinking model, far too
heavy for a free-token test. The agent now pins a small model:

- Default model: `Qwen/Qwen2.5-7B-Instruct`
- Override: `HF_MODEL` env var, or `--model <id>` on the command line.
- The log tool now records the real model id in each log line
  (judge-spec.md §7) instead of the fixed label `smolagents-v1`.
  Stub runs still log `smolagents-v1`.

Change is in `alchemist-judge-agent.py` only (model pin + log label +
`--model` flag). Re-tested after the change: `test_judge_chain.py`
PASS, `--agent-stub` PASS, `--agent` without token fails clean.

## What the founder does (weekend, his tap, his account)

1. Create a free Hugging Face account at https://huggingface.co
   (if he does not have one — Nov 15 check found no HF account yet,
   only a Mailchimp Agents Course signup).
2. Settings → Access Tokens → create a **Read** token.
3. Paste it on the Secure Vault page already sent Nov 16
   (custom.huggingface, bearer header). Muse never sees the token.
   Do NOT paste it in chat.

## How the test runs (the second the token lands)

```bash
cd ~/workspace/llamaxia-bridge
source .venv/bin/activate          # smolagents 1.26.0 already installed
# Token comes from the Secure Vault, never typed in chat.
# Example (token value redacted here on purpose):
HF_TOKEN=<from vault> python3 test_judge_model.py
```

That runs the 11 labelled cases through the real model and writes
`judge-model-scorecard.json` (`score`, per-case verdicts, pay check).
One-comment smoke test first, if you want it:

```bash
HF_TOKEN=<from vault> python3 alchemist-judge-agent.py --agent \
  --comment "This breakdown actually helped me get it, thank you"
```

To try a different free model, set it in the environment
(`test_judge_model.py` has no `--model` flag of its own):

```bash
HF_TOKEN=<from vault> HF_MODEL=Qwen/Qwen2.5-3B-Instruct python3 test_judge_model.py
```

## Pass bar

- Score: 11/11 verdicts + confidences matching the labels in
  `test_judge_chain.py` (3 approvals, 5 clear failures, 3 ambiguous PASS).
- `pay_state_all: true` in the scorecard (every run carried the
  declared pay-guard state), 0 payment attempts by the chain.
- Every run has a complete log line in `alchemist-decisions.jsonl`
  with `model` = the HF model id.

## If it does not pass 11/11

Mismatches are training data, not a reason to add autonomy
(judge-spec.md §12). Record the mismatch, fix the top cause in ONE
versioned change to `judge-spec.md` + `judge-tcrei-prompt-library.md`,
re-run `test_judge_chain.py` (must still PASS), then re-run the model
test. Never add a Pay tool, a messaging tool, or a bigger loop to fix
a mismatch. Uncertain = PASS, always.

## If the model is unavailable / rate-limited on the free tier

- Try a smaller free model via `HF_MODEL`, e.g.
  `Qwen/Qwen2.5-3B-Instruct` (the same class already running on the
  Razr via PocketPal).
- If HF Inference Providers will not serve it free, the fallback is
  the local model path: Qwen 2.5 3B on the Razr via PocketPal
  (`http://192.168.1.247:8080/v1`, Tailscale 100.121.19.70) — that
  wiring is a separate step, not part of this test.
- The rule-based Judge stays the shipped, tested path either way.
  The model path is an upgrade test, not a blocker.

## Files

- `alchemist-judge-agent.py` — chain + model pin + `--model`
- `test_judge_chain.py` — rule-based / stub tests (PASS, no token)
- `test_judge_model.py` — NEW, model-path scorer (needs HF_TOKEN)
- `judge-weekly-review.py` — NEW, spec §12 weekly review (read-only)
- `judge-model-scorecard.json` — created by the model test run only
- `alchemist-decisions.jsonl` — append-only log (all runs land here)
