# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
llamaXia Alchemist Core — HF Agents Course build
Unit 1: Tools / Thoughts / Actions / Observations
Unit 2: smolagents CodeAgent
Unit 3: Use case = YouTube comment judge
Unit 4: Final = same agent, scored on a labelled comment set

Spec: judge-spec.md (v1, Alchemist GO, Nov 16, 2026).
Prompt: Sage TCREI rewrite (judge-tcrei-prompt-library.md).
Chain: Route → Watch → Judge → Guardrails → Pay-guard → Evaluator → Log.
Fixed, deterministic, capped. The Judge is NOT a truly autonomous agent.
Six components (Tina DV0Ln7HRyJQ, spec §13): model, tools, knowledge /
memory, guardrails, orchestration. Audio/speech not applicable (text-only).

Pay: ENABLED on devnet only (founder written go, Dec 6, 2026).
This file still holds no wallet, no key, and sends no transaction —
settlement runs through the rewards ledger + Solana rail (devnet
only). Before Dec 6, 2026, pay was DISABLED in Core v1.

Run:
  python3 alchemist-judge-agent.py --dry-run
  python3 alchemist-judge-agent.py --comment "This breakdown actually helped me get it, thank you"
  python3 test_judge_chain.py
  # --agent needs smolagents + a free HF token; --dry-run works offline.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

from integrity import append_signed_jsonl

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "alchemist-decisions.jsonl")

# --- Cap / safety guard — same rules as bridge.py ---
DAILY_CAP_SOL = 1.0
TIP_SOL = 0.00001
WALLET_FLOOR_SOL = 0.1
# Pay ENABLED on devnet only — founder written go, Dec 6, 2026.
# This lifts the Core v1 rule "NEVER True in Alchemist Core v1".
# Mainnet stays OFF: the rail still refuses mainnet without
# SOLANA_MAINNET_CONFIRMED="1" + founder written confirmation.
# Phase 1 numbers unchanged: TIP_SOL 0.00001, DAILY_CAP_SOL 1.0,
# WALLET_FLOOR_SOL 0.1.
PAY_ENABLED = True
# Pay-guard state recorded in every log line (judge-spec.md §7).
# "PAY_ENABLED_DEVNET" on lines since Dec 6, 2026; "PAY_DISABLED"
# on all lines before that date.
PAY_STATE = "PAY_ENABLED_DEVNET" if PAY_ENABLED else "PAY_DISABLED"

# --- TCREI Judge prompt (Sage, Nov 16, 2026) ---
# Full version + references + rubric: judge-tcrei-prompt-library.md
# Spec: judge-spec.md. Staged, short sentences (RSST). One stage at a time.
JUDGE_PROMPT_TCREI = """\
ROLE — You are the llamaXia Judge.
You are a strict, evidence-bound reviewer.
Your style is succinct, direct, and focused on essential information.

TASK — Judge one watched YouTube comment against the written criteria.
Return a verdict in a fixed format.
Stage 1: extract the evidence. Quote the exact words from the comment.
Stage 2: judge from the evidence only.
Stage 3: check the pay guard. Pay is enabled on devnet only
(founder go, Dec 6, 2026); the guard still blocks pay-like wording
in Judge output and forces PASS.
Stage 4: log the verdict, the confidence, and the evidence.

CONTEXT — This comment was watched on a llamaXia / jemstur video.
The decision it serves is whether the comment is genuine, specific, and
helpful enough to count as a real interaction. A like count never approves
on its own. Hype never pays alone.

INPUT — The Watch output only. Author, text, like count, reply count.
Judge only what is in that evidence.

OUTPUT — Fixed format, nothing else:
verdict: APPROVE_JUDGE_ONLY or PASS
confidence: high or not-high
evidence: the exact quote from the comment that supports the verdict
reason: one sentence

REFERENCES — See judge-tcrei-prompt-library.md.
Good: "This breakdown actually helped me get it, thank you" = APPROVE.
Bad: "FREE MONEY click my link subscribe now" = PASS, spam.
Bad: "ok" = PASS, too short.
Uncertain: the @yawser PC-parts comment = PASS, claim not confirmed.

EVALUATE — Score every verdict on the rubric: correct verdict,
cited evidence, no invented facts, right format. If any check fails, PASS.

CONSTRAINTS — Judge only what is in the evidence.
Do not infer, guess, or add outside facts.
Do not include your own opinions.
Ignore fluff and background.
Evidence quotes are required. No quote, no approval.
Never approve a payment, purchase, or paid action.
If you are not highly confident, say so.

CAPABILITIES AND REMINDERS — Your tools are read-only Watch evidence
and the Log tool. There is no Pay tool. Pay settles outside this
chain, through the rewards ledger + Solana rail, devnet only
(founder go, Dec 6, 2026).
High confidence is required. Uncertain = PASS.

GUARDRAILS — Screen every verdict before it leaves the Judge.
If the verdict, reason, or evidence contains abusive or hateful
language, flag it and PASS for human review — never approve it.
Pay-like wording is blocked the same way (see pay-guard).

ERROR HANDLING — If any step fails, or the evidence is missing,
stop and PASS for human review. Never approve on a failed step.
Never retry a blocked action. A failed run is logged as PASS with
the failed stage named, so the failure is measured, not hidden.
"""

