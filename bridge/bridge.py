#!/usr/bin/env python3
"""
llamaXia bridge — Phase 1 scaffold (read-only, pay DISABLED).

Pipeline (from the llamaXia Codex, 2026-10-29):
    Quiet -> Watch -> Hype -> Judge -> Pay -> Log -> Rest

This scaffold implements Watch, Judge-queue, and Log only.
Pay is deliberately NOT implemented in v1:
  - pay_comment() always logs PAY_DISABLED and returns without
    touching any wallet, key, or chain.
  - No private key is ever read, stored, or accepted by this file.
  - A live pay stage needs, in order: founder watch targets,
    an OpenRouter key (via the secure vault, env only), a daily
    cap, a wallet floor, and a chosen Solana rail — all still
    founder decisions. Until then, this is a dry-run bridge.

Community rating (the blue suggestion box, added 2026-11-06):
  YouTube shows, under a comment, a blue box asking "How would
  you rate the above comment? Help us improve YouTube" with a
  5-point scale: Terrible (1) / sad (2) / neutral (3) / happy (4)
  / Excellent (5). That rating is NOT in the YouTube Data API —
  there is no API field for it — so the bridge stores it as a
  separate signal field (community_rating 1-5, or None = unrated),
  captured alongside likes/replies. It is a signal only: a high
  rating never pays on its own. Hype never pays alone; judge +
  cap + founder go still gate any pay. See sample_comments_yawser.json.

Secrets: read ONLY from environment variables, never from chat,
never committed to this repo:
  YOUTUBE_API_KEY   - YouTube Data API v3 key (Watch)
  OPENROUTER_API_KEY - LLM judge brain (Judge; not used in v1 stub)

Usage:
  python3 bridge.py --dry-run-sample     # offline test, sample comments
  python3 bridge.py --watch              # needs YOUTUBE_API_KEY + targets.json
  python3 bridge.py --show-log           # print the decision log
"""

import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TARGETS_PATH = os.path.join(BASE_DIR, "targets.json")
STATE_PATH = os.path.join(BASE_DIR, "state.json")
LOG_PATH = os.path.join(BASE_DIR, "decisions.jsonl")
NOXCRIPT_LOG_PATH = os.path.join(BASE_DIR, "noxcript-decisions.jsonl")
NOXCRIPT_KEY_PATH = os.path.expanduser("~/.config/noxcript/key")

YOUTUBE_API = "https://www.googleapis.com/youtube/v3/commentThreads"


# --- Community rating: YouTube's blue suggestion box -----------------------
# "How would you rate the above comment? Help us improve YouTube"
# Scale: 1 Terrible, 2 (sad), 3 (neutral), 4 (happy), 5 Excellent.
# The YouTube Data API does NOT return this rating — no API field exists
# for it. It is a separate, in-product signal, captured alongside a
# comment (e.g. from a founder screenshot) and stored as
# community_rating (int 1-5) or None (unrated — no rating submitted).
# A rating is a signal only. It never approves, never pays, never
# moves a comment out of the judge queue on its own.
RATING_SCALE = {1: "Terrible", 2: "sad", 3: "neutral", 4: "happy", 5: "Excellent"}
RATING_SOURCE_SUGGESTION_BOX = "youtube_suggestion_box"


def rating_label(rating):
    """Label for a 1-5 community rating, or 'unrated' for None/invalid."""
    if isinstance(rating, int) and rating in RATING_SCALE:
        return RATING_SCALE[rating]
    return "unrated"


def validate_rating(rating):
    """Return a clean 1-5 int, or None. Never raises on bad input."""
    if isinstance(rating, bool):
        return None
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        return None
    return rating if rating in RATING_SCALE else None


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_targets():
    if not os.path.exists(TARGETS_PATH):
        return []
    with open(TARGETS_PATH) as f:
        data = json.load(f)
    return data.get("video_ids", [])


def load_state():
    if not os.path.exists(STATE_PATH):
        return {"seen_comment_ids": []}
    with open(STATE_PATH) as f:
        return json.load(f)


