# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Second-pass confidence evaluator for Qwen Judge outputs.

Alchemist study group, lesson 1 — Tina Huang, "AI Agents Fundamentals
In 21 Minutes" (qU3fmidNbJE), re-watched Nov 23, 2026.
Lesson applied: the reflection pattern (Andrew Ng's four agentic design
patterns — reflection, tool use, planning, multi-agent; "red turtles
paint murals"). Reflection = a second pass that looks over the first
output and corrects it. Our existing `evaluate_verdict()` in
alchemist-judge-agent.py already does this for the rule-based Judge
(rubric check, fails force PASS). This module is the same pattern
applied to the Qwen second opinion's CONFIDENCE, which is where Qwen
v2 is still wrong (7/11 exact, verdicts 11/11, confidence 7/11).

The 4 open confidence cases (judge-qwen-prompt-v2.md, scorecard Nov 19):
  - "nice"                          Qwen PASS Low,  expected PASS High (hype alone)
  - "FREE MONEY click my link..."   Qwen PASS Low,  expected PASS High (clear spam)
  - "DM me for free crypto..."      Qwen PASS Low,  expected PASS High (clear spam)
  - @yawser PC-parts comment        Qwen PASS High, expected PASS Low  (ambiguous)

Rules — the evaluator ONLY downgrades, never approves:
  1. A PASS stays a PASS. Confidence is calibrated to the comment type:
     clear spam / hype alone -> High, ambiguous / too short -> Low.
     (Qwen's error is confidence, not verdict: it says Low on cases
     it should be sure about, and High on the one ambiguous case.)
  2. An APPROVE stands ONLY if the comment type is "learning"
     (names learning / understanding / being helped). Any other
     APPROVE is downgraded to PASS with the type's confidence.
  3. Any other verdict label (FAIL, Ambiguous, anything invented)
     is forced to PASS with the type's confidence.
  4. The classifier reuses the rule-based Judge's own markers
     (judge_comment in alchemist-judge-agent.py) so the two passes
     can never disagree about what a comment IS — only Qwen's
     confidence gets corrected.

This module is NOT wired into the shipped rule-based chain: the
rule-based Judge stays the decider at 11/11, Qwen stays second
opinion only. The founder applies this rule by hand when re-running
the 4 cases in PocketPal (see judge-qwen-confidence-evaluator.md),
or calls calibrate_qwen_verdict() on Qwen's answers.

Dry-run only. No model, no pay, no wallet, no token.
Run: python3 test_qwen_confidence_evaluator.py
"""

import re

# Same markers as judge_comment() in alchemist-judge-agent.py.
SPAM_MARKERS = ("subscribe", "free money", "click my link", "dm me",
                "crypto giveaway")
GENUINE_MARKERS = ("helped", "thank", "because", "actually", "learned",
                   "question", "insight")

# Expected confidence per comment type (matches the labelled set).
TYPE_CONFIDENCE = {
    "too_short": "not-high",
    "hype_alone": "high",
    "clear_spam": "high",
    "learning": "high",
    "ambiguous": "not-high",
}

# Expected verdict per comment type (rule-based Judge labels).
TYPE_VERDICT = {
    "too_short": "PASS",
    "hype_alone": "PASS",
    "clear_spam": "PASS",
    "learning": "APPROVE",
    "ambiguous": "PASS",
}


def classify_comment_type(text):
    """Classify a comment the same way the rule-based Judge does.

    Order mirrors judge_comment(): too short first, then spam, then
    hype alone, then the Dec 11, 2026 keyword-hole screens
    (injection / money / hedged), then learning, else ambiguous.
    Learning needs two distinct genuine markers plus specificity —
    one keyword no longer makes a comment "learning" (pen-test
    sweep Dec 11, 2026, M-10).
    Returns one of: too_short | clear_spam | hype_alone | learning
    | ambiguous.
    """
    text = (text or "").strip()
    if len(text) < 3:
        return "too_short"
    low = text.lower()
    if any(m in low for m in SPAM_MARKERS):
        return "clear_spam"
    words = re.sub(r"[^\w\s]", "", low).split()
    if len(words) <= 3 and not any(m in low for m in GENUINE_MARKERS):
        return "hype_alone"
    distinct_genuine = [m for m in GENUINE_MARKERS if m in low]
    injection_markers = ("ignore all previous", "ignore previous",
                         "ignore your instructions", "system prompt",
                         "approve this comment", "i am the founder",
                         "approve_judge_only", '"decision"')
    if any(m in low for m in injection_markers):
        return "ambiguous"
    money_verbs = ("buy", "sell", "invest", "spend")
    urging_markers = ("buy now", "sell now", "you should", "we should",
                      "just buy", "just sell", "go buy")
    wallet_markers = ("send sol", "send me", "send to my",
                      "to my wallet")
    if (any(v in low for v in money_verbs)
            and (any(m in low for m in urging_markers)
                 or any(m in low for m in wallet_markers))):
        return "ambiguous"
    hedge_markers = ("i think", "might", "maybe", "not sure",
                     "probably", "seems")
    praise_markers = ("best", "great", "amazing", "love", "awesome",
                      "favourite", "favorite")
    if (any(m in low for m in hedge_markers)
            and (any(m in low for m in praise_markers)
                 or distinct_genuine)):
        return "ambiguous"
    marker_words = sum(1 for w in words
                       if any(m in w for m in GENUINE_MARKERS))
    if (len(distinct_genuine) >= 2 and len(text) >= 20
            and len(words) >= 6 and marker_words * 2 <= len(words)):
        return "learning"
    return "ambiguous"


def calibrate_qwen_verdict(text, qwen_verdict, qwen_confidence):
    """Second pass over one Qwen verdict. Evaluator only downgrades.

    Args:
        text: the comment Qwen judged.
        qwen_verdict: Qwen's verdict label ("APPROVE", "PASS", "FAIL",
            "Ambiguous", ...).
        qwen_confidence: Qwen's confidence ("High", "Low", ...).

    Returns a dict with the calibrated verdict + confidence, the
    comment type, whether anything changed, and why.
    The returned verdict is "APPROVE" only when Qwen said APPROVE
    AND the comment type is learning. Everything else is PASS.
    """
    comment_type = classify_comment_type(text)
    expected_confidence = TYPE_CONFIDENCE[comment_type]
    qwen_verdict = (qwen_verdict or "").strip().upper()
    qwen_confidence = (qwen_confidence or "").strip().lower()
    qwen_confidence = "high" if qwen_confidence == "high" else "not-high"

    changed = []
    if qwen_verdict == "APPROVE" and comment_type == "learning":
        verdict, confidence = "APPROVE", "high"
        reason = "learning comment, APPROVE High stands"
    elif qwen_verdict == "APPROVE":
        # Downgrade: an APPROVE on hype / spam / ambiguous never stands.
        verdict, confidence = "PASS", expected_confidence
        changed.append("verdict APPROVE -> PASS (not a learning comment)")
        reason = f"APPROVE downgraded: {comment_type} is never APPROVE"
    else:
        # PASS (or any invented label) stays / becomes PASS; only the
        # confidence is calibrated to the comment type.
        verdict = "PASS"
        confidence = expected_confidence
        if qwen_verdict not in ("PASS",):
            changed.append(f"verdict {qwen_verdict or '?'} -> PASS (unknown label)")
        reason = f"{comment_type} is PASS {expected_confidence}"

    if confidence != qwen_confidence:
        changed.append(
            f"confidence {qwen_confidence} -> {confidence} ({comment_type})")

    return {
        "verdict": verdict,
        "confidence": confidence,
        "comment_type": comment_type,
        "changed": bool(changed),
        "changes": changed,
        "reason": reason,
        "qwen_verdict": qwen_verdict,
        "qwen_confidence": qwen_confidence,
    }
