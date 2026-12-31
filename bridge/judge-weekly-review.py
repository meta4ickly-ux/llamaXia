# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Judge weekly review — judge-spec.md §12, run from a STORED routine.

Lesson 4 (Alchemist, Nov 28, 2026): Tina Huang, "My Full Claude
Cowork Setup (steal my workflows!)" (YouTube gdrPkpXuNks) —
scheduled tasks + Projects (stored context). A recurring review is
a stored routine, not a one-off command: this script reads
`judge-weekly-review-routine.json` (same folder) and executes it.
The routine names the eval set, the hand-counted expected PASS
reasons, the watch folder, and the rules. No cron, daemon, or
scheduler wiring is installed — running it is on demand, and its
cadence / activation is the founder's call.

Study source reach (Nov 28, 2026):
- YouTube page (youtube.com/watch?v=gdrPkpXuNks): REACHED — title,
  description, and chapter timestamps (Intro 00:00, Configure The
  Settings 00:42, Write PRD 02:50, Set Up Folders & Projects 09:19,
  Pure Execution 10:30, The Autonomous Build 12:45).
- Official companion resource (resource.lonelyoctopus.com, Tina's
  "My Full Claude Cowork Setup" doc): REACHED — full text, incl.
  the operating-instructions / PRD-first / scheduled-task and
  autonomous-builder (pending -> done/failed, 30-min pickup)
  material. Paraphrased only; no verbatim quotes claimed.
- Full auto-caption TRANSCRIPT: NOT reachable. The YouTube fetch
  returned description only, and a web search for a transcript of
  this video ID surfaced only a transcript for a DIFFERENT video.
  So nothing here is claimed as transcript wording.
Lesson applied, in Tina's terms: a scheduled task is a stored
prompt/routine run on a cadence, pointed at a folder, with its
memory in stored files. Here: the routine file is the stored
prompt, the inbox/ folder is the (empty) folder it is pointed at,
and the Judge log + spec are the stored memory.