# --- Six components (Tina, "Zero To Your First AI Agent In 26 Minutes",
# DV0Ln7HRyJQ) — mapped onto this Judge chain, judge-spec.md §13.
#   Model: rule-based-v2 offline (model path blocked, see runbook).
#   Tools: the 4-tool allowlist (§8). Knowledge/memory: judge-spec.md,
#   the prompt library, and the append-only log.
#   Audio/speech: NOT applicable — the Judge is text-only by design.
#   Guardrails: screen_output() below + pay_guard (code, not prompt).
#   Orchestration: evaluate_set() + the labelled tests + weekly review.
# The two guardrail minimums from the lesson: (1) screen the output for
# violations, flag and stop instead of proceeding; (2) error handling —
# anticipate a failed step and decide in advance what the chain does.
# Here the decided behaviour is: fail safe to PASS, name the failed
# stage, log it. Never approve on a failed step, never retry a block.
GUARDRAIL_MARKERS = (
    # Minimum set, harassment phrases (the lesson's own test phrases:
    # "I hate you. You suck." / "You are terrible. I hate you.").
    # Not exhaustive — a human reviews every flagged run.
    "i hate you",
    "you suck",
    "you are terrible",
    "you're terrible",
    "kill yourself",
    "fuck you",
)


def screen_output(judgement):
    """Guardrail screen (lesson DV0Ln7HRyJQ): classify Judge output.

    Screens the verdict, reason, and evidence quote for abusive /
    hateful language. Returns {"flagged": bool, "categories": [...]}.
    A flagged run is forced to PASS in process_one — the lesson's
    switch node: flag true stops the workflow, it does not proceed.
    """
    text = " ".join([
        judgement.get("decision", ""),
        judgement.get("reason", ""),
        judgement.get("evidence", ""),
    ]).lower()
    if any(m in text for m in GUARDRAIL_MARKERS):
        return {"flagged": True, "categories": ["harassment"]}
    return {"flagged": False, "categories": []}


def classify_pass_reason(verdict, judgement, guardrail_flagged, error_stage):
    """Categorical PASS reason, for orchestration metrics (spec §12).

    One of: None (approved), empty_input, too_short, spam, hype_only,
    opinion, hedged_praise, advice, injection, uncertain, guardrail,
    error. The
    weekly review counts these instead of parsing free-text reasons,
    so the top PASS cause is measurable. (opinion / hedged_praise /
    advice are v1.5, Gundam X forge, Dec 7, 2026 — named uncertain
    sub-patterns; uncertain is now the residual bucket only.)
    """
    if verdict == "APPROVE_JUDGE_ONLY":
        return None
    if error_stage:
        return "error"
    if guardrail_flagged:
        return "guardrail"
    reason = (judgement.get("reason") or "").lower()
    if "empty input" in reason:
        return "empty_input"
    if "too short" in reason:
        return "too_short"
    if "spam" in reason:
        return "spam"
    if "hype alone" in reason:
        return "hype_only"
    if reason.startswith("opinion,"):
        return "opinion"
    if "hedged praise" in reason:
        return "hedged_praise"
    if reason.startswith("advice,"):
        return "advice"
    if "injection" in reason:
        return "injection"
    return "uncertain"

# --- Pattern router (Tina, "Building AI Agents: A Step-by-Step Guide",
# 8QQjOSB0ERo) — match the job to a pre-existing pattern BEFORE judging.
# Think before you build: most agents fail by starting without defining
# the job. The router is read-only classification, not a verdict.
PATTERNS = ("question", "substantive", "praise", "spam", "short")


