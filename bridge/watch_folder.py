# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""llamaXia Judge — watch_folder.py (Alchemist, Lesson 3, Nov 28, 2026).

Study: Tina Huang, "Claude Cowork Fundamentals In 22 Minutes"
(video ID uGwDuvSqgYI, published 2026-05-10). Full auto-caption
transcript read via prepubget (4,724 words, 22:51) — third-party
transcript page; auto-captions garble "Cowork" as "Colleague" /
"Cowerk" / "Cohere" / "Coda" in places, so names are paraphrased
from context, not quoted as exact transcript wording.

What the lesson taught, and what this build takes from it:
- A folder-tied local agent: point the agent at ONE local folder and
  it acts on the files in that folder only. This script is the
  code-built version of that idea for the Judge.
- Propose-then-act: Cowork proposes a structure and asks questions
  before executing. Here: --dry-run (the default) only LISTS what
  would be judged. Nothing is judged or logged until --live is
  passed explicitly, on the command line, for that run.
- Project = folder + instructions + memory: a Cowork Project wraps
  a folder with its own instructions and a memory file (claw.md /
  memory.md) so it remembers across sessions. Here: a seen-state
  file records which files were already judged (folder + filename +
  content hash), so a re-run never re-judges the same file.
- Skills as reusable instructions: the Judge chain (Route -> Watch
  -> Judge -> Guardrails -> Pay-guard -> Evaluator -> Log) is the
  reusable skill; this script only feeds it files, it does not
  re-implement judging.
- Safety: the lesson's agent spots an exposed API key on the desktop
  and recommends deleting it. This script reads ONLY *.json comment
  files, never secrets, never credentials, never anything else.
- Scheduled tasks are the lesson's Level 3 — DELIBERATELY NOT built
  here. This script is a single pass (--once is the only mode);
  there is no loop, no daemon, no cron, no scheduler wiring. A
  future scheduled run is the founder's call (Lesson 4's territory).

WATCHED FOLDER — FOUNDER'S CALL, NOT SET HERE:
The founder named NO folder. The watched folder is configurable
and defaults to a NEW, EMPTY bridge inbox:
    ~/workspace/llamaxia-bridge/inbox/
Point it at a real folder later, one of these ways (first wins):
    1. CLI:  python3 watch_folder.py --folder /path/to/folder --live
    2. Env:  LLAMAXIA_WATCH_FOLDER=/path/to/folder
    3. Default: the inbox/ dir next to this script (created empty).
Until the founder picks a folder, the inbox stays empty and every
run judges zero files. That is the correct idle state, not a bug.

Pay enabled on devnet only (founder go, Dec 6, 2026); mainnet off.
This watcher itself judges + logs only — never posts, never replies,
never pays. No wallet, no key, no network, no YouTube API call.
Rule-based Judge is the decider; Qwen is second opinion only and is
not called here.

Usage (bridge venv — plain system python3 fails on smolagents):
    ~/workspace/llamaxia-bridge/.venv/bin/python watch_folder.py --dry-run
    ~/workspace/llamaxia-bridge/.venv/bin/python watch_folder.py --folder /tmp/comments --live
    LLAMAXIA_WATCH_FOLDER=/tmp/comments ~/workspace/llamaxia-bridge/.venv/bin/python watch_folder.py --dry-run

Comment JSON shapes accepted (all read-only):
    {"text": "...", "author": "...", "like_count": 0, "reply_count": 0}
    {"comment": {"text": "...", "author": "...", "like_count": 0, "reply_count": 0}, ...}
      (the sample_comments_yawser.json shape — the nested "comment" object wins)
    {"text": "..."}  (author/likes/replies default)
Malformed JSON or a file with no usable text is skipped, reported,
and never logged to the Judge log — the chain never crashes on a
bad input, and an unjudgeable file is not a judgement.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FOLDER = os.path.join(BASE_DIR, "inbox")
DEFAULT_STATE = os.path.join(BASE_DIR, "watch_folder_seen.json")
ENV_FOLDER = "LLAMAXIA_WATCH_FOLDER"

# Load the rule-based Judge chain by path (hyphenated filename).
_spec = importlib.util.spec_from_file_location(
    "alchemist_judge_agent",
    os.path.join(BASE_DIR, "alchemist-judge-agent.py"))
judge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge)

# Expected pay-guard state on every Judge record this watcher logs.
# PAY_ENABLED_DEVNET since Dec 6, 2026 (founder go, devnet only);
# PAY_DISABLED on all lines before that date. The watcher aborts if
# the Judge's pay state drifts from this — a drift means the guard
# changed under it, and judging must stop until a human looks.
PAY_STATE = "PAY_ENABLED_DEVNET"


def resolve_folder(cli_folder):
    """CLI arg wins, then env var, then the default inbox."""
    if cli_folder:
        return os.path.abspath(os.path.expanduser(cli_folder))
    env = os.environ.get(ENV_FOLDER)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return DEFAULT_FOLDER