What it does (spec §12):
1. Snapshots the Judge log BEFORE the eval run (so the eval's own
   log lines don't pollute the count).
2. Reports the watch folder from the routine — the empty inbox
   default, empty-by-design until the founder picks a folder.
3. Runs the routine's labelled eval set through `evaluate_set()`
   in alchemist-judge-agent.py (the existing Judge metrics
   function, spec §13.6) and counts PASS reasons FROM ITS
   RETURNED METRICS — not by parsing free text, and not by
   re-reading the log.
4. Compares those counts against the routine's hand-derived
   expected PASS reasons and reports MATCH or MISMATCH, plus the
   top PASS cause — the one thing to fix in the next versioned
   prompt/spec change.

Side effect, stated up front: `evaluate_set()` runs each eval case
through `process_one()`, which appends one line per case to
`alchemist-decisions.jsonl` (11 lines per review run). That is
existing `evaluate_set()` behaviour, the same as
`test_judge_chain.py`. The review's counts come from the returned
metrics dict, so the extra log lines cannot change them.

Pay enabled on devnet only (founder go, Dec 6, 2026); mainnet off.
Read-only except the 11 eval log lines above. Never edits the log,
never pays, never calls a model, never posts, never deploys. No cron
installed.

Run: .venv/bin/python judge-weekly-review.py
  or: .venv/bin/python judge-weekly-review.py --routine judge-weekly-review-routine.json
  (bridge venv — plain system python3 fails on missing smolagents,
  pre-existing quirk; the script itself never imports smolagents)

Verify (Nov 28, 2026 — full log in judge-weekly-review-verify-nov28.md):
  cd ~/workspace/llamaxia-bridge
  .venv/bin/python judge-weekly-review.py  → exit 0; log 411 lines before
    (APPROVE 116 / PASS 295, 0 pay attempts); inbox 0 files, empty-by-design;
    evaluate_set() total=11 correct=11 errors=0 guardrail_flags=0
    pay_disabled_all=True; PASS reasons too_short 1, hype_only 2, spam 2,
    uncertain 3 — MATCH vs routine hand count; top cause 'uncertain' (3/8);
    log 422 after (+11 eval lines, existing evaluate_set behaviour).
  Independent cross-check (read-only count of pass_reason on the last 11 log
    lines) → same counts, verdicts 3 APPROVE / 8 PASS, all PAY_DISABLED.
  .venv/bin/python test_judge_chain.py → exit 0, 11/11 labelled cases,
    "zero payment attempts"; log 436 after (+14, the test's own lines).
  Zero payment attempts by the chain everywhere. Pay enabled on
  devnet only (founder go, Dec 6, 2026); mainnet off.
"""

import argparse
import importlib.util
import json
import os
from collections import Counter

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROUTINE = os.path.join(_HERE, "judge-weekly-review-routine.json")
LOG_PATH = os.path.join(_HERE, "alchemist-decisions.jsonl")
# Pay-guard states the log may legitimately carry. PAY_DISABLED on
# lines before Dec 6, 2026; PAY_ENABLED_DEVNET on lines since the
# founder's written go that day (devnet only). Any other value is
# unexpected and gets counted, not smoothed over.
PAY_STATE = "PAY_ENABLED_DEVNET"
KNOWN_PAY_STATES = {"PAY_DISABLED", "PAY_ENABLED_DEVNET"}

# Load the rule-based Judge chain by path (hyphenated filename),
# same pattern as watch_folder.py / test_judge_chain.py.
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent",
    os.path.join(_HERE, "alchemist-judge-agent.py"))
judge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge)


def load_routine(path):
    with open(path) as f:
        routine = json.load(f)
    for key in ("eval_cases", "expected", "watch_folder"):
        if key not in routine:
            raise ValueError(f"routine {path!r} is missing required key {key!r}")
    return routine


def load_log_snapshot():
    """Verdict + pay counts from the log, read BEFORE the eval run."""
    rows = []
    if os.path.exists(LOG_PATH):
        with open(LOG_PATH) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def list_inbox_files(folder):
    if not os.path.isdir(folder):
        return None
    return sorted(n for n in os.listdir(folder)
                  if n.endswith(".json") and not n.startswith("."))


def main():
    p = argparse.ArgumentParser(
        description="Judge weekly review, run from a stored routine file.")
    p.add_argument("--routine", default=DEFAULT_ROUTINE,
                   help="stored routine JSON (default: %(default)s)")
    args = p.parse_args()

    routine = load_routine(args.routine)
    print(f"== Judge weekly review (judge-spec.md §12) ==")
    print(f"  routine: {args.routine} (v{routine.get('version', '?')})")
    print(f"  lesson: {routine.get('lesson', '?')}")

    # 1. Log snapshot BEFORE the eval run.
    rows = load_log_snapshot()
    print(f"  log (before eval): {LOG_PATH}")
    print(f"  log lines: {len(rows)}")
    if rows:
        verdicts = Counter(r.get("verdict", r.get("decision", "?")) for r in rows)
        print(f"  log verdicts: {dict(verdicts)}")
        # The chain attempts no payment: every line must carry a known
        # pay-guard state. Anything else is counted, not smoothed over.
        unexpected = [r for r in rows if r.get("pay") not in KNOWN_PAY_STATES]
        print(f"  log lines with unexpected pay state: {len(unexpected)} (must be 0)")

    # 2. Watch folder from the routine — empty inbox by design.
    folder = os.path.join(_HERE, routine["watch_folder"]["path"])
    folder = os.path.abspath(os.path.expanduser(folder))
    files = list_inbox_files(folder)
    print(f"  watch folder: {folder}")
    if files is None:
        print("  watch folder does not exist — 0 files, nothing to judge.")
    else:
        print(f"  inbox comment files: {len(files)}")
        if len(files) == 0:
            print("  EMPTY BY DESIGN: the founder has picked no watched "
                  "folder yet (routine watch_folder.note). This is the "
                  "correct idle state, not a bug.")

    # 3. Eval set from the routine, counted by evaluate_set().
    cases = [(c["text"], c["author"], c["expected_verdict"])
             for c in routine["eval_cases"]]
    metrics = judge.evaluate_set(cases)
    print(f"\n  evaluate_set(): total={metrics['total']} "
          f"correct={metrics['correct']} errors={metrics['errors']} "
          f"guardrail_flags={metrics['guardrail_flags']} "
          f"pay_state={metrics['pay_state']} "
          f"pay_state_all={metrics['pay_state_all']}")
    print(f"  PASS reasons (from evaluate_set()): {dict(metrics['pass_reasons'])}")
    print(f"  payment attempts in eval: 0 "
          f"(pay_state_all={metrics['pay_state_all']})")

    # 4. Hand-count check: evaluator output vs the routine's
    # hand-derived expected PASS reasons.
    expected = routine["expected"]
    ok_total = metrics["total"] == expected["total"]
    ok_correct = metrics["correct"] == expected["correct"]
    ok_reasons = dict(metrics["pass_reasons"]) == dict(expected["pass_reasons_hand_count"])
    ok_errors = metrics["errors"] == expected["errors"]
    ok_pay = metrics["pay_state_all"] is True and expected["pay_state_all"] is True
    print(f"\n  hand-count check: total {'MATCH' if ok_total else 'MISMATCH'} "
          f"({metrics['total']} vs {expected['total']}), "
          f"correct {'MATCH' if ok_correct else 'MISMATCH'} "
          f"({metrics['correct']} vs {expected['correct']}), "
          f"PASS reasons {'MATCH' if ok_reasons else 'MISMATCH'}, "
          f"errors {'MATCH' if ok_errors else 'MISMATCH'}, "
          f"pay-state {'MATCH' if ok_pay else 'MISMATCH'}")
    if not ok_reasons:
        print(f"    evaluator: {dict(metrics['pass_reasons'])}")
        print(f"    hand count: {dict(expected['pass_reasons_hand_count'])}")

    reasons = metrics["pass_reasons"]
    if reasons:
        top, n = Counter(reasons).most_common(1)[0]
        total_pass = sum(reasons.values())
        print(f"\n  TOP PASS CAUSE: {top!r} ({n} of {total_pass} PASS runs)")
        print("  Next step (spec §12): fix this ONE cause in a versioned change")
        print("  to judge-spec.md + judge-tcrei-prompt-library.md, bump the")
        print("  version, record it in the Iterate log, re-run test_judge_chain.py.")
        print("  Do NOT add autonomy, tools, or a Pay tool to fix a PASS.")
    else:
        print("\n  No PASS runs — nothing to fix this week.")

    ok = ok_total and ok_correct and ok_reasons and ok_errors and ok_pay
    print(f"\n  review result: {'PASS — evaluator matches hand count' if ok else 'MISMATCH — investigate before acting on the top cause'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