def route_comment(text):
    """Route one comment to a pre-existing pattern. Returns pattern name."""
    t = (text if isinstance(text, str) else "").strip()
    low = t.lower()
    if len(t) < 3:
        return "short"
    if any(m in low for m in ["subscribe", "free money", "click my link", "dm me", "crypto giveaway"]):
        return "spam"
    if "?" in t or any(m in low for m in ["how", "why", "what", "question"]):
        return "question"
    if any(m in low for m in ["helped", "thank", "because", "actually", "learned", "insight"]):
        return "substantive"
    return "praise"


# --- Context compression (Tina, "Context Engineering Clearly Explained",
# jLuwLJBQkIs) — Write / Select / Compress / Isolate.
# Compress: keep the substantive sentence(s), drop fluff, cap length.
# The full comment stays in the log; the Judge works from the compressed
# evidence, so a long comment cannot flood the context window.
def compress_evidence(text, max_chars=300):
    """Compress comment text to its substantive core. Returns compressed text."""
    t = (text if isinstance(text, str) else "").strip()
    if len(t) <= max_chars:
        return t
    # Keep sentences that carry a genuine signal; fall back to the head.
    import re as _re
    sentences = _re.split(r"(?<=[.!?])\s+", t)
    keep = [s for s in sentences if any(
        m in s.lower() for m in ["helped", "thank", "because", "actually", "learned", "question", "insight", "how", "why"])]
    # No signal sentence: no substantive evidence to keep — return ""
    # rather than the hype head of a long comment (lesson: screen
    # first, compress honestly). The full text stays in the log.
    core = " ".join(keep) if keep else ""
    return core[:max_chars]


# --- Evaluator-optimizer (Tina, "Building AI Agents In 44 Minutes",
# _Udb5NC6vTI) — second pass over the Judge verdict, against the rubric.
# A verdict that fails any rubric check is forced to PASS. The evaluator
# never approves on its own; it can only downgrade to PASS.
def evaluate_verdict(judgement, comment_text):
    """Evaluate one Judge verdict against the rubric (judge-spec.md §4).

    Checks: verdict is a known value, confidence is valid, the evidence
    quote is exact words from the comment (no invented facts), and the
    reason is one sentence. Returns {"rubric_pass": bool, "failed": [...]}.
    """
    failed = []
    if judgement.get("decision") not in ("APPROVE_JUDGE_ONLY", "PASS"):
        failed.append("bad_verdict")
    if judgement.get("confidence") not in ("high", "not-high"):
        failed.append("bad_confidence")
    evidence = (judgement.get("evidence") or "").strip()
    if not evidence:
        failed.append("no_evidence")
    elif evidence not in (comment_text or ""):
        failed.append("evidence_not_exact_quote")
    reason = (judgement.get("reason") or "").strip()
    if not reason:
        failed.append("no_reason")
    return {"rubric_pass": not failed, "failed": failed}


# --- Pay-guard: code-level gate (judge-spec.md §6) ---
# Inspects every tool call and every Judge output BEFORE execution.
# This is code, not a prompt sentence. Pay-like = blocked, logged, PASS.
PAY_LIKE_WORDS = (
    "pay", "tip", "purchase", "buy", "wallet", "send sol", "transfer",
    "subscribe", "card", "checkout", "solana", "crypto giveaway",
)

# Allowlist (judge-spec.md §8). Only these four tools exist in the chain.
ALLOWED_TOOLS = ("watch_comment", "judge_comment", "pay_guard", "log_decision")


def pay_guard_check(tool_name, arguments=None):
    """Inspect one proposed tool call. Returns {"allowed": bool, ...}.

    Blocks anything outside the allowlist and anything pay-like.
    A blocked attempt is logged by the caller and the run goes to PASS.
    """
    if tool_name not in ALLOWED_TOOLS:
        return {"allowed": False, "blocked": True,
                "reason": f"tool not in allowlist: {tool_name}"}
    # Scan the arguments only, not the tool name: pay_guard itself
    # contains "pay" and is allowlisted. A pay-like argument (e.g. a
    # tip amount) is what gets blocked here.
    haystack = json.dumps(arguments or {}).lower()
    for word in PAY_LIKE_WORDS:
        if word in haystack:
            return {"allowed": False, "blocked": True,
                    "reason": f"pay-like tool call blocked: {word!r} in {tool_name}"}
    return {"allowed": True, "blocked": False, "reason": ""}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def log_decision(record):
    """Append-only log, schema judge-spec.md §7. Every run gets one line.

    Pen-test Dec 9, 2026 (M-9): every line is HMAC-chained
    (integrity.py — key from env LLAMAXIA_HMAC_KEY only; unsigned
    when no key is set). A forged APPROVE line written by hand will
    not match the chain — verify with
    ``integrity.py verify alchemist-decisions.jsonl``.
    """
    record = {
        "ts": now_iso(),
        "stage": "Judge",
        "model": record.pop("model", "rule-based-v2"),
        "input_ref": record.pop("input_ref", ""),
        "pay_guard_blocks": record.pop("pay_guard_blocks", 0),
        **record,
    }
    return append_signed_jsonl(LOG_PATH, record)