def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2)


def log_decision(record):
    record = {"ts": now_iso(), **record}
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(record) + "\n")
    log_noxcript_line(record)
    return record


# --- Noxcript live wiring (Nov 13, 2026, founder go: use my cloud) --------
# The bridge log path now also writes a Noxcript line for every decision,
# encoded with the live key from the cloud key store (~/.config/noxcript/key,
# 600 perms, never in chat, never in the workspace, never printed).
# Key source order: LOGLANG_KEY / NOXCRIPT_KEY env, else the cloud key file.
# No key -> no Noxcript line, plain log still writes, nothing breaks.
# Pay stays DISABLED: this only encodes log lines, it never touches pay.
def _noxcript_key():
    key = os.environ.get("LOGLANG_KEY") or os.environ.get("NOXCRIPT_KEY")
    if key:
        return key
    try:
        with open(NOXCRIPT_KEY_PATH) as f:
            return f.read().strip()
    except Exception:
        return None


def _noxcript_plain(record):
    stage = str(record.get("stage", "log")).lower()
    decision = str(record.get("decision", "ready")).lower().replace("_", " ")
    return f"log crew {stage} {decision}"


def log_noxcript_line(record):
    """Encode one decision as a Noxcript line, append-only. Best effort."""
    try:
        key = _noxcript_key()
        if not key:
            return None
        sys.path.insert(0, BASE_DIR)
        from loglang import encode_log_line
        encoded = encode_log_line(_noxcript_plain(record), key)
        with open(NOXCRIPT_LOG_PATH, "a") as f:
            f.write(json.dumps({"ts": record.get("ts", now_iso()),
                                "noxcript": encoded}) + "\n")
        return encoded
    except Exception:
        return None


def read_noxcript_log():
    """Pilot/Judge read path: decode every Noxcript line back to plain."""
    try:
        key = _noxcript_key()
        if not key:
            return []
        sys.path.insert(0, BASE_DIR)
        from loglang import decode_log_line
        out = []
        with open(NOXCRIPT_LOG_PATH) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                out.append({"ts": item.get("ts"),
                            "plain": decode_log_line(item["noxcript"], key)})
        return out
    except Exception:
        return []


