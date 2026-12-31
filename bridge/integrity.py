# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""llamaXia integrity — HMAC chain for ledger rows and JSONL log lines.

Pen-test Dec 9, 2026 (M-6 / M-9): the rewards ledger and the JSONL
decision logs had no hash chain or signing, so tampering was
undetectable. This module is the integrity fix. It does NOT change
the Noxcript cipher (loglang.py) — that cipher is obfuscation by
design (L-7, left as-is); this HMAC chain is the integrity layer
on top of the plain records.

Key: from the environment ONLY, ``LLAMAXIA_HMAC_KEY``. Never in a
file, never in chat, never logged, never printed. No key set means
records are written UNSIGNED (``hmac`` is None) and ``verify_*``
reports them as unsigned — integrity is only as strong as the key
being set in production. Nothing here reads ``~/.config/``.

Chain: each record carries ``prev_hmac`` (the previous record's
HMAC, or None for the first) and ``hmac`` =
HMAC-SHA256(key, prev_hmac || canonical_json(record_without_hmac_fields)).
Canonical JSON is ``json.dumps(..., sort_keys=True, separators=(",", ":"))``.
A verifier recomputes every link; a changed amount, channel, key,
or log line — or a deleted/reordered line — breaks the chain.

Ledger rows chain over IMMUTABLE fields only (entry_id,
idempotency_key, judge_record_id, youtube_channel_id, role,
amount_lamports, reserved_cap_date, expires_at, created_at):
settlement flips ``status`` / ``settlement_batch_id`` on a row, and
re-signing on every flip would hide the original accrual, so the
mutable fields are deliberately outside the signed payload. The
money-relevant fields (who, how much, which decision, which day)
are all signed.

JSONL lines chain over the whole record except the ``hmac`` /
``prev_hmac`` fields themselves.

Usage:
    LLAMAXIA_HMAC_KEY='<key>' python3 integrity.py verify <file.jsonl>
    # ledger verification lives in rewards_ledger.py: verify_ledger()
"""

import hashlib
import hmac
import json
import os
import sys

HMAC_KEY_ENV = "LLAMAXIA_HMAC_KEY"


def get_hmac_key():
    """Return the HMAC key from env only, or None when unset."""
    key = os.environ.get(HMAC_KEY_ENV)
    return key if key else None


def canonical_json(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def chain_hmac(key, prev_hmac, payload):
    """HMAC-SHA256 hex over prev_hmac + canonical payload JSON."""
    msg = f"{prev_hmac or ''}|{canonical_json(payload)}".encode("utf-8")
    return hmac.new(key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def sign_payload(key, prev_hmac, payload):
    """Return (hmac_hex, prev_hmac) for a payload, or (None, prev) with no key."""
    if not key:
        return None, prev_hmac
    return chain_hmac(key, prev_hmac, payload), prev_hmac


def last_hmac_from_jsonl(path):
    """HMAC of the last non-empty line in a JSONL file, or None."""
    if not os.path.exists(path):
        return None
    prev = None
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                prev = json.loads(line).get("hmac")
            except (ValueError, AttributeError):
                continue
    return prev


def append_signed_jsonl(path, record, key=None):
    """Append one JSONL record with HMAC chain fields and return it.

    Reads the file's last HMAC as ``prev_hmac``. With no key the
    record is written unsigned (``hmac`` None) — callers must set
    LLAMAXIA_HMAC_KEY in production for the chain to mean anything.
    """
    key = key if key is not None else get_hmac_key()
    payload = {k: v for k, v in record.items()
               if k not in ("hmac", "prev_hmac")}
    prev = last_hmac_from_jsonl(path)
    digest, _ = sign_payload(key, prev, payload)
    signed = {**payload, "prev_hmac": prev, "hmac": digest}
    with open(path, "a") as f:
        f.write(json.dumps(signed) + "\n")
    return signed


def verify_jsonl(path, key=None):
    """Verify the HMAC chain of a JSONL file.

    Returns {"ok", "checked", "signed", "unsigned", "bad", "reason"}.
    ``ok`` is True only when a key was supplied, every line is
    signed, and every link recomputes. Pre-existing unsigned lines
    (written before the chain existed) are reported, not silently
    passed. Missing file -> ok False.
    """
    key = key if key is not None else get_hmac_key()
    result = {"ok": False, "checked": 0, "signed": 0, "unsigned": 0,
              "bad": [], "reason": ""}
    if not os.path.exists(path):
        result["reason"] = "log file not found"
        return result
    if not key:
        result["reason"] = "no HMAC key in environment (LLAMAXIA_HMAC_KEY unset)"
        # Still count lines so the caller can see the unsigned backlog.
        with open(path) as f:
            for line in f:
                if line.strip():
                    result["checked"] += 1
                    result["unsigned"] += 1
        return result
    prev = None
    with open(path) as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            result["checked"] += 1
            try:
                rec = json.loads(line)
            except ValueError:
                result["bad"].append({"line": lineno, "reason": "not JSON"})
                continue
            digest = rec.get("hmac")
            if not digest:
                result["unsigned"] += 1
                result["bad"].append({"line": lineno, "reason": "unsigned line"})
                prev = None
                continue
            payload = {k: v for k, v in rec.items()
                       if k not in ("hmac", "prev_hmac")}
            if rec.get("prev_hmac") != prev:
                result["bad"].append({"line": lineno,
                                      "reason": "prev_hmac does not match previous line"})
            elif not hmac.compare_digest(
                    chain_hmac(key, prev, payload), digest):
                result["bad"].append({"line": lineno,
                                      "reason": "hmac mismatch (line tampered)"})
            else:
                result["signed"] += 1
            prev = digest
    result["ok"] = (not result["bad"] and result["unsigned"] == 0
                    and result["checked"] > 0)
    if result["ok"]:
        result["reason"] = "chain verified"
    elif not result["bad"] and result["unsigned"]:
        result["reason"] = f"{result['unsigned']} unsigned line(s) predate the HMAC chain"
    else:
        result["reason"] = f"{len(result['bad'])} bad line(s)"
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 2 and argv[0] == "verify":
        res = verify_jsonl(argv[1])
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1
    print("Usage: LLAMAXIA_HMAC_KEY='<key>' python3 integrity.py verify <file.jsonl>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