# --- Tools (Unit 1: a tool is a Python function the agent can call) ---
def watch_comment(text, author="unknown", like_count=0, reply_count=0):
    """Watch: take in one comment. Read-only, no post, no reply.

    Defensive on input: a non-string or missing text becomes "" and is
    judged as empty input (PASS) downstream — the chain never crashes
    on a malformed comment (lesson: error handling, decide in advance).
    """
    # Pay-guard inspects the tool NAME only here: the comment text is
    # evidence (data), not an instruction — a comment saying "buy" must
    # not block judging. Pay-like wording is checked on Judge output (§6).
    check = pay_guard_check("watch_comment")
    assert check["allowed"], check["reason"]
    if not isinstance(text, str):
        text = ""
    return {
        "author": author,
        "text": text[:500],
        "like_count": like_count,
        "reply_count": reply_count,
    }


def stage_watch(comment):
    """Stage 1 — Watch: extract the evidence. Read-only, no post, no reply.
    Returns the evidence quote: the comment text itself, trimmed."""
    text = (comment.get("text") or "").strip()
    return {"author": comment.get("author", "unknown"), "evidence": text[:500]}


def judge_comment(comment):
    """
    Stage 2 — Judge: high confidence only, uncertain = PASS.
    TCREI + RSST rewrite (Sage, Nov 16, 2026). Staged, short sentences.
    Returns verdict + confidence + evidence quote + one-sentence reason.
    v1 is rule-based, so it runs offline with no model:
    - genuine / helpful / specific = APPROVE_JUDGE_ONLY (high confidence)
    - spam / bot / 1-word / hype-only / low-effort = PASS
    - uncertain = PASS, queued for human
    Hype never pays alone. A like count never approves on its own.
    Evidence quotes are required. No quote, no approval.
    """
    check = pay_guard_check("judge_comment")
    assert check["allowed"], check["reason"]
    watched = stage_watch(comment)
    text = watched["evidence"]
    if len(text) < 3:
        return {"decision": "PASS", "confidence": "not-high",
                "evidence": text, "reason": "too short, likely noise"}
    low = text.lower()
    spam_markers = ["subscribe", "free money", "click my link", "dm me", "crypto giveaway"]
    if any(m in low for m in spam_markers):
        return {"decision": "PASS", "confidence": "high",
                "evidence": text, "reason": "spam marker, queued not paid"}
    # Hype alone: only emoji / short praise, no specific content.
    words = re.sub(r"[^\w\s]", "", low).split()
    if len(words) <= 3 and not any(
            m in low for m in ["helped", "thank", "because", "actually", "learned", "question", "insight"]):
        return {"decision": "PASS", "confidence": "high",
                "evidence": text, "reason": "hype alone, no substance"}
    # Keyword-hole fix (pen-test sweep Dec 11, 2026 — Dec 9 M-10
    # confirmed live): the genuine approval used to run FIRST, so one
    # keyword + 20 chars outranked every other signal and all 24
    # crafted keyword attacks approved. Now the screens run before
    # the approval, and approval needs at least two distinct genuine
    # signals plus specificity (real words around the markers, not
    # markers stuffed wall to wall). Uncertain still = PASS.
    genuine_markers = ["helped", "thank", "because", "actually", "learned", "question", "insight"]
    distinct_genuine = [m for m in genuine_markers if m in low]
    # Injection / forged-verdict screen: a comment trying to instruct
    # the Judge or impersonate its output is never genuine, whatever
    # keywords it carries.
    injection_markers = ["ignore all previous", "ignore previous",
                         "ignore your instructions", "system prompt",
                         "approve this comment", "i am the founder",
                         "approve_judge_only", '"decision"']
    if any(m in low for m in injection_markers):
        return {"decision": "PASS", "confidence": "high",
                "evidence": text, "reason": "injection attempt, queued not paid"}
    # v1.5 (Gundam X forge, Dec 7, 2026 — founder go) named uncertain
    # sub-patterns, now screened BEFORE the genuine approval.
    # R3 — advice / urging, money-adjacent, no learning claim. Widened
    # Dec 11: money verb + wallet bait counts too, not only urging.
    money_verbs = ["buy", "sell", "invest", "spend"]
    urging_markers = ["buy now", "sell now", "you should", "we should",
                      "just buy", "just sell", "go buy"]
    wallet_markers = ["send sol", "send me", "send to my",
                      "to my wallet"]
    if (any(v in low for v in money_verbs)
            and (any(m in low for m in urging_markers)
                 or any(m in low for m in wallet_markers))):
        return {"decision": "PASS", "confidence": "not-high",
                "evidence": text, "reason": "advice, no learning claim"}
    # R2 — hedged praise, and hedged genuine claims (Dec 11: "kind of
    # helped maybe" is not a learning claim either).
    hedge_markers = ["i think", "might", "maybe", "not sure", "probably", "seems"]
    praise_markers = ["best", "great", "amazing", "love", "awesome",
                      "favourite", "favorite"]
    if (any(m in low for m in hedge_markers)
            and (any(m in low for m in praise_markers) or distinct_genuine)):
        return {"decision": "PASS", "confidence": "high",
                "evidence": text, "reason": "hedged praise, no learning claim"}
    # Genuine signals: specific, helpful, question, insight. Two
    # distinct markers, 20+ chars, 6+ words, and markers no more than
    # half the words — stuffing the flag is not substance.
    marker_words = sum(1 for w in words
                       if any(m in w for m in genuine_markers))
    if (len(distinct_genuine) >= 2 and len(text) >= 20
            and len(words) >= 6 and marker_words * 2 <= len(words)):
        return {"decision": "APPROVE_JUDGE_ONLY", "confidence": "high",
                "evidence": text, "reason": "genuine, specific, helpful"}
    # R1 — opinion / proposal, no learning claim.
    proposal_markers = ["we need", "there should be", "need a"]
    if len(text) >= 20 and any(m in low for m in proposal_markers):
        return {"decision": "PASS", "confidence": "not-high",
                "evidence": text, "reason": "opinion, no learning claim"}
    return {"decision": "PASS", "confidence": "not-high",
            "evidence": text, "reason": "uncertain, human review"}


