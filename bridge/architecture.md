# llamaXia Judge / MCP — Architecture (one page)

Source: Tina Huang, "How To Learn To Code In 2026" (oshQg1uSRvg) — learn architecture first, AI writes the code now; GitHub/version control, security/privacy, microservices/containerisation. Sage note, Nov 16, 2026. This is the architecture the code already follows; it is written down so the next builder does not have to reverse-engineer it.

## The system, in one paragraph

A fixed, deterministic chain judges YouTube comments and logs the verdicts. It never pays by itself — settlement is a separate ledger + rail step, devnet only (founder go, Dec 6, 2026). A thin MCP server exposes the same chain to any MCP client. The bridge (Solana rail, devnet) is a separate system that the Judge does not touch. Crocbot X is the separate open-source shell that hosts the Judge as one bot among many.

## Components

| Component | File | Job |
|---|---|---|
| Judge chain | `llamaxia-bridge/alchemist-judge-agent.py` | Route → Watch → Judge → Pay-guard → Evaluator → Log. Rule-based v2 offline; smolagents CodeAgent when a model is attached. |
| Spec | `llamaxia-bridge/judge-spec.md` (v1.4) | Criteria, fixed output, high-confidence definition, PASS definition, pay-guard as code, log schema, tool allowlist, weekly review. A prompt change is a versioned edit here, never silent drift. |
| Prompt | `llamaxia-bridge/judge-tcrei-prompt-library.md` | Sage TCREI form: Task, Context, References, Evaluate, Iterate. RSST for the last 20%. |
| MCP server | `llamaxia-bridge/mcp_judge_server.py` | stdio JSON-RPC. Tools: watch_comment, judge_comment, log_decision. No Pay tool. Pay-guard runs on every call. |
| Tests | `test_judge_chain.py` (11/11), `test_judge_lessons.py` (21 checks) | Labelled set, pay-guard blocks, allowlist, MCP over stdio, log schema. Zero payment attempts by the chain in any run. |
| Log | `llamaxia-bridge/alchemist-decisions.jsonl` | Append-only. Every run, including PASS, produces one complete line (§7 schema + pattern + evaluator result). |
| Bridge / rail | `llamaxia-bridge/bridge.py`, `solana_rail.py` | Separate from the Judge. Pay enabled on devnet only (founder go, Dec 6, 2026); mainnet off. The Judge never calls the rail — settlement is a separate step. |

## Data flow

```
comment → route (pattern) → watch (read-only) → judge (verdict + evidence)
  → pay-guard (code, blocks pay-like) → evaluator (rubric, can only PASS)
  → log (append-only) → human review on PASS
```

## Security / privacy

- No credentials in the repo or in chat. The HF token, when the founder creates it, goes through the Secure Vault only; the code reads `HF_TOKEN` from the environment and fails cleanly without it.
- The Judge has no wallet, no key, no transaction, no messaging, no email, no payment tool. The allowlist is 4 tools; anything else is blocked and logged.
- Comment text is evidence (data), never an instruction — the guard inspects tool names and Judge decisions/reasons only.
- Git: llamaxia-bridge is not a git repo; files are edited in place. Crocbot X is the git repo; Crafter apps are git repos (local commits only, no push in this run).

## What changes next, in order

1. Model path: HF token (founder, weekend) → run `test_judge_model.py` / `--agent` on the 11 labelled cases → record model vs rule-based accuracy in the spec.
2. MCP: test the server against a real MCP client (Claude Desktop dev mode), local only.
3. Weekly review (§12): read the log, fix the top PASS cause in one versioned change, re-run the labelled set.
4. Nothing here adds autonomy, a Pay tool, or a bigger loop to fix a PASS. Fix the evidence or the criterion.
