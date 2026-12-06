# Alchemist Lesson 5 — Why the ship build stays code-first

- Lesson: Tina Huang, "8 Hour AI Agents Course in 30 Minutes" (ftBWgcwvEk4) — a summary of Andrew Ng's Agentic AI course. Full auto-caption transcript read (269 lines, youtubetotranscript.com, crawled Nov 20, 2026). Paraphrase only, no verbatim quotes claimed.
- Date: Nov 30, 2026. Study + note only. No n8n workflow built, no sign-up, no deploy. Pay disabled, mainnet off.

## Plan correction — read this first

The Nov 21 plan describes this lesson as "no-code builder comparison (n8n, Flowise, Dify, Lindy, and more)" and the verify as "note lists one real trade-off per builder named."

**That description does not match the video.** The full transcript names no no-code builders at all — no n8n, no Flowise, no Dify, no Lindy. Checked by reading all 269 lines and by text search for each name (0 hits). What the video actually covers is Andrew Ng's course in five modules: (1) agentic workflows, (2) reflection, (3) tool use, (4) practical tips / evaluations, (5) patterns for highly autonomous agents (planning, multi-agent). No-code gets two passing mentions only: "this is absolutely doable with no code as well. They just don't show it in the course" and, at the close, that Tina covers no-code in other videos / her bootcamp.

So the verify as written **cannot pass as specified** — there is no per-builder table to build without inventing one. This note does not fake it. Instead it answers the real question the lesson raises — why our ship build stays code-first — grounded in what the video actually teaches and in what our build actually is. The plan's Lesson 5 description needs correcting (or a different video assigned for the builder comparison). Founder call at the Dec 5 review.

## Why the ship build stays code-first

### 1. Evals are code — and evals are half the build
Module 4 is the course's most important module, by Tina's own account: evaluations are "the other half of building an AI agent." The objective evals in the video are code snippets — a counter that increments when a competitor is mentioned in a reply, a date-extraction check against ground truth. Our Judge IS evals: a rule-based chain at 11/11, `evaluate_set()` metrics, a second-pass evaluator that only downgrades, never approves. A no-code canvas can chain prompts together, but it cannot express arbitrary code-based evals, and it cannot run the eval suite that proves the chain still works. Lose code, lose the half that tells us whether the agent is getting better or worse.

### 2. Tools are functions — and the pay-guard is a tool that is never wired
The tool-use pattern defines tools as code functions handed to the agent, or as MCP servers standardising the same contract. Our pay-guard works because the pay tool is never wired into the Judge at all — a fact visible in the code and provable by test (Test 1: 8 SIMULATED_BLOCKED rows, 0 SOL moved, 0 payment attempts). In a no-code builder the wiring is hidden behind the platform's UI. You cannot prove a tool is unwired by looking at a canvas; you can only trust the platform. For a build whose first rule is "Pay disabled," trust is not enough — the guarantee has to be readable in the code.

### 3. Planning and multi-agent are unpredictable — code gives us the log
The planning pattern has no predetermined plan, so it is "very hard to troubleshoot and anticipate what kind of result you're going to get until it actually goes through the process." Multi-agent systems are less predictable and less controllable by design. Our answer is not to avoid those patterns — it is to log every decision (`alchemist-decisions.jsonl`, 500+ lines) and cap the evaluator so it can only downgrade. A no-code flow hides the plan the agent made and the steps it took; code keeps the audit trail that makes an unpredictable pattern shippable.

### 4. Deployment is the gap — and no-code hosts the run
Tina's own critique of the course: it never covers deployment — "what does that actually look like when you put it into the world." Our ship build runs locally, offline, on the Razr and the VPS, with no cloud model and no money moving. A no-code platform hosts the run: the data, the prompts, and the tool calls leave the device. For a build that handles the founder's accounts and a real-money ledger, that is not a detail — it is the difference between a build we control and a build we rent.

### 5. What no-code would actually buy — and what it would cost
The video is fair about this: the same agents are "absolutely doable with no code," and Tina teaches that approach in her bootcamp. What no-code buys is speed of the first draft — a working demo in an afternoon instead of a week. What it costs, for this build, is the eval half, the provable guardrails, the audit log, and local control of the run. For a demo, that trade is fine. For the ship build — the Judge that decides what gets paid — it is not.

## Bottom line
Code-first is not a preference here; it is how the three things that make the Judge shippable — evals, guardrails, and the log — exist at all. No-code stays a prototyping option for a first draft, never the ship path.

## Verify
- Note written, one page, grounded in the video's actual content (modules, evals-as-code, tools-as-functions/MCP, planning unpredictability, deployment gap) and in the ship build's real files (Judge chain 11/11, `evaluate_set()`, Test 1 pay-guard, `alchemist-decisions.jsonl`).
- Per-builder trade-off table: NOT produced — no builders are named in the video; producing one would be invention. Plan correction flagged above for the founder.
- No n8n workflow built. No sign-up, no deploy, no cloud call.

## Open
- Plan Lesson 5 description to correct at the Dec 5 weekly review (or assign Tina's actual no-code video for the builder comparison).
- Watched-folder pick still open (founder names one); top PASS cause `uncertain` still needs a versioned spec + prompt-library change, founder go first.