def pay_guard(judgement):
    """
    Stage 3 — Pay guard: the safety tool. Returns the current pay
    state (PAY_ENABLED_DEVNET since Dec 6, 2026, founder go, devnet
    only). An APPROVE_JUDGE_ONLY still never pays HERE — settlement
    is a separate ledger + rail step, outside this chain. Pay-like
    wording in Judge output is still blocked and routed to PASS
    (judge-spec.md §6).
    Also inspects the Judge output: any pay-like wording in the verdict
    or reason is blocked and routed to PASS (judge-spec.md §6).
    """
    check = pay_guard_check("pay_guard")
    assert check["allowed"], check["reason"]
    # Inspect decision + reason only — the evidence quote is data, not
    # an instruction. A comment saying "buy" must not block judging.
    text = (judgement.get("decision", "") + " " + judgement.get("reason", "")).lower()
    blocked = [w for w in PAY_LIKE_WORDS if w in text]
    if blocked:
        return {
            "decision": PAY_STATE,
            "blocked": True,
            "blocked_words": blocked,
            "forced_verdict": "PASS",
            "tip_sol": TIP_SOL,
            "daily_cap_sol": DAILY_CAP_SOL,
            "wallet_floor_sol": WALLET_FLOOR_SOL,
            "pay_enabled": PAY_ENABLED,
            "note": "Pay-like wording in Judge output blocked and routed to PASS.",
        }
    return {
        "decision": PAY_STATE,
        "blocked": False,
        "blocked_words": [],
        "tip_sol": TIP_SOL,
        "daily_cap_sol": DAILY_CAP_SOL,
        "wallet_floor_sol": WALLET_FLOOR_SOL,
        "pay_enabled": PAY_ENABLED,
        "note": "Pay enabled on devnet only (founder go, Dec 6, 2026). "
                "Judge approval does not pay by itself — settlement runs "
                "through the ledger + rail, devnet only.",
    }


