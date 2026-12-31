#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
stale-market-scanner — read-only lag watcher. NO TRADING, NO ORDERS, NO PURCHASES.

The case that built it (Nov 14, 2026):
  Taylor Fritz beat Thiago Agustin Tirante 6-2, 4-6, 7-6(3) in the
  Stockholm Open final, but Robinhood was still showing the match live.
  The founder's question: where else do the devs mess up and not update —
  markets where the result is already known but the price hasn't moved?

What this does:
  1. Pulls a live score (ESPN public scoreboard, no key — unofficial,
     best-effort) for each event in an events file.
  2. Pulls the Kalshi public market price for that event
     (GET /trade-api/v2/markets/{ticker} — public, no key needed).
  3. Compares the two and flags STALE when the score says the result
     is known / lopsided but the market price hasn't caught up.

What it does NOT do:
  - No orders, no buys, no sells, no positions. There is no trade code
    in this file at all — grep for POST/PUT/DELETE and you will find none
    except in comments warning against it.
  - No Robinhood automation. Robinhood has no public API for the main
    account and unofficial scripts violate its terms. Robinhood prices
    here are MANUAL input only (you type what you see on screen), or
    left blank. Never scrape Robinhood in a loop.
  - No guarantee of a payout. See stale-market-scanner.md — Honest limits.

Run:
  python3 stale_scan.py --events events.example.json --demo
  python3 stale_scan.py --events my-events.json
  python3 stale_scan.py --events my-events.json --stale-minutes 10 --out stale_scan_log.jsonl

Demo mode (--demo) uses the canned Fritz Nov 14, 2026 case, no network,
so the STALE logic can be checked offline.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
    PHOENIX = ZoneInfo("America/Phoenix")
except Exception:  # pragma: no cover
    PHOENIX = None

KALSHI_PUBLIC_BASE = "https://api.elections.kalshi.com/trade-api/v2"
# ESPN public scoreboard — unofficial, no key, best-effort. It can change
# or 404 without notice. The scanner treats any failure as UNKNOWN, never
# as STALE (a missing score is not evidence of lag).
ESPN_SCOREBOARD = {
    ("football", "college-football"): "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard",
    ("tennis", "atp"): "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard",
    ("tennis", "wta"): "https://site.api.espn.com/apis/site/v2/sports/tennis/wta/scoreboard",
    ("football", "nfl"): "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
    ("soccer", "uefa.nations"): "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.nations/scoreboard",
}

DEFAULT_TIMEOUT = 15
# Price history for "price hasn't moved" — stored next to the log, JSON.
PRICE_HISTORY_FILE = "stale_price_history.json"