# Pen-test Dec 9, 2026 (L-6): 1 MB per comment file — a comment
# JSON file is kilobytes; anything bigger is not a comment file.
MAX_FILE_SIZE_BYTES = 1_000_000


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check_file_safe(folder, path):
    """L-6 safety check for one candidate file. Returns an error
    string, or None when the file is safe to read: not a symlink,
    its real path stays inside the watched folder, and it is under
    the size cap (checked BEFORE any full read into memory)."""
    if os.path.islink(path):
        return "symlink rejected"
    real_folder = os.path.realpath(folder)
    real_path = os.path.realpath(path)
    if os.path.commonpath([real_folder, real_path]) != real_folder:
        return "real path outside the watched folder"
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return f"unreadable: {exc}"
    if size > MAX_FILE_SIZE_BYTES:
        return f"file too large ({size} bytes > {MAX_FILE_SIZE_BYTES} cap)"
    return None


def list_comment_files(folder):
    """*.json files in the folder only — non-recursive, sorted, no dotfiles."""
    if not os.path.isdir(folder):
        return []
    names = sorted(n for n in os.listdir(folder)
                   if n.endswith(".json") and not n.startswith("."))
    return [os.path.join(folder, n) for n in names]


def parse_comment_file(path):
    """Return (comment_dict, error). comment_dict has text/author/likes/replies."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"unreadable JSON: {exc}"
    if isinstance(data, dict) and isinstance(data.get("comment"), dict):
        data = data["comment"]
    if not isinstance(data, dict):
        return None, "top level is not a JSON object"
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        return None, "no usable 'text' field"
    return {
        "text": text,
        "author": data.get("author") or "unknown",
        "like_count": data.get("like_count") or 0,
        "reply_count": data.get("reply_count") or 0,
    }, None


def load_seen(state_path):
    if os.path.exists(state_path):
        try:
            with open(state_path) as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def save_seen(state_path, seen):
    with open(state_path, "w") as f:
        json.dump(seen, f, indent=2, sort_keys=True)


def seen_key(folder, path, digest):
    return f"{folder}|{os.path.basename(path)}|{digest}"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Judge new comment JSON files in one folder. "
                    "Dry-run lists; --live judges and logs. Single pass only.")
    parser.add_argument("--folder", default=None,
                        help="folder of comment JSON files (default: env "
                             f"{ENV_FOLDER} or {DEFAULT_FOLDER})")
    parser.add_argument("--state", default=DEFAULT_STATE,
                        help="seen-state file (default: %(default)s)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True,
                       help="list what would be judged; judge/log nothing (default)")
    group.add_argument("--live", action="store_true",
                       help="judge unseen files with the rule-based Judge "
                            "and log each verdict to the Judge log")
    args = parser.parse_args(argv)

    folder = resolve_folder(args.folder)
    live = args.live
    print(f"Watch folder: {folder}")
    print(f"Mode: {'LIVE — judge + log' if live else 'DRY-RUN — list only, nothing judged, nothing logged'}")
    print(f"Judge log: {judge.LOG_PATH}")
    if folder == DEFAULT_FOLDER:
        print("NOTE: using the default empty inbox — the founder has not "
              "picked a watched folder yet. Point --folder at a real "
              "folder when he does.")
    if not os.path.isdir(folder):
        print(f"Folder does not exist: {folder} — nothing to judge.")
        return 0

    seen = load_seen(args.state)
    files = list_comment_files(folder)
    print(f"Comment JSON files found: {len(files)}")

    to_judge = []
    skipped = []
    for path in files:
        # L-6: symlink / outside-folder / oversize files are skipped
        # before any read (file_hash reads the whole file twice).
        safe_error = check_file_safe(folder, path)
        if safe_error:
            skipped.append((os.path.basename(path), safe_error))
            continue
        digest = file_hash(path)
        key = seen_key(folder, path, digest)
        if key in seen:
            continue  # already judged (same content) — never re-judge
        comment, error = parse_comment_file(path)
        if error:
            skipped.append((os.path.basename(path), error))
            continue
        to_judge.append((path, digest, comment))

    for name, error in skipped:
        print(f"  SKIP {name}: {error}")
    for path, _digest, comment in to_judge:
        print(f"  {'JUDGE' if live else 'WOULD JUDGE'} {os.path.basename(path)}: "
              f"{comment['author']}: {comment['text'][:70]!r}")

    if not live:
        print(f"Dry-run: {len(to_judge)} file(s) would be judged, 0 logged, 0 paid.")
        return 0

    # Live: one rule-based Judge call per unseen file. process_one()
    # runs the full chain and appends exactly one line to the Judge log.
    judged = 0
    for path, digest, comment in to_judge:
        record = judge.process_one(
            comment["text"], comment["author"],
            comment["like_count"], comment["reply_count"])
        assert record.get("pay") == PAY_STATE, "pay guard drift — aborting"
        seen[seen_key(folder, path, digest)] = {
            "verdict": record["verdict"],
            "confidence": record["confidence"],
            "ts": record["ts"],
        }
        judged += 1
        print(f"  LOGGED {os.path.basename(path)}: {record['verdict']} "
              f"conf={record['confidence']} pay={record['pay']}")
    save_seen(args.state, seen)
    print(f"Live run: {judged} file(s) judged, {judged} log line(s) added, 0 paid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
