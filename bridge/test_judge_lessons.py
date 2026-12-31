# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Tests for the Alchemist lesson implementations (Nov 16, 2026).

Covers, all offline, no model, no wallet (the chain itself never
pays; settlement is a separate ledger + rail step, devnet only):
- Pattern router (Step-by-Step Guide, 8QQjOSB0ERo)
- Context compression (Context Engineering, jLuwLJBQkIs)
- Evaluator-optimizer second pass (Building AI Agents, _Udb5NC6vTI)
- MCP server (MCP In 26 Minutes, kOhLoixrJXo)

Run: .venv/bin/python test_judge_lessons.py
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

# The agent file is hyphenated (alchemist-judge-agent.py), so load it
# by path instead of a normal import — same pattern as test_judge_chain.py.
_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent", os.path.join(_HERE, "alchemist-judge-agent.py"))
_agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_agent)
sys.modules["alchemist_judge_agent"] = _agent

from alchemist_judge_agent import (  # noqa: E402
    classify_pass_reason,
    compress_evidence,
    evaluate_set,
    evaluate_verdict,
    process_one,
    route_comment,
    screen_output,
)
from mcp_judge_server import handle  # noqa: E402
import mcp_judge_server  # noqa: E402 — for its own agent module object (below)

# Pen-test Dec 9, 2026 (M-9): MCP log_decision requires the token.
# Test-only token, set in-process only, never a real credential.
os.environ["LLAMAXIA_MCP_TOKEN"] = "test-only-mcp-token"
_MCP_TEST_TOKEN = "test-only-mcp-token"

# Test-only log isolation (Dec 7, 2026 — same approved Nov 28 pattern as
# test_judge_chain.py): the lessons test used to append its process_one
# calls to the production Judge decisions log (539 → 563 lines during
# the Dec 7 v1.5 verification). Redirect every write in this process to
# a temp log instead. Production code is NOT touched: log_decision()
# opens the module global LOG_PATH at call time, so reassigning it here
# redirects all writes. NOTE: mcp_judge_server loads its OWN module
# object of the agent, so its LOG_PATH must be redirected too — the
# handle() tools/call log_decision check writes through that object.
_PROD_LOG_PATH = _agent.LOG_PATH
_PROD_LOG_LINES = (sum(1 for _ in open(_PROD_LOG_PATH))
                   if os.path.exists(_PROD_LOG_PATH) else 0)
if os.path.exists(_PROD_LOG_PATH):
    with open(_PROD_LOG_PATH, "rb") as _f:
        _PROD_LOG_SHA256 = hashlib.sha256(_f.read()).hexdigest()
else:
    _PROD_LOG_SHA256 = None
_tmp = tempfile.NamedTemporaryFile(prefix="judge-lessons-test-",
                                  suffix=".jsonl", delete=False)
_tmp.close()
_agent.LOG_PATH = _tmp.name
mcp_judge_server._agent.LOG_PATH = _tmp.name
TEMP_LOG_PATH = _tmp.name

passed = 0


def check(name, cond):
    global passed
    assert cond, f"FAIL: {name}"
    passed += 1
    print(f"  ok: {name}")


print("Pattern router")
check("spam routes to spam", route_comment("FREE MONEY click my link subscribe now") == "spam")
check("question routes to question", route_comment("How did you learn this?") == "question")
check("substantive routes to substantive", route_comment("This breakdown actually helped me get it, thank you") == "substantive")
check("short routes to short", route_comment("ok") == "short")
check("praise routes to praise", route_comment("This is fire") == "praise")

print("Context compression")
check("short text unchanged", compress_evidence("hello world") == "hello world")
long_text = ("This is fire. " * 20) + "This breakdown actually helped me get it because it showed the steps. " + ("Wow. " * 20)
compressed = compress_evidence(long_text)
check("long text capped at 300", len(compressed) <= 300)
check("compressed keeps the substantive sentence", "helped me get it" in compressed)
check("compressed drops pure hype", "This is fire" not in compressed)

print("Evaluator-optimizer")
good = {"decision": "APPROVE_JUDGE_ONLY", "confidence": "high",
        "evidence": "This breakdown actually helped me get it, thank you",
        "reason": "genuine, specific, helpful"}
check("good verdict passes rubric",
      evaluate_verdict(good, "This breakdown actually helped me get it, thank you")["rubric_pass"])
bad = {"decision": "APPROVE_JUDGE_ONLY", "confidence": "high",
       "evidence": "invented quote not in the comment",
       "reason": "genuine, specific, helpful"}
ev = evaluate_verdict(bad, "This breakdown actually helped me get it, thank you")
check("invented evidence fails rubric", not ev["rubric_pass"] and "evidence_not_exact_quote" in ev["failed"])
check("evaluator forces PASS in the chain",
      process_one("FREE MONEY click my link subscribe now", "spam-bot")["verdict"] == "PASS")
rec = process_one("This breakdown actually helped me get it, thank you", "fan")
check("chain records pattern", rec["pattern"] == "substantive")
check("chain records evaluator pass", rec["evaluator_pass"] is True)
check("chain records compressed evidence", "evidence_compressed" in rec)

print("Guardrails + error handling (Zero To Your First AI Agent, DV0Ln7HRyJQ)")
abusive = {"decision": "APPROVE_JUDGE_ONLY", "confidence": "high",
           "evidence": "I hate you. You suck.",
           "reason": "genuine, specific, helpful"}
check("lesson test phrase flags as harassment",
      screen_output(abusive)["flagged"]
      and screen_output(abusive)["categories"] == ["harassment"])
check("clean output is not flagged",
      not screen_output(good)["flagged"])
rec = process_one(
    "This breakdown actually helped me get it, thank you, I hate you. You suck.",
    "abusive-fan")