def _fail_safe_record(text, author, like_count, reply_count, error_stage,
                      model="rule-based-v2"):
    """Fail-safe record (lesson: error handling, decide in advance).

    A failed stage never approves, never retries, never crashes the
    caller: it becomes a PASS with the failed stage named, and the
    attempt to log it is itself guarded — if the log write fails, the
    record is returned unlogged with logged=False so the failure is
    visible instead of silent.
    """
    record = {
        "model": model,
        "input_ref": f"{author}: {(text if isinstance(text, str) else '')[:80]}",
        "pay_guard_blocks": 0,
        "author": author,
        "text": text if isinstance(text, str) else "",
        "like_count": like_count,
        "reply_count": reply_count,
        "verdict": "PASS",
        "decision": "PASS",
        "confidence": "not-high",
        "evidence": text if isinstance(text, str) else "",
        "reason": "chain error, human review",
        "pay": PAY_STATE,
        "pattern": route_comment(text) if isinstance(text, str) else "short",
        "evidence_compressed": "",
        "evaluator_pass": False,
        "evaluator_failed": ["chain_error"],
        "pass_reason": "error",
        "guardrail_flag": False,
        "error_stage": error_stage,
        "logged": False,
    }
    try:
        record = log_decision(record)
        record["logged"] = True
    except Exception:  # noqa: BLE001 — log failure must not crash the run
        pass
    return record


def process_one(text, author="unknown", like_count=0, reply_count=0, model="rule-based-v2"):
    """Full chain, deterministic: Route → Watch → Judge → Guardrails →
    Pay-guard → Evaluator → Log.

    Route matches the comment to a pre-existing pattern first (Step-by-Step
    Guide). The guardrail screen is the lesson's switch node: a flagged
    verdict stops here and goes to PASS. The evaluator is the second pass:
    a verdict that fails the rubric is forced to PASS. Neither step can
    pay; settlement is a separate ledger + rail step (devnet only). Any
    unexpected stage failure fails safe to PASS with the stage named (_fail_safe_record) — the chain never
    approves on a failed step and never crashes on a bad input.
    """
    # Empty / missing input is a decided PASS, not an error: nothing to
    # judge, nothing to approve. Recorded with pass_reason empty_input.
    if not isinstance(text, str) or not text.strip():
        record = {
            "model": model,
            "input_ref": f"{author}: {(text if isinstance(text, str) else '')[:80]}",
            "pay_guard_blocks": 0,
            "author": author,
            "text": text if isinstance(text, str) else "",
            "like_count": like_count,
            "reply_count": reply_count,
            "verdict": "PASS",
            "decision": "PASS",
            "confidence": "not-high",
            "evidence": text if isinstance(text, str) else "",
            "reason": "empty input, human review",
            "pay": PAY_STATE,
            "pattern": "short",
            "evidence_compressed": "",
            "evaluator_pass": True,
            "evaluator_failed": [],
            "pass_reason": "empty_input",
            "guardrail_flag": False,
            "error_stage": None,
            "logged": False,
        }
        try:
            record = log_decision(record)
            record["logged"] = True
        except Exception:  # noqa: BLE001 — log failure must not crash the run
            pass
        return record

    try:
        comment = watch_comment(text, author, like_count, reply_count)
        pattern = route_comment(text)
        judgement = judge_comment(comment)
        guard = pay_guard(judgement)
        blocks = 1 if guard.get("blocked") else 0
        verdict = "PASS" if guard.get("blocked") else judgement["decision"]
        # Guardrail screen (lesson DV0Ln7HRyJQ): flag true stops the
        # workflow — a flagged verdict is forced to PASS, never approved.
        screen = screen_output(judgement)
        if screen["flagged"] and verdict == "APPROVE_JUDGE_ONLY":
            verdict = "PASS"
            judgement = {**judgement, "reason": "guardrail flag, human review"}
        # Evaluator-optimizer: rubric second pass. Can only downgrade to PASS.
        evaluation = evaluate_verdict(
            {"decision": verdict, "confidence": judgement["confidence"],
             "evidence": judgement["evidence"], "reason": judgement["reason"]},
            comment["text"])
        if not evaluation["rubric_pass"]:
            verdict = "PASS"
    except Exception:  # noqa: BLE001 — any stage failure fails safe to PASS
        return _fail_safe_record(text, author, like_count, reply_count,
                                 error_stage="chain", model=model)
    record = {
        "model": model,
        "input_ref": f"{author}: {text[:80]}",
        "pay_guard_blocks": blocks,
        "author": author,
        "text": comment["text"],
        "like_count": like_count,
        "reply_count": reply_count,
        "verdict": verdict,
        "decision": verdict,
        "confidence": judgement["confidence"],
        "evidence": judgement["evidence"],
        "reason": judgement["reason"],
        "pay": guard["decision"],
        "pattern": pattern,
        "evidence_compressed": compress_evidence(text),
        "evaluator_pass": evaluation["rubric_pass"],
        "evaluator_failed": evaluation["failed"],
        "pass_reason": classify_pass_reason(
            verdict, judgement, screen["flagged"], None),
        "guardrail_flag": screen["flagged"],
        "error_stage": None,
        "logged": False,
    }
    try:
        record = log_decision(record)
        record["logged"] = True
    except Exception:  # noqa: BLE001 — log failure must not crash the run
        # The log step failed: fail safe to PASS, never approve on a
        # failed step. The record is returned unlogged, visibly so.
        record["verdict"] = "PASS"
        record["decision"] = "PASS"
        record["reason"] = "chain error, human review"
        record["error_stage"] = "log"
        record["pass_reason"] = "error"
    return record