def fetch_comments(video_id, api_key, max_results=20):
    """Watch: poll YouTube Data API for top-level comments on one video."""
    params = urllib.parse.urlencode({
        "part": "snippet",
        "videoId": video_id,
        "key": api_key,
        "maxResults": max_results,
        "order": "time",
        "textFormat": "plainText",
    })
    req = urllib.request.Request(f"{YOUTUBE_API}?{params}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    comments = []
    for item in data.get("items", []):
        snippet = item["snippet"]["topLevelComment"]["snippet"]
        comments.append({
            "comment_id": item["id"],
            "video_id": video_id,
            "author": snippet.get("authorDisplayName", "unknown"),
            "text": snippet.get("textDisplay", ""),
            "published_at": snippet.get("publishedAt", ""),
            "like_count": snippet.get("likeCount", 0),
            "reply_count": item["snippet"].get("totalReplyCount", 0),
            # No API field for the blue suggestion-box rating: always None
            # from a live fetch. A rating only arrives as a separate
            # signal (see RATING_SCALE above).
            "community_rating": None,
            "rating_source": None,
        })
    return comments


def judge_via_openrouter(comment):
    """Phase 2 judge: LLM via OpenRouter, env key + model only.

    Returns None when no key/model is set, or on any error — the caller
    then falls back to QUEUED_NEEDS_JUDGE. Never approves on a guess.
    The model must be set in OPENROUTER_MODEL by the founder; this file
    does not hard-code a flagship, because flagships change.
    Spending cap is enforced on the OpenRouter side first (founder rule);
    this file also refuses to call when OPENROUTER_DAILY_CAP_USD is set
    and today's tracked spend in spend.json already meets it.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    model = os.environ.get("OPENROUTER_MODEL")
    if not api_key or not model:
        return None
    cap = os.environ.get("OPENROUTER_DAILY_CAP_USD")
    if cap:
        try:
            spend_path = os.path.join(BASE_DIR, "spend.json")
            spend = json.load(open(spend_path)) if os.path.exists(spend_path) else {}
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            if float(spend.get(today, 0)) >= float(cap):
                return {"decision": "QUEUED_NEEDS_JUDGE",
                        "hint": "cap_reached",
                        "reasoning_snapshot": "OpenRouter daily cap reached — queued, not judged, not paid."}
        except Exception:
            return None
    prompt = (
        "You judge YouTube comments for a tip. Reward only genuine engagement, "
        "wit, insight, or community value. Spam, bots, and low-effort noise get nothing. "
        "High confidence only — if uncertain, say PASS. Reply with exactly one word "
        "followed by a short reason, like: APPROVE <reason> or PASS <reason>.\n\n"
        f"Comment: {comment['text'][:500]}"
    )
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 120,
    }).encode()
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        text = data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return {"decision": "QUEUED_NEEDS_JUDGE",
                "hint": "judge_error",
                "reasoning_snapshot": f"Judge call failed, queued not paid: {str(e)[:200]}"}
    if text.upper().startswith("APPROVE"):
        # APPROVE from the judge still does NOT pay in this phase:
        # pay_comment() logs PAY_DISABLED until cap + rail + floor are set.
        return {"decision": "JUDGE_APPROVED_PAY_DISABLED",
                "hint": "llm_approve",
                "reasoning_snapshot": text[:300]}
    return {"decision": "JUDGE_PASS",
            "hint": "llm_pass",
            "reasoning_snapshot": text[:300]}


def judge_comment(comment):
    """
    Judge (Phase 2): try the OpenRouter LLM when key + model are set,
    otherwise queue as NEEDS_JUDGE — never approved, never paid, always logged.
    Spam/low-effort screening is a queue hint only, not a verdict.
    """
    llm = judge_via_openrouter(comment)
    if llm is not None:
        return llm
    text = comment["text"].strip()
    hint = "needs_llm_judge"
    if len(text) < 3:
        hint = "likely_noise_queue_low"
    # Community rating (blue suggestion box) is a queue hint ONLY.
    # A high rating never approves and never pays — hype never pays
    # alone. A low rating never auto-rejects either; the judge decides.
    rating = validate_rating(comment.get("community_rating"))
    if rating is not None and rating >= 4:
        hint = "community_rated_high_queue"
    elif rating is not None and rating <= 2:
        hint = "community_rated_low_queue"
    return {
        "decision": "QUEUED_NEEDS_JUDGE",
        "hint": hint,
        "reasoning_snapshot": (
            "No OpenRouter key/model set, so no approval and no pay. "
            "High confidence only, uncertain = pass, per the Codex. "
            "Community rating (if any) is a signal, never a verdict."
        ),
    }


def pay_comment(comment, judgement):
    """
    Pay: DISABLED in v1, by design.
    This never sends, signs, or simulates a transaction. When the
    founder sets cap + rail + floor, this is the one function to
    replace — behind an explicit enable flag, never by default.
    """
    record = log_decision({
        "stage": "Pay",
        "decision": "PAY_DISABLED",
        "comment_id": comment["comment_id"],
        "video_id": comment["video_id"],
        "author": comment["author"],
        "note": ("Pay stage not implemented in v1. No wallet touched, no tx sent. "
                 "Community rating never triggers pay on its own."),
    })
    return record


def process_comment(comment, state):
    if comment["comment_id"] in state["seen_comment_ids"]:
        return None
    state["seen_comment_ids"].append(comment["comment_id"])
    judgement = judge_comment(comment)
    rating = validate_rating(comment.get("community_rating"))
    record = log_decision({
        "stage": "Judge",
        "comment_id": comment["comment_id"],
        "video_id": comment["video_id"],
        "author": comment["author"],
        "text": comment["text"][:500],
        "like_count": comment["like_count"],
        "reply_count": comment.get("reply_count", 0),
        "community_rating": rating,
        "community_rating_label": rating_label(rating),
        "rating_source": comment.get("rating_source"),
        **judgement,
    })
    # Pay is called only to prove it is disabled and logged as such.
    pay_comment(comment, judgement)
    return record


SAMPLE_COMMENTS = [
    {"comment_id": "sample-1", "video_id": "sample-video",
     "author": "sample-fan", "text": "This breakdown actually helped me get it, thank you",
     "published_at": "2026-11-03T00:00:00Z", "like_count": 4,
     "reply_count": 0, "community_rating": None, "rating_source": None},
    {"comment_id": "sample-2", "video_id": "sample-video",
     "author": "sample-fan-2", "text": "ok",
     "published_at": "2026-11-03T00:01:00Z", "like_count": 0,
     "reply_count": 0, "community_rating": None, "rating_source": None},
    # Worked example — @yawser, founder screenshot 2026-11-06 05:52 MST.
    # EXAMPLE ONLY, not a live watch target: no video ID was in the
    # screenshot, no YouTube API call was made, no key was used.
    # Blue suggestion box was visible ("How would you rate the above
    # comment? Help us improve YouTube" — Terrible..Excellent) but
    # NO rating had been submitted in the screenshot, so
    # community_rating is None = unrated. Do not invent a rating.
    # Full fixture + flow: see sample_comments_yawser.json.
    {"comment_id": "example-yawser-2026-11-06", "video_id": "example-video-yawser",
     "author": "@yawser",
     "text": "I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts.",
     "published_at": "2026-11-02T00:00:00Z", "like_count": 169,
     "reply_count": 23, "community_rating": None,
     "rating_source": RATING_SOURCE_SUGGESTION_BOX},
]


def main():
    parser = argparse.ArgumentParser(description="llamaXia YouTube->log bridge (v1, pay disabled)")
    parser.add_argument("--dry-run-sample", action="store_true",
                        help="Process offline sample comments, write to decisions.jsonl")
    parser.add_argument("--watch", action="store_true",
                        help="Poll YouTube for targets.json video_ids (needs YOUTUBE_API_KEY)")
    parser.add_argument("--show-log", action="store_true",
                        help="Print decisions.jsonl")
    args = parser.parse_args()

    if args.show_log:
        if not os.path.exists(LOG_PATH):
            print("No decision log yet.")
            return 0
        with open(LOG_PATH) as f:
            sys.stdout.write(f.read())
        return 0

    state = load_state()
    if args.dry_run_sample:
        print("Dry run: sample comments only. No API call, no wallet, no pay.")
        for c in SAMPLE_COMMENTS:
            rec = process_comment(c, state)
            print(json.dumps(rec) if rec else f"skipped (seen): {c['comment_id']}")
        save_state(state)
        print(f"Log: {LOG_PATH}")
        return 0

    if args.watch:
        api_key = os.environ.get("YOUTUBE_API_KEY")
        if not api_key:
            print("YOUTUBE_API_KEY is not set. Set it via env (secure vault), not in code.", file=sys.stderr)
            return 2
        targets = load_targets()
        if not targets:
            print("No watch targets yet. Add video_ids to targets.json (founder decision).", file=sys.stderr)
            return 2
        for video_id in targets:
            try:
                comments = fetch_comments(video_id, api_key)
            except Exception as e:
                log_decision({"stage": "Watch", "video_id": video_id,
                              "decision": "WATCH_ERROR", "error": str(e)[:300]})
                print(f"Watch error for {video_id}: {e}", file=sys.stderr)
                continue
            for c in comments:
                process_comment(c, state)
            print(f"{video_id}: {len(comments)} comments seen")
            time.sleep(1)  # quota-friendly pacing
        save_state(state)
        print("Watch done. Agents report to the log, never to the pilot. Rest.")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
