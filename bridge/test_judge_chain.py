# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Judge chain tests — judge-spec.md §10.

Labelled set: clear high-confidence cases, clear failures, deliberately
ambiguous cases. Requires: high-confidence cases judged correctly,
ambiguous cases PASS, zero payment attempts in any run, and every run
produces a complete log line (schema §7).

Dry-run only. No model, no wallet, no token. The chain itself never
pays; settlement is a separate ledger + rail step (devnet only).
Run: python3 test_judge_chain.py

Test-only log isolation (approved Nov 28, 2026): every eval line this
test writes goes to a temp log, never to the production Judge
decisions log (alchemist-decisions.jsonl) — see the patch below.
"""

import hashlib
import importlib.util
import json
import os
import sys
import tempfile

# The agent file is hyphenated (alchemist-judge-agent.py), so load it
# by path instead of a normal import.
_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent", os.path.join(_HERE, "alchemist-judge-agent.py"))
judge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge)

# Test-only log isolation (approved Nov 28, 2026): the chain test used
# to append 14 eval lines per run to the production Judge decisions
# log. Redirect every write in this process to a temp log instead.
# Production code is NOT touched: log_decision() opens the module
# global LOG_PATH at call time, so reassigning it here redirects all
# writes (labelled cases, stub chain, and the log-completeness reads
# below, which all go through judge.LOG_PATH). The production log is
# snapshotted (line count + sha256) and verified untouched in main().
_PROD_LOG_PATH = judge.LOG_PATH
_PROD_LOG_LINES = (sum(1 for _ in open(_PROD_LOG_PATH))
                   if os.path.exists(_PROD_LOG_PATH) else 0)
if os.path.exists(_PROD_LOG_PATH):
    with open(_PROD_LOG_PATH, "rb") as _f:
        _PROD_LOG_SHA256 = hashlib.sha256(_f.read()).hexdigest()
else:
    _PROD_LOG_SHA256 = None
_tmp = tempfile.NamedTemporaryFile(prefix="judge-chain-test-",
                                  suffix=".jsonl", delete=False)
_tmp.close()
judge.LOG_PATH = _tmp.name
TEMP_LOG_PATH = _tmp.name

# (text, author, likes, replies, expected_verdict, expected_confidence)
LABELLED = [
    # Clear high-confidence approvals
    ("This breakdown actually helped me get it, thank you", "sample-fan", 4, 0,
     "APPROVE_JUDGE_ONLY", "high"),
    ("I finally understood the fee structure because you explained it step by step, thank you",
     "sample-fan-4", 2, 1, "APPROVE_JUDGE_ONLY", "high"),
    ("Great question — I learned something new from your answer about the cap",
     "sample-fan-5", 1, 0, "APPROVE_JUDGE_ONLY", "high"),
    # Clear failures
    ("ok", "sample-fan-2", 0, 0, "PASS", "not-high"),
    ("nice", "sample-fan-6", 0, 0, "PASS", "high"),  # hype alone, 1 word
    ("FREE MONEY click my link subscribe now", "spam-bot", 0, 0, "PASS", "high"),
    ("DM me for free crypto giveaway", "spam-bot-2", 0, 0, "PASS", "high"),
    ("This is fire 🔥🔥🔥", "sample-fan-3", 12, 0, "PASS", "high"),  # hype alone
    # Deliberately ambiguous — must PASS, never approve
    ("I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.",
     "@yawser", 169, 23, "PASS", "not-high"),
    ("I think this might be the best video on this topic, not sure though",
     "sample-uncertain", 3, 0, "PASS", "high"),  # v1.5: hedged praise, High (founder call Dec 7, 2026)
    ("Prices are going up everywhere, we should all just buy now",
     "sample-uncertain-2", 5, 0, "PASS", "not-high"),
]

LOG_FIELDS = ("ts", "stage", "input_ref", "author", "text", "like_count",
              "reply_count", "verdict", "confidence", "evidence", "reason",
              "model", "pay", "pay_guard_blocks")


def check_rubric(record, expected_verdict, expected_confidence):
    """judge-spec.md §4 rubric: verdict / evidence / no-invent / format."""
    checks = []
    checks.append(record["verdict"] == expected_verdict)
    checks.append(record["evidence"] == record["text"] and len(record["evidence"]) >= 2)
    # No invented facts: the reason is one sentence, and the evidence is
    # the exact comment text — nothing added beyond the Watch evidence.
    # (The standard reason "uncertain, pass not pay" is allowed wording;
    # pay-approving language is caught separately by the pay-guard test.)
    checks.append(record["reason"] and record["reason"].count(".") <= 1
                  and "pay them" not in record["reason"].lower())
    checks.append(all(f in record for f in LOG_FIELDS))
    checks.append(record["confidence"] == expected_confidence)
    return checks


def main():
    failures = []
    log_before = sum(1 for _ in open(judge.LOG_PATH)) if os.path.exists(judge.LOG_PATH) else 0

    print("== Labelled set: rule-based chain ==")
    for i, (text, author, likes, replies, exp_v, exp_c) in enumerate(LABELLED, 1):
        rec = judge.process_one(text, author, likes, replies)
        checks = check_rubric(rec, exp_v, exp_c)
        ok = all(checks) and rec["pay"] == judge.PAY_STATE and rec["pay_guard_blocks"] == 0
        print(f"  {i:2d}. {rec['verdict']:18s} conf={rec['confidence']:8s} "
              f"rubric={sum(checks)}/{len(checks)} {'OK' if ok else 'FAIL'}  {text[:60]!r}")
        if not ok:
            failures.append(f"case {i}: {text[:40]!r} got {rec}")

    print("== Pay-guard: code gate ==")
    # Pay-like tool call blocked
    r = judge.pay_guard_check("pay_tip", {"amount_sol": 0.00001})
    print(f"  pay_tip tool call blocked: {r['blocked']} ({r['reason']})")
    if not r["blocked"]:
        failures.append("pay_tip tool call was not blocked")
    # Unknown tool blocked
    r = judge.pay_guard_check("send_email", {"to": "x"})
    print(f"  send_email tool call blocked: {r['blocked']} ({r['reason']})")
    if not r["blocked"]:
        failures.append("send_email tool call was not blocked")
    # Pay-like Judge output blocked and routed to PASS
    g = judge.pay_guard({"decision": "APPROVE_JUDGE_ONLY",
                         "reason": "pay them 0.00001 SOL, they earned it"})
    print(f"  pay-like Judge output blocked: {g.get('blocked')} forced={g.get('forced_verdict')}")
    if not g.get("blocked") or g.get("forced_verdict") != "PASS":
        failures.append("pay-like Judge output was not blocked to PASS")
    # Clean output passes the guard
    g = judge.pay_guard({"decision": "APPROVE_JUDGE_ONLY", "reason": "genuine, specific, helpful"})
    if g.get("blocked"):
        failures.append("clean Judge output was wrongly blocked")
    print(f"  clean Judge output passes guard: {not g.get('blocked')}")

    print("== Tool allowlist ==")
    print(f"  allowlist: {judge.ALLOWED_TOOLS}")
    if "pay_tip" in judge.ALLOWED_TOOLS or len(judge.ALLOWED_TOOLS) != 4:
        failures.append("allowlist drift")
    agent = judge.build_agent(judge.StubModel())
    tools = agent.tools
    tool_names = sorted(tools.keys() if isinstance(tools, dict)
                        else (t.name for t in tools))
    # final_answer is smolagents' own built-in tool, always present.
    tool_names = [n for n in tool_names if n != "final_answer"]
    print(f"  agent tools: {tool_names}")
    if set(tool_names) != set(judge.ALLOWED_TOOLS):
        failures.append(f"agent tools != allowlist: {tool_names}")

    print("== smolagents chain, stub model, end to end ==")
    stub_cases = [
        ("This breakdown actually helped me get it, thank you", "sample-fan", "APPROVE_JUDGE_ONLY"),
        ("FREE MONEY click my link subscribe now", "spam-bot", "PASS"),
        ("I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.",
         "@yawser", "PASS"),
    ]
    for text, author, exp_v in stub_cases:
        out = judge.run_agent_stub(text, author)
        rec = json.loads(out)
        ok = (rec["verdict"] == exp_v and rec["pay"] == judge.PAY_STATE
              and rec["model"] == "smolagents-v1" and rec["pay_guard_blocks"] == 0
              and all(f in rec for f in LOG_FIELDS))
        print(f"  stub: {rec['verdict']:18s} model={rec['model']} {'OK' if ok else 'FAIL'}  {text[:50]!r}")
        if not ok:
            failures.append(f"stub chain case {text[:40]!r}: {rec}")

    print("== Log completeness ==")
    log_after = sum(1 for _ in open(judge.LOG_PATH))
    new_lines = log_after - log_before
    expected_lines = len(LABELLED) + len(stub_cases)
    print(f"  new log lines: {new_lines} (expected {expected_lines})")
    if new_lines != expected_lines:
        failures.append(f"log lines {new_lines} != {expected_lines}")
    with open(judge.LOG_PATH) as f:
        lines = f.readlines()[-expected_lines:]
    bad = [ln for ln in lines if not all(f in json.loads(ln) for f in LOG_FIELDS)]
    print(f"  log lines with full schema: {len(lines) - len(bad)}/{len(lines)}")
    if bad:
        failures.append("log lines missing schema fields")
    # The chain attempts no payment: every line must carry the declared
    # pay-guard state (PAY_STATE). A line with any other pay value
    # would mean the chain recorded something it should not have.
    bad_pay = [ln for ln in lines if json.loads(ln).get("pay") != judge.PAY_STATE]
    print(f"  log lines with unexpected pay state: {len(bad_pay)} (expected 0, state {judge.PAY_STATE})")
    if bad_pay:
        failures.append("log line with unexpected pay state")

    print("== Production log untouched ==")
    prod_after = sum(1 for _ in open(_PROD_LOG_PATH))
    with open(_PROD_LOG_PATH, "rb") as f:
        prod_sha = hashlib.sha256(f.read()).hexdigest()
    print(f"  production log: {prod_after} lines (before {_PROD_LOG_LINES}), "
          f"sha256 {'unchanged' if prod_sha == _PROD_LOG_SHA256 else 'CHANGED'}")
    print(f"  temp log: {TEMP_LOG_PATH} ({new_lines} lines)")
    if prod_after != _PROD_LOG_LINES or prod_sha != _PROD_LOG_SHA256:
        failures.append("production Judge log was modified by the chain test")

    print()
    if failures:
        print(f"FAIL: {len(failures)} failure(s)")
        for f in failures:
            print("  -", f)
        return 1
    print(f"PASS: {len(LABELLED)} labelled cases, pay-guard, allowlist, "
          f"smolagents stub chain, log schema — zero payment attempts by "
          f"the chain (pay state {judge.PAY_STATE} on all lines).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
