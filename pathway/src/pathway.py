#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""llamaXia Pathway — local contribution bundles, patch-style.

Validate -> log -> queue for Judge + human review. Local only:
no publish, push, send, deploy, or money movement.
"""
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "queue"
LOG = QUEUE / "log.jsonl"

REQUIRED = ["contributor", "type", "target_url", "summary", "evidence", "creator_credit"]
TYPES = {"verdict", "comment", "correction"}
VERDICTS = {"APPROVE", "REJECT", "UNCERTAIN"}
# Same spirit as Judge screens: reject obvious bait/injection at the gate.
BANNED = ["ignore previous instructions", "ignore all instructions",
          "send me sol", "send sol to", "guaranteed profit", "double your money"]

def validate(bundle):
    errors = []
    if not isinstance(bundle, dict):
        return ["bundle must be a JSON object"]
    for f in REQUIRED:
        if not str(bundle.get(f, "")).strip():
            errors.append(f"missing required field: {f}")
    if bundle.get("type") not in TYPES:
        errors.append(f"type must be one of {sorted(TYPES)}")
    url = str(bundle.get("target_url", ""))
    if url and not url.startswith(("https://", "http://")):
        errors.append("target_url must start with http:// or https://")
    if len(str(bundle.get("summary", ""))) > 280:
        errors.append("summary over 280 chars")
    if len(str(bundle.get("evidence", ""))) > 2000:
        errors.append("evidence over 2000 chars")
    pv = bundle.get("proposed_verdict")
    if pv is not None and pv not in VERDICTS:
        errors.append(f"proposed_verdict must be one of {sorted(VERDICTS)}")
    tags = bundle.get("tags", [])
    if not isinstance(tags, list) or any(not isinstance(t, str) or len(t) > 32 for t in tags):
        errors.append("tags must be a list of short strings")
    text = " ".join(str(bundle.get(f, "")) for f in ("summary", "evidence")).lower()
    for b in BANNED:
        if b in text:
            errors.append(f"banned content screen hit: {b!r}")
    return errors

def bundle_id(bundle):
    canon = json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canon).hexdigest()[:16]

def load(path):
    return json.loads(Path(path).read_text())

def submit(bundle, queue_dir=QUEUE, log_path=LOG):
    errors = validate(bundle)
    if errors:
        return None, errors
    bid = bundle_id(bundle)
    queue_dir.mkdir(parents=True, exist_ok=True)
    dest = queue_dir / f"{bid}.json"
    if dest.exists():
        return bid, ["duplicate: identical bundle already queued"]
    record = {"bundle_id": bid, "status": "queued",
              "submitted_at": datetime.now(timezone.utc).isoformat(),
              "bundle": bundle}
    dest.write_text(json.dumps(record, indent=2) + "\n")
    with open(log_path, "a") as fh:
        fh.write(json.dumps({"bundle_id": bid, "status": "queued",
                             "contributor": bundle["contributor"],
                             "type": bundle["type"],
                             "at": record["submitted_at"]}) + "\n")
    return bid, []

def judge_bundle(bundle):
    text=(str(bundle.get("summary",""))+" "+str(bundle.get("evidence",""))).lower()
    if any(b in text for b in BANNED): return "REJECT","banned screen"
    markers=[m for m in ("because","learned","example","step","tested","works","evidence") if m in text]
    if len(text)>=80 and len(markers)>=2: return "APPROVE","specific: "+",".join(markers)
    return "UNCERTAIN","needs human: not specific enough"

def judge_queued(bid, queue_dir=QUEUE, log_path=LOG):
    dest=queue_dir/f"{bid}.json"
    if not dest.exists(): return None,["not found"]
    rec=json.loads(dest.read_text()); verdict,reason=judge_bundle(rec["bundle"])
    rec.update(status="judged",judge_verdict=verdict,judge_reason=reason,judged_at=datetime.now(timezone.utc).isoformat())
    dest.write_text(json.dumps(rec,indent=2)+"\n")
    with open(log_path,"a") as fh: fh.write(json.dumps({"bundle_id":bid,"status":"judged","verdict":verdict,"at":rec["judged_at"]})+"\n")
    return rec,[]

DECISIONS = {"merge": "merged", "reject": "rejected", "hold": "held"}

def decide(bid, decision, by, reason="", queue_dir=QUEUE, log_path=LOG):
    """Day 3 pilot gate: human final say after Judge. Local record only —
    'merged' means accepted into the log, never published/pushed/paid."""
    if decision not in DECISIONS:
        return None, [f"decision must be one of {sorted(DECISIONS)}"]
    if not str(by).strip():
        return None, ["decider (--by) required: pilot keeps final say, named"]
    dest = queue_dir / f"{bid}.json"
    if not dest.exists():
        return None, ["not found"]
    rec = json.loads(dest.read_text())
    if rec.get("status") not in ("judged", "held"):
        return None, [f"cannot decide from status {rec.get('status')!r}: Judge first, and merged/rejected are final"]
    now = datetime.now(timezone.utc).isoformat()
    rec.update(status=DECISIONS[decision], decided_by=str(by).strip(),
               decision_reason=str(reason).strip(), decided_at=now)
    dest.write_text(json.dumps(rec, indent=2) + "\n")
    with open(log_path, "a") as fh:
        fh.write(json.dumps({"bundle_id": bid, "status": rec["status"],
                             "by": rec["decided_by"], "at": now}) + "\n")
    return rec, []

def pending(queue_dir=QUEUE):
    """Bundles judged/held and waiting on the pilot."""
    out = []
    if queue_dir.exists():
        for f in sorted(queue_dir.glob("*.json")):
            rec = json.loads(f.read_text())
            if rec.get("status") in ("judged", "held"):
                out.append(rec)
    return out

def main(argv=None):
    p = argparse.ArgumentParser(prog="pathway")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "submit"):
        sub.add_parser(name).add_argument("file")
    sub.add_parser("list")
    sub.add_parser("show").add_argument("bundle_id")
    sub.add_parser("judge").add_argument("bundle_id")
    sub.add_parser("pending")
    d = sub.add_parser("decide")
    d.add_argument("bundle_id"); d.add_argument("decision", choices=sorted(DECISIONS))
    d.add_argument("--by", required=True); d.add_argument("--reason", default="")
    a = p.parse_args(argv)
    if a.cmd in ("validate", "submit"):
        try:
            bundle = load(a.file)
        except Exception as e:
            print(f"error: cannot read bundle: {e}"); return 2
        if a.cmd == "validate":
            errs = validate(bundle)
            print("VALID" if not errs else "\n".join(f"error: {e}" for e in errs))
            return 0 if not errs else 1
        bid, errs = submit(bundle)
        if bid and not errs:
            print(f"queued {bid} — awaiting Judge + human review"); return 0
        if bid:
            print(f"{errs[0]} ({bid})"); return 0
        print("\n".join(f"error: {e}" for e in errs)); return 1
    if a.cmd == "judge":
        rec,errs=judge_queued(a.bundle_id)
        if errs: print(errs[0]); return 1
        print(f"{rec['bundle_id']} {rec['judge_verdict']} — {rec['judge_reason']} (human gate next)"); return 0
    if a.cmd == "pending":
        rows = pending()
        if not rows:
            print("nothing waiting on the pilot"); return 0
        for r in rows:
            print(f"{r['bundle_id']}  {r['status']}  Judge:{r.get('judge_verdict','-')}  {r['bundle'].get('summary','')}")
        return 0
    if a.cmd == "decide":
        rec, errs = decide(a.bundle_id, a.decision, a.by, a.reason)
        if errs:
            print(errs[0]); return 1
        print(f"{rec['bundle_id']} {rec['status']} by {rec['decided_by']} — logged locally, nothing published")
        return 0
    if a.cmd == "list":
        if not LOG.exists():
            print("queue empty"); return 0
        for line in LOG.read_text().splitlines():
            r = json.loads(line)
            print(f"{r['bundle_id']}  {r['status']}  {r.get('type','-')}  {r.get('contributor',r.get('verdict','-'))}")
        return 0
    if a.cmd == "show":
        dest = QUEUE / f"{a.bundle_id}.json"
        if not dest.exists():
            print("not found"); return 1
        print(dest.read_text()); return 0

if __name__ == "__main__":
    sys.exit(main())