# ---------------------------------------------------------------------------
# Small HTTP helper (stdlib only, so this runs without the venv)
# ---------------------------------------------------------------------------
def fetch_json(url: str, timeout: int = DEFAULT_TIMEOUT) -> dict | None:
    req = urllib.request.Request(url, headers={"User-Agent": "llamaxia-stale-scanner/1.0 (read-only)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # network, 404, bad JSON — all become UNKNOWN
        print(f"  [fetch failed] {url} — {exc}", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Score side
# ---------------------------------------------------------------------------
def espn_scoreboard(sport: str, league: str) -> list[dict]:
    """Return a normalised list of ESPN events, or [] on any failure."""
    url = ESPN_SCOREBOARD.get((sport, league))
    if not url:
        return []
    data = fetch_json(url)
    if not data:
        return []
    out = []
    for ev in data.get("events", []) or []:
        try:
            comp = (ev.get("competitions") or [{}])[0]
            competitors = comp.get("competitors", []) or []
            scores = {}
            for c in competitors:
                team = (c.get("team") or {}).get("shortDisplayName") or (c.get("team") or {}).get("displayName") or "?"
                scores[team] = c.get("score")
            status = (ev.get("status") or {}).get("type") or {}
            out.append({
                "name": ev.get("name") or " / ".join(scores.keys()),
                "status_state": status.get("state"),       # pre / in / post
                "status_detail": status.get("detail"),     # e.g. "Final", "Halftime", "Q3 10:27"
                "scores": scores,
                "raw": ev.get("shortName") or ev.get("name"),
            })
        except Exception:
            continue
    return out


def find_score(events: list[dict], team_a: str, team_b: str) -> dict | None:
    """Match an event by both team names (case-insensitive substring)."""
    a, b = team_a.lower(), team_b.lower()
    for ev in events:
        hay = ev.get("name", "").lower() + " " + " ".join(ev.get("scores", {}).keys()).lower()
        if a in hay and b in hay:
            return ev
    return None


def score_margin(ev: dict | None) -> int | None:
    """Absolute score difference, football-style. None if not parseable."""
    if not ev:
        return None
    vals = []
    for v in ev.get("scores", {}).values():
        try:
            vals.append(int(v))
        except (TypeError, ValueError):
            pass
    if len(vals) != 2:
        return None
    return abs(vals[0] - vals[1])


def is_final(ev: dict | None) -> bool:
    if not ev:
        return False
    if (ev.get("status_state") or "").lower() == "post":
        return True
    return "final" in (ev.get("status_detail") or "").lower()


# ---------------------------------------------------------------------------
# Market side — Kalshi public (no key), Robinhood manual only
# ---------------------------------------------------------------------------
def kalshi_market(ticker: str) -> dict | None:
    """GET /markets/{ticker} — public. Returns {yes_price_cents, status, title} or None."""
    if not ticker:
        return None
    data = fetch_json(f"{KALSHI_PUBLIC_BASE}/markets/{ticker}")
    if not data:
        return None
    m = data.get("market") or data
    try:
        yes = m.get("yes_price")
        if yes is None:
            yes = m.get("last_price")
        return {
            "yes_price_cents": int(yes) if yes is not None else None,
            "status": m.get("status"),
            "title": m.get("title") or ticker,
        }
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Verdict logic — pure, unit-testable, no network
# ---------------------------------------------------------------------------
def decide(event: dict, score_ev: dict | None, market: dict | None,
           prev_price: dict | None, now_ts: float,
           stale_minutes: int = 10, lopsided_margin: int = 35,
           final_threshold: int = 99, set_threshold: int = 95) -> dict:
    """
    Returns a verdict dict. Rules, in order:
      A. FINAL_STALE: score is FINAL, market still open/live, Yes < final_threshold (99)
      B. LOPSIDED_STALE: margin >= lopsided_margin, Yes < set_threshold (95),
         and price unchanged for >= stale_minutes (needs price history)
      C. SET_COMPLETE_STALE: caller sets score_ev['set_complete']=True
         (tennis: a set/match is complete in the score feed), Yes < set_threshold
    Anything else with a score + a price is NOT_STALE. Missing score or
    missing price is UNKNOWN — never STALE on missing data.
    """
    label = event.get("label") or event.get("kalshi_ticker") or "?"
    base = {
        "event": label,
        "score": score_ev.get("status_detail") if score_ev else None,
        "score_detail": (score_ev.get("scores") if score_ev else None),
        "market_price_cents": (market or {}).get("yes_price_cents") if market else None,
        "market_status": (market or {}).get("status") if market else None,
        "lag_minutes": None,
        "verdict": "UNKNOWN",
        "rule": None,
        "note": "",
    }
    if score_ev is None:
        base["note"] = "No score found — cannot judge lag. Not stale by default."
        return base
    if market is None or market.get("yes_price_cents") is None:
        base["note"] = "No market price — cannot judge lag. Not stale by default."
        return base

    price = market["yes_price_cents"]
    market_open = str(market.get("status") or "open").lower() in ("open", "active", "live", "trading")

    # Rule A — final, market still live, price not at 99
    if is_final(score_ev) and market_open and price < final_threshold:
        base.update(verdict="STALE", rule="FINAL_STALE",
                    note=f"Score is FINAL but market still open at {price}c (< {final_threshold}c).")
        if prev_price and prev_price.get("first_seen_final_ts"):
            base["lag_minutes"] = round((now_ts - prev_price["first_seen_final_ts"]) / 60, 1)
        return base

    # Rule C — tennis set/match complete in the feed, price still low
    if score_ev.get("set_complete") and price < set_threshold:
        base.update(verdict="STALE", rule="SET_COMPLETE_STALE",
                    note=f"Set/match complete in score feed but price still {price}c (< {set_threshold}c).")
        return base

    # Rule B — lopsided and price frozen
    margin = score_margin(score_ev)
    if margin is not None and margin >= lopsided_margin and price < set_threshold:
        if prev_price and prev_price.get("price_cents") == price and prev_price.get("seen_ts"):
            frozen = (now_ts - prev_price["seen_ts"]) / 60
            base["lag_minutes"] = round(frozen, 1)
            if frozen >= stale_minutes:
                base.update(verdict="STALE", rule="LOPSIDED_STALE",
                            note=f"Margin {margin}, price frozen at {price}c for {frozen:.1f} min (>= {stale_minutes} min).")
                return base
            base.update(verdict="NOT_STALE", rule=None,
                        note=f"Margin {margin} but price frozen only {frozen:.1f} min (< {stale_minutes} min). Keep watching.")
            return base
        base.update(verdict="NOT_STALE", rule=None,
                    note=f"Margin {margin}, price {price}c — first sighting, need a second read to prove it is frozen.")
        return base

    base.update(verdict="NOT_STALE", rule=None,
                note="Score and price agree — no lag detected on this read.")
    return base


# ---------------------------------------------------------------------------
# Price history (local JSON, for Rule B)
# ---------------------------------------------------------------------------
def load_history(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_history(path: str, hist: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hist, f, indent=2, sort_keys=True)


# ---------------------------------------------------------------------------
# Demo case — Fritz, Nov 14, 2026, no network
# ---------------------------------------------------------------------------
DEMO_CASES = [
    {
        "label": "Fritz vs Tirante — Stockholm Open final (Nov 14, 2026)",
        "score_ev": {
            "status_state": "post", "status_detail": "Final",
            "scores": {"Fritz": "6-2, 4-6, 7-6(3)", "Tirante": ""},
        },
        # Robinhood was still showing the match LIVE at ~84c when checked.
        # Kalshi ticker is illustrative — the demo does not call Kalshi.
        "market": {"yes_price_cents": 84, "status": "open", "title": "Fritz to win"},
        "note": "DEMO: real result, Fritz won. Market price is the observed Robinhood live price at check time.",
    },
    {
        "label": "Wake Forest vs SMU — Nov 14, 2026 (demo, NOT stale)",
        "score_ev": {
            "status_state": "in", "status_detail": "Halftime",
            "scores": {"Wake": 42, "SMU": 0},
        },
        "market": {"yes_price_cents": 99, "status": "open", "title": "Wake to win"},
        "note": "DEMO: lopsided 42-0, but price already at 99c — market caught up. NOT_STALE.",
    },
]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stale-market / lag scanner — read-only, no trading.")
    ap.add_argument("--events", default="events.example.json",
                    help="JSON file: list of events to watch (see events.example.json)")
    ap.add_argument("--out", default="stale_scan_log.jsonl", help="Log file (JSONL, appended)")
    ap.add_argument("--history", default=PRICE_HISTORY_FILE, help="Price-history file for Rule B")
    ap.add_argument("--stale-minutes", type=int, default=10, help="Rule B: minutes price must be frozen")
    ap.add_argument("--lopsided-margin", type=int, default=35, help="Rule B: score margin that counts as lopsided")
    ap.add_argument("--demo", action="store_true", help="Run the canned Fritz / Wake demo cases, no network")
    args = ap.parse_args(argv)

    now = time.time()
    now_utc = datetime.fromtimestamp(now, tz=timezone.utc).isoformat()
    now_phx = (datetime.fromtimestamp(now, tz=PHOENIX).isoformat() if PHOENIX
               else now_utc)

    hist = load_history(args.history)
    results = []

    if args.demo:
        for case in DEMO_CASES:
            key = case["label"]
            prev = hist.get(key)
            verdict = decide({"label": key}, case["score_ev"], case["market"],
                             prev, now, stale_minutes=args.stale_minutes,
                             lopsided_margin=args.lopsided_margin)
            verdict["note"] = case["note"] + " " + verdict["note"]
            results.append((key, verdict))
            hist[key] = {"price_cents": case["market"]["yes_price_cents"], "seen_ts": now,
                         "first_seen_final_ts": prev.get("first_seen_final_ts") if prev else (now if is_final(case["score_ev"]) else None)}
    else:
        try:
            with open(args.events, encoding="utf-8") as f:
                events = json.load(f)
        except FileNotFoundError:
            print(f"Events file not found: {args.events}", file=sys.stderr)
            print("Copy events.example.json to my-events.json, add your Kalshi tickers, and re-run.", file=sys.stderr)
            return 2
        # Cache one scoreboard fetch per (sport, league)
        boards: dict[tuple[str, str], list[dict]] = {}
        for event in events:
            label = event.get("label") or event.get("kalshi_ticker") or "?"
            sport, league = event.get("sport", "football"), event.get("league", "college-football")
            if (sport, league) not in boards:
                boards[(sport, league)] = espn_scoreboard(sport, league)
            score_ev = find_score(boards[(sport, league)], event.get("team_a", ""), event.get("team_b", ""))
            # Manual score override (for Robinhood-only markets / when the
            # feed has no such event): events file can carry "score_override".
            if score_ev is None and event.get("score_override"):
                score_ev = event["score_override"]
            market = kalshi_market(event.get("kalshi_ticker", ""))
            if market is None and event.get("manual_price_cents") is not None:
                # Robinhood price typed in by hand — label it so the log is honest.
                market = {"yes_price_cents": int(event["manual_price_cents"]),
                          "status": event.get("manual_market_status", "open"),
                          "title": label + " (manual Robinhood price)"}
            prev = hist.get(label)
            verdict = decide(event, score_ev, market, prev, now,
                             stale_minutes=args.stale_minutes,
                             lopsided_margin=args.lopsided_margin)
            results.append((label, verdict))
            if market and market.get("yes_price_cents") is not None:
                entry = {"price_cents": market["yes_price_cents"], "seen_ts": now}
                if prev:
                    entry["first_seen_final_ts"] = prev.get("first_seen_final_ts")
                    if entry["price_cents"] != prev.get("price_cents"):
                        entry["first_seen_final_ts"] = entry.get("first_seen_final_ts")
                if is_final(score_ev) and not entry.get("first_seen_final_ts"):
                    entry["first_seen_final_ts"] = now
                hist[label] = entry

    save_history(args.history, hist)

    with open(args.out, "a", encoding="utf-8") as log:
        for label, v in results:
            row = {"timestamp_utc": now_utc, "timestamp_phoenix": now_phx, **v}
            log.write(json.dumps(row) + "\n")
            print(f"{v['verdict']:9s} | {label} | score={v['score']} {v['score_detail'] or ''} "
                  f"| price={v['market_price_cents']}c ({v['market_status']}) "
                  f"| lag={v['lag_minutes']} min | {v['rule'] or '-'} | {v['note']}")
    print(f"\nLogged {len(results)} check(s) to {args.out} (history: {args.history})")
    print("Watcher only — no trade was placed, no order was sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
