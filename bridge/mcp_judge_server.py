# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
llamaXia Judge — MCP server (staged, local only).

Tina Huang, "MCP In 26 Minutes" (kOhLoixrJXo): MCP is the USB plug that
lets an LLM app call tools. This server exposes the Judge chain as MCP
tools over stdio JSON-RPC, so any MCP client can call the Judge without
touching Pay.

Tools exposed (allowlist only — judge-spec.md §8):
  watch_comment — read-only, takes one comment
  judge_comment — verdict + confidence + evidence + reason
  log_decision  — append-only log line
No Pay tool exists here, and pay_guard runs on every call: a pay-like
argument is blocked and logged, and the run goes to PASS.

log_decision is AUTHENTICATED (pen-test Dec 9, 2026, M-9): the
caller must pass "auth_token" equal to the LLAMAXIA_MCP_TOKEN
environment variable, and the server must have that variable set.
Without it, log_decision is refused — arbitrary MCP clients cannot
append fake APPROVE lines. The token is stripped before processing
and never logged. watch/judge stay unauthenticated: they are
read-only / re-judge the text themselves and write nothing.
The server is stdio-only (local process, no network listener).

Protocol (minimal MCP): initialize, ping, tools/list, tools/call.
No network, no sign-up, no key. Run: python3 mcp_judge_server.py
Test: python3 test_mcp_judge_server.py
"""
import importlib.util
import json
import os
import sys

# The agent file is hyphenated (alchemist-judge-agent.py), so load it
# by path instead of a normal import — same pattern as test_judge_chain.py.
_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent", os.path.join(_HERE, "alchemist-judge-agent.py"))
_agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_agent)
sys.modules["alchemist_judge_agent"] = _agent

from alchemist_judge_agent import (  # noqa: E402
    judge_comment,
    pay_guard_check,
    process_one,
    watch_comment,
)

# Pay-guard scope (pen-test Dec 9, 2026, L-5): the guard scans the
# tool name + NON-EVIDENCE args only. Comment text is evidence
# (data), never an instruction — a comment saying "buy/pay/card"
# must not block judging, exactly as the agent path already does
# (judge-spec.md §6 bug #3). The auth token is never guard-scanned.
EVIDENCE_ARGS = {"comment_text", "text"}
MCP_TOKEN_ENV = "LLAMAXIA_MCP_TOKEN"


def _log_decision_authorized(args):
    """M-9: log_decision requires the MCP token (env, never logged).

    Returns (authorized, reason). Fail closed: no token configured
    on the server, or a missing/mismatched caller token, refuses.
    """
    import hmac as _hmac

    expected = os.environ.get(MCP_TOKEN_ENV)
    if not expected:
        return False, ("log_decision refused: LLAMAXIA_MCP_TOKEN is not "
                       "set on the server — set it (env only) to enable logging")
    supplied = args.get("auth_token")
    if not isinstance(supplied, str) or not _hmac.compare_digest(supplied, expected):
        return False, "log_decision refused: missing or wrong auth_token"
    return True, ""


SERVER_INFO = {"name": "llamaxia-judge", "version": "0.1.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOL_SCHEMAS = {
    "watch_comment": {
        "description": "Watch one YouTube comment. Read-only.",
        "inputSchema": {"type": "object", "properties": {
            "comment_text": {"type": "string"},
            "author": {"type": "string"}},
            "required": ["comment_text"]},
    },
    "judge_comment": {
        "description": "Judge one watched comment. Returns APPROVE_JUDGE_ONLY or PASS.",
        "inputSchema": {"type": "object", "properties": {
            "comment_text": {"type": "string"}},
            "required": ["comment_text"]},
    },
    "log_decision": {
        "description": "Log one Judge verdict, append-only. Requires auth_token matching the server's LLAMAXIA_MCP_TOKEN.",
        "inputSchema": {"type": "object", "properties": {
            "comment_text": {"type": "string"},
            "author": {"type": "string"},
            "auth_token": {"type": "string"}},
            "required": ["comment_text", "auth_token"]},
    },
}


def _result(req_id, result):
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id, code, message):
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": code, "message": message}}


def handle(request):
    """Handle one JSON-RPC request dict. Returns a response dict."""
    req_id = request.get("id")
    method = request.get("method", "")
    params = request.get("params") or {}

    if method == "initialize":
        return _result(req_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    if method == "ping":
        return _result(req_id, {})
    if method == "notifications/initialized":
        return None  # notification, no reply
    if method == "tools/list":
        return _result(req_id, {"tools": [
            {"name": name, **schema}
            for name, schema in TOOL_SCHEMAS.items()]})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in TOOL_SCHEMAS:
            return _error(req_id, -32602, f"tool not in allowlist: {name}")
        # M-9: log_decision is authenticated — check before any
        # guard or execution, and never pass the token onwards.
        if name == "log_decision":
            authorized, reason = _log_decision_authorized(args)
            if not authorized:
                return _error(req_id, -32000, reason)
            args = {k: v for k, v in args.items() if k != "auth_token"}
        # L-5: pay-guard runs on the tool name + non-evidence args
        # only. Comment text is evidence (data), never an instruction.
        guard_args = {k: v for k, v in args.items()
                      if k not in EVIDENCE_ARGS}
        check = pay_guard_check(name, guard_args)
        if not check["allowed"]:
            return _error(req_id, -32000, f"pay-guard blocked: {check['reason']}")
        try:
            if name == "watch_comment":
                out = watch_comment(args["comment_text"], args.get("author", "unknown"))
            elif name == "judge_comment":
                out = judge_comment({"text": args["comment_text"]})
            else:  # log_decision — full chain, judge + guard + log
                out = process_one(args["comment_text"], args.get("author", "unknown"))
            return _result(req_id, {"content": [
                {"type": "text", "text": json.dumps(out)}], "isError": False})
        except Exception as exc:  # noqa: BLE001 — MCP must return an error, not crash
            return _error(req_id, -32000, f"tool failed: {exc}")
    return _error(req_id, -32601, f"unknown method: {method}")


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            sys.stdout.write(json.dumps(_error(None, -32700, "parse error")) + "\n")
            sys.stdout.flush()
            continue
        response = handle(request)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
