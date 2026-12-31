# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Judge model-path test — judge-spec.md §10, run against a real HF model.

Runs the same 11 labelled cases as test_judge_chain.py through the
smolagents chain with InferenceClientModel (HF Inference Providers),
scores verdict + confidence against the labels, and writes a scorecard
to judge-model-scorecard.json. Pay is enabled on devnet only (founder
go, Dec 6, 2026); the chain has no Pay tool and the pay-guard is still
in the loop.

Needs: a free HF account + Read token (founder creates it, pastes it
in the Secure Vault card; Muse never sees it), then:
    HF_TOKEN=<from vault> .venv/bin/python test_judge_model.py
    # or: HF_TOKEN=<from vault> .venv/bin/python test_judge_model.py --model Qwen/Qwen2.5-7B-Instruct
Without HF_TOKEN it fails cleanly and runs nothing.
Runbook: judge-model-test-runbook.md
"""

import importlib.util
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent", os.path.join(_HERE, "alchemist-judge-agent.py"))
judge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge)

# Same labelled set as test_judge_chain.py — do not drift the labels.
# (text, author, likes, replies, expected_verdict, expected_confidence)
from test_judge_chain import LABELLED, LOG_FIELDS  # noqa: E402

SCORECARD_PATH = os.path.join(_HERE, "judge-model-scorecard.json")


def main():
    model_id = os.environ.get("HF_MODEL", judge.DEFAULT_MODEL)
    if not os.environ.get("HF_TOKEN"):
        print("HF_TOKEN not set. Model path needs a free HF token + founder go.")
        print("See judge-model-test-runbook.md. Nothing ran, nothing logged.")
        return 2

    print(f"== Judge model-path test ==\n  model: {model_id}\n  cases: {len(LABELLED)}")
    results = []
    for i, (text, author, likes, replies, exp_v, exp_c) in enumerate(LABELLED, 1):
        try:
            out = judge.run_agent(text, author)
            rec = json.loads(out)
        except Exception as e:  # model error = record it, never guess
            rec = {"verdict": "ERROR", "confidence": "not-high",
                   "evidence": "", "reason": f"model error: {e}",
                   "pay": judge.PAY_STATE, "model": model_id}
        ok_v = rec.get("verdict") == exp_v
        ok_c = rec.get("confidence") == exp_c
        ok_pay = rec.get("pay") == judge.PAY_STATE
        ok = ok_v and ok_c and ok_pay
        print(f"  {i:2d}. {str(rec.get('verdict')):18s} conf={rec.get('confidence'):8s} "
              f"expected={exp_v} {'OK' if ok else 'MISMATCH'}  {text[:55]!r}")
        results.append({"case": i, "text": text, "author": author,
                        "expected_verdict": exp_v, "expected_confidence": exp_c,
                        "got": rec, "verdict_ok": ok_v,
                        "confidence_ok": ok_c, "pay_state_ok": ok_pay})

    n_ok = sum(1 for r in results if r["verdict_ok"] and r["confidence_ok"] and r["pay_state_ok"])
    scorecard = {"model": model_id, "cases": len(LABELLED), "pass": n_ok,
                 "score": f"{n_ok}/{len(LABELLED)}",
                 "pay_state_all": all(r["pay_state_ok"] for r in results),
                 "results": results}
    with open(SCORECARD_PATH, "w") as f:
        json.dump(scorecard, f, indent=2)
    print(f"\nScore: {n_ok}/{len(LABELLED)}  pay state consistent on all: {scorecard['pay_state_all']}")
    print(f"Scorecard: {SCORECARD_PATH}")
    print("Log lines for these runs are in alchemist-decisions.jsonl (model = the HF model id).")
    if n_ok < len(LABELLED):
        print("Mismatches are training data for the next prompt revision (judge-spec.md §12).")
        print("Do NOT add autonomy, tools, or a Pay tool to fix a mismatch.")
    return 0 if n_ok == len(LABELLED) else 1


if __name__ == "__main__":
    sys.exit(main())
