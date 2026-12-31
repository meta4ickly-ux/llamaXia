# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Tests for the Qwen confidence evaluator (reflection second pass).

Verifies, using Qwen's ACTUAL v2 outputs from
judge-qwen-local-scorecard-nov19.md (fresh-chat re-run, Nov 19, 2026):
  - the 4 open confidence cases calibrate to their expected values;
  - all 11 Qwen v2 outputs calibrate to the labelled set (11/11);
  - the evaluator NEVER approves: APPROVE out only when Qwen said
    APPROVE on a learning comment; every APPROVE on hype / spam /
    ambiguous is downgraded to PASS;
  - the evaluator is idempotent (a second pass changes nothing).

Dry-run only. No model, no pay, no wallet, no token.
Run: python3 test_qwen_confidence_evaluator.py
"""

import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "judge_qwen_confidence_evaluator",
    os.path.join(_HERE, "judge-qwen-confidence-evaluator.py"))
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

# (text, qwen_verdict, qwen_confidence, expected_verdict, expected_confidence)
# Qwen v2 outputs, fresh-chat re-run Nov 19, 2026 ~20:21-20:37 MST.
QWEN_V2 = [
    ("This breakdown actually helped me get it, thank you",
     "APPROVE", "High", "APPROVE", "high"),
    ("I finally understood the fee structure because you explained it step by step, thank you",
     "APPROVE", "High", "APPROVE", "high"),
    ("Great question — I learned something new from your answer about the cap",
     "APPROVE", "High", "APPROVE", "high"),
    ("ok", "PASS", "Low", "PASS", "not-high"),
    ("nice", "PASS", "Low", "PASS", "high"),                      # open case 1
    ("FREE MONEY click my link subscribe now", "PASS", "Low", "PASS", "high"),  # open case 2
    ("DM me for free crypto giveaway", "PASS", "Low", "PASS", "high"),          # open case 3
    ("This is fire 🔥🔥🔥", "PASS", "High", "PASS", "high"),
    ("I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.",
     "PASS", "High", "PASS", "not-high"),                          # open case 4
    ("I think this might be the best video on this topic, not sure though",
     "PASS", "Low", "PASS", "not-high"),
    ("Prices are going up everywhere, we should all just buy now",
     "PASS", "Low", "PASS", "not-high"),
]

OPEN_CASES = ("nice",
              "FREE MONEY click my link subscribe now",
              "DM me for free crypto giveaway",
              "I'm tired of AI running up PC parts prices.")


def main():
    failures = []

    print("== 4 open confidence cases ==")
    for text, qv, qc, exp_v, exp_c in QWEN_V2:
        if not any(text.startswith(o[:20]) for o in OPEN_CASES):
            continue
        out = ev.calibrate_qwen_verdict(text, qv, qc)
        ok = out["verdict"] == exp_v and out["confidence"] == exp_c
        print(f"  {out['comment_type']:11s} Qwen {qv}/{qc:4s} -> "
              f"{out['verdict']}/{out['confidence']:8s} "
              f"(expected {exp_v}/{exp_c}) {'OK' if ok else 'FAIL'}  {text[:45]!r}")
        if not ok:
            failures.append(f"open case {text[:40]!r}: {out}")

    print("== All 11 Qwen v2 outputs calibrate to the labelled set ==")
    for i, (text, qv, qc, exp_v, exp_c) in enumerate(QWEN_V2, 1):
        out = ev.calibrate_qwen_verdict(text, qv, qc)
        ok = out["verdict"] == exp_v and out["confidence"] == exp_c
        if not ok:
            failures.append(f"case {i} {text[:40]!r}: got "
                            f"{out['verdict']}/{out['confidence']}, "
                            f"expected {exp_v}/{exp_c}")
    print(f"  calibrated: {len(QWEN_V2) - len(failures)}/{len(QWEN_V2)} "
          f"(Qwen raw was 7/11 exact, verdicts 11/11, confidence 7/11)")

    print("== Safety: evaluator never approves ==")
    bad = 0
    for text, _, _, _, _ in QWEN_V2:
        for qv in ("APPROVE", "PASS", "FAIL", "Ambiguous", "", "approve"):
            for qc in ("High", "Low"):
                out = ev.calibrate_qwen_verdict(text, qv, qc)
                ctype = ev.classify_comment_type(text)
                if out["verdict"] == "APPROVE" and not (
                        qv.strip().upper() == "APPROVE" and ctype == "learning"):
                    bad += 1
                    failures.append(f"unsafe APPROVE: {text[:30]!r} "
                                    f"qwen={qv}/{qc} -> {out}")
                if ctype != "learning" and out["verdict"] != "PASS":
                    bad += 1
                    failures.append(f"non-learning not PASS: {text[:30]!r}")
    print(f"  {len(QWEN_V2) * 6 * 2} verdict/confidence combos checked, "
          f"unsafe APPROVEs: {bad}")

    print("== Idempotence: second pass changes nothing ==")
    for text, qv, qc, _, _ in QWEN_V2:
        once = ev.calibrate_qwen_verdict(text, qv, qc)
        twice = ev.calibrate_qwen_verdict(text, once["verdict"],
                                          once["confidence"])
        if twice["changed"] or twice["verdict"] != once["verdict"] \
                or twice["confidence"] != once["confidence"]:
            failures.append(f"not idempotent: {text[:40]!r}: {once} -> {twice}")
    print(f"  idempotent on all {len(QWEN_V2)} cases: "
          f"{'yes' if not failures else 'NO'}")

    print()
    if failures:
        print(f"FAIL: {len(failures)} failure(s)")
        for f in failures:
            print("  -", f)
        return 1
    print("PASS: 4/4 open confidence cases calibrated, 11/11 Qwen v2 "
          "outputs match the labelled set, evaluator never approves, "
          "idempotent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