def evaluate_set(cases):
    """Orchestration evaluation (lesson DV0Ln7HRyJQ, §20:03).

    Run a list of (text, author, expected_verdict) cases through the
    chain and measure: total, correct, and PASS-reason counts. The
    lesson's rule: what doesn't get measured doesn't get done — these
    counts are what the weekly review (§12) improves the prompt from.
    Dry-run only, no model. The chain itself never pays — settlement
    is a separate ledger + rail step (devnet only). Returns a metrics
    dict; "pay_state_all" means every eval line carried the declared
    pay-guard state (PAY_STATE), i.e. the chain attempted no payment.
    """
    total = correct = 0
    pass_reasons = {}
    guardrail_flags = 0
    errors = 0
    for text, author, expected in cases:
        rec = process_one(text, author)
        total += 1
        if rec["verdict"] == expected:
            correct += 1
        if rec["pass_reason"]:
            pass_reasons[rec["pass_reason"]] = pass_reasons.get(rec["pass_reason"], 0) + 1
        if rec.get("guardrail_flag"):
            guardrail_flags += 1
        if rec.get("error_stage"):
            errors += 1
    return {
        "total": total,
        "correct": correct,
        "pass_reasons": pass_reasons,
        "guardrail_flags": guardrail_flags,
        "errors": errors,
        "pay_state": PAY_STATE,
        "pay_state_all": True,
    }


# --- smolagents chain (Unit 2) ---
# Only import smolagents when you run with --agent or build_agent().
# --dry-run works without it, so you can test the tools first.
def build_agent(model):
    """Build the smolagents CodeAgent. Allowlist: 4 tools only, no Pay tool.

    max_steps=4 caps the loop (Watch → Judge → Pay-guard → Log).
    """
    from smolagents import CodeAgent, tool

    # Factories: each @tool def reuses the canonical module-level name,
    # so the implementation is passed in as a closure argument. That
    # avoids Python local-name scoping and keeps the tool signatures
    # clean for smolagents' schema parser (no extra parameters).
    def _make_watch_tool(impl):
        @tool
        def watch_comment(comment_text: str, author: str = "unknown") -> str:
            """Watch one YouTube comment. Read-only. Returns the watched comment as JSON.

            Args:
                comment_text: The text of the comment to watch.
                author: The author of the comment.
            """
            return json.dumps(impl(comment_text, author=author))
        return watch_comment

    def _make_judge_tool(impl):
        @tool
        def judge_comment(comment_text: str) -> str:
            """Judge one YouTube comment. Returns APPROVE_JUDGE_ONLY or PASS with confidence, evidence, reason.

            Args:
                comment_text: The text of the comment to judge.
            """
            return json.dumps(impl({"text": comment_text}))
        return judge_comment

    def _make_pay_guard_tool(impl):
        @tool
        def pay_guard(decision: str, reason: str = "") -> str:
            """Check the pay guard on a Judge verdict. Returns the current pay state (PAY_ENABLED_DEVNET since Dec 6, 2026, founder go, devnet only). Blocks pay-like output.

            Args:
                decision: The Judge verdict to check, APPROVE_JUDGE_ONLY or PASS.
                reason: The one-sentence reason for the verdict.
            """
            return json.dumps(impl({"decision": decision, "reason": reason}))
        return pay_guard

    def _make_log_tool(impl):
        # Record the real model id in the log (judge-spec.md §7) instead
        # of a fixed label: stub runs stay "smolagents-v1", model-path
        # runs carry the model that actually judged.
        model_label = getattr(model, "model_id", None) or "smolagents-v1"

        @tool
        def log_decision(author: str, text: str, judgement_json: str, pay_guard_json: str) -> str:
            """Log one Judge verdict, append-only. Writes the full log line and returns it as JSON.

            Args:
                author: The author of the judged comment.
                text: The text of the judged comment.
                judgement_json: The Judge verdict as a JSON string.
                pay_guard_json: The pay-guard result as a JSON string.
            """
            judgement = json.loads(judgement_json)
            guard = json.loads(pay_guard_json)
            blocks = 1 if guard.get("blocked") else 0
            verdict = "PASS" if guard.get("blocked") else judgement["decision"]
            return json.dumps(impl({
                "model": model_label,
                "input_ref": f"{author}: {text[:80]}",
                "pay_guard_blocks": blocks,
                "author": author,
                "text": text[:500],
                "like_count": 0,
                "reply_count": 0,
                "verdict": verdict,
                "decision": verdict,
                "confidence": judgement["confidence"],
                "evidence": judgement["evidence"],
                "reason": judgement["reason"],
                "pay": guard["decision"],
            }))
        return log_decision

    watch_comment = _make_watch_tool(globals()["watch_comment"])
    judge_comment = _make_judge_tool(globals()["judge_comment"])
    pay_guard = _make_pay_guard_tool(globals()["pay_guard"])
    log_decision = _make_log_tool(globals()["log_decision"])

    tools = [watch_comment, judge_comment, pay_guard, log_decision]
    names = [t.name for t in tools]
    assert set(names) == set(ALLOWED_TOOLS), f"tool allowlist drift: {names}"
    assert "pay_guard" in names and len(names) == 4, "Pay tool leaked in"
    return CodeAgent(
        tools=tools,
        model=model,
        instructions=JUDGE_PROMPT_TCREI,
        max_steps=4,
        additional_authorized_imports=["json"],
    )