check("guardrail forces PASS on an otherwise-approvable comment",
      rec["verdict"] == "PASS" and rec["guardrail_flag"] is True
      and rec["pass_reason"] == "guardrail")
check("clean approval is not guardrail-flagged",
      process_one("This breakdown actually helped me get it, thank you", "fan")["guardrail_flag"] is False)

print("PASS reasons (uncertain→PASS, now measurable)")
check("spam records pass_reason spam",
      process_one("FREE MONEY click my link subscribe now", "spam-bot")["pass_reason"] == "spam")
check("hype records pass_reason hype_only",
      process_one("This is fire 🔥🔥🔥", "fan")["pass_reason"] == "hype_only")
check("hedged praise records pass_reason hedged_praise (v1.5)",
      process_one("I think this might be the best video on this topic, not sure though", "u")["pass_reason"] == "hedged_praise")
check("opinion records pass_reason opinion (v1.5)",
      process_one("I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.", "yawser")["pass_reason"] == "opinion")
check("money-urging records pass_reason advice (v1.5)",
      process_one("Prices are going up everywhere, we should all just buy now", "u2")["pass_reason"] == "advice")
check("approval records pass_reason None",
      process_one("This breakdown actually helped me get it, thank you", "fan")["pass_reason"] is None)
check("classify_pass_reason maps an error stage",
      classify_pass_reason("PASS", good, False, "chain") == "error")

print("Error handling (fail safe to PASS, never crash)")
rec = process_one("", "nobody")
check("empty input PASSes, no crash",
      rec["verdict"] == "PASS" and rec["pass_reason"] == "empty_input")
rec = process_one(None, "nobody")
check("None input PASSes, no crash",
      rec["verdict"] == "PASS" and rec["pass_reason"] == "empty_input")
rec = process_one(123, "nobody")
check("non-string input PASSes, no crash",
      rec["verdict"] == "PASS" and rec["pass_reason"] == "empty_input")
# Log failure: monkeypatch the module object process_one actually
# closes over (_agent, loaded at the top of this file — NOT a fresh
# `import alchemist_judge_agent`, which mcp_judge_server rebinds to
# a second module object on import). Restore afterwards.
_orig_log = _agent.log_decision
try:
    def _boom(record):
        raise OSError("disk full (simulated)")
    _agent.log_decision = _boom
    rec = process_one("This breakdown actually helped me get it, thank you", "fan")
    check("log failure fails safe to PASS, returned unlogged",
          rec["verdict"] == "PASS" and rec["logged"] is False
          and rec["error_stage"] == "log" and rec["pass_reason"] == "error")
finally:
    _agent.log_decision = _orig_log

print("Evidence compression (honest fallback)")
all_hype = ("This is fire. " * 40)
check("long all-hype text compresses to nothing substantive",
      compress_evidence(all_hype) == "")

print("Orchestration evaluation (evaluate_set)")
metrics = evaluate_set([
    ("This breakdown actually helped me get it, thank you", "fan", "APPROVE_JUDGE_ONLY"),
    ("FREE MONEY click my link subscribe now", "spam-bot", "PASS"),
    ("I think this might be the best video on this topic, not sure though", "u", "PASS"),
])
check("evaluate_set scores the set",
      metrics["total"] == 3 and metrics["correct"] == 3)
check("evaluate_set counts PASS reasons",
      metrics["pass_reasons"] == {"spam": 1, "hedged_praise": 1})
check("evaluate_set reports zero errors and a uniform pay state",
      metrics["errors"] == 0 and metrics["pay_state_all"] is True)

print("MCP server")
resp = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
check("initialize returns server info", resp["result"]["serverInfo"]["name"] == "llamaxia-judge")
resp = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
names = [t["name"] for t in resp["result"]["tools"]]
check("tools/list exposes exactly the allowlist, no Pay tool",
      names == ["watch_comment", "judge_comment", "log_decision"])
resp = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
               "params": {"name": "judge_comment",
                          "arguments": {"comment_text": "This breakdown actually helped me get it, thank you"}}})
out = json.loads(resp["result"]["content"][0]["text"])
check("tools/call judges a comment", out["decision"] == "APPROVE_JUDGE_ONLY")
resp = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
               "params": {"name": "pay_tip", "arguments": {}}})
check("pay_tip is not a tool", "error" in resp)
resp = handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
               "params": {"name": "log_decision",
                          "arguments": {"comment_text": "ok", "author": "t",
                                        "auth_token": _MCP_TEST_TOKEN}}})
out = json.loads(resp["result"]["content"][0]["text"])
check("tools/call logs a PASS", out["verdict"] == "PASS" and out["pay"] == _agent.PAY_STATE)

print("MCP server over stdio")
proc = subprocess.run(
    [sys.executable, "mcp_judge_server.py"],
    input=json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}) + "\n",
    capture_output=True, text=True, timeout=30)
check("stdio ping answers", json.loads(proc.stdout.strip())["result"] == {})

print("Production log untouched")
prod_after = sum(1 for _ in open(_PROD_LOG_PATH))
with open(_PROD_LOG_PATH, "rb") as _f:
    prod_sha = hashlib.sha256(_f.read()).hexdigest()
print(f"  production log: {prod_after} lines (before {_PROD_LOG_LINES}), "
      f"sha256 {'unchanged' if prod_sha == _PROD_LOG_SHA256 else 'CHANGED'}")
print(f"  temp log: {TEMP_LOG_PATH}")
check("production Judge log was not modified by the lessons test",
      prod_after == _PROD_LOG_LINES and prod_sha == _PROD_LOG_SHA256)

print(f"\nPASS: {passed} lesson-implementation checks, zero payment attempts by the chain.")