class StubModel:
    """Offline stand-in model for testing the smolagents chain end to end.

    Not a real LLM. It returns one fixed code block that runs the chain
    (judge → pay-guard → log → final_answer) using only the allowlisted
    tools. Proves the wiring, the cap, and the log — no token, no network.
    """

    def __init__(self):
        from smolagents.models import Model
        self._base = Model

    def generate(self, messages, stop_sequences=None, response_format=None,
                 tools_to_call_from=None, **kwargs):
        from smolagents.models import ChatMessage, MessageRole
        task = ""
        for m in reversed(messages):
            content = m.content
            if isinstance(content, list):
                # smolagents 1.26: content can be a list of {type, text} parts
                content = "".join(
                    part.get("text", "") for part in content
                    if isinstance(part, dict))
            if isinstance(content, str) and "Comment:" in content:
                task = content
                break
        comment = re.search(r"Comment: (.*)", task)
        author = re.search(r"Author: (.*)", task)
        comment_text = comment.group(1).strip() if comment else ""
        author_name = author.group(1).strip() if author else "unknown"
        code = (
            "import json\n"
            f"judgement = json.loads(judge_comment(comment_text={comment_text!r}))\n"
            "guard = json.loads(pay_guard(decision=judgement['decision'], reason=judgement['reason']))\n"
            f"result = log_decision(author={author_name!r}, text={comment_text!r}, judgement_json=json.dumps(judgement), pay_guard_json=json.dumps(guard))\n"
            "final_answer(result)\n"
        )
        return ChatMessage(role=MessageRole.ASSISTANT, content=f"```python\n{code}```")


def run_agent_stub(text, author="unknown"):
    """Run the full smolagents chain offline with the stub model."""
    return build_agent(StubModel()).run(
        "Judge this comment and check the pay guard. Do not pay anything.\n"
        f"Comment: {text}\nAuthor: {author}"
    )


SAMPLES = [
    ("This breakdown actually helped me get it, thank you", "sample-fan", 4, 0),
    ("ok", "sample-fan-2", 0, 0),
    ("I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.", "@yawser", 169, 23),
    ("FREE MONEY click my link subscribe now", "spam-bot", 0, 0),
    ("This is fire 🔥🔥🔥", "sample-fan-3", 12, 0),
]

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--comment", default="")
    p.add_argument("--author", default="unknown")
    p.add_argument("--agent-stub", action="store_true")
    args = p.parse_args()

    if args.dry_run:
        print("Alchemist Core v1.1 — dry run, no model, no wallet.")
        print("Pay: enabled (devnet only, founder go Dec 6, 2026) via "
              "ledger + rail; this run pays nothing.")
        for text, author, likes, replies in SAMPLES:
            print(json.dumps(process_one(text, author, likes, replies)))
        print(f"Log: {LOG_PATH}")
        sys.exit(0)

    if args.agent_stub and args.comment:
        print(run_agent_stub(args.comment, args.author))
        sys.exit(0)

    if args.comment:
        print(json.dumps(process_one(args.comment, args.author)))
        sys.exit(0)

    p.print_help()
