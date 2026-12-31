#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Unit tests for stale_scan.py — no network, no credentials, no trading."""
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "stale_scan", os.path.join(os.path.dirname(os.path.abspath(__file__)), "stale_scan.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

NOW = 1_800_000_000.0


def _final_ev():
    return {"status_state": "post", "status_detail": "Final",
            "scores": {"Fritz": "6-2, 4-6, 7-6(3)", "Tirante": ""}}


def _live_ev(a=42, b=0, detail="Halftime"):
    return {"status_state": "in", "status_detail": detail,
            "scores": {"Wake": a, "SMU": b}}


def test_final_stale():
    v = mod.decide({"label": "Fritz"}, _final_ev(),
                   {"yes_price_cents": 84, "status": "open"}, None, NOW)
    assert v["verdict"] == "STALE" and v["rule"] == "FINAL_STALE", v


def test_final_at_99_not_stale():
    v = mod.decide({"label": "Wake"}, _final_ev(),
                   {"yes_price_cents": 99, "status": "open"}, None, NOW)
    assert v["verdict"] == "NOT_STALE", v


def test_final_market_closed_not_stale():
    v = mod.decide({"label": "Fritz"}, _final_ev(),
                   {"yes_price_cents": 84, "status": "closed"}, None, NOW)
    assert v["verdict"] == "NOT_STALE", v


def test_lopsided_frozen_stale():
    prev = {"price_cents": 90, "seen_ts": NOW - 15 * 60}
    v = mod.decide({"label": "Wake"}, _live_ev(42, 0),
                   {"yes_price_cents": 90, "status": "open"}, prev, NOW,
                   stale_minutes=10, lopsided_margin=35)
    assert v["verdict"] == "STALE" and v["rule"] == "LOPSIDED_STALE", v
    assert v["lag_minutes"] == 15.0


def test_lopsided_frozen_too_short_not_stale():
    prev = {"price_cents": 90, "seen_ts": NOW - 5 * 60}
    v = mod.decide({"label": "Wake"}, _live_ev(42, 0),
                   {"yes_price_cents": 90, "status": "open"}, prev, NOW,
                   stale_minutes=10, lopsided_margin=35)
    assert v["verdict"] == "NOT_STALE", v


def test_lopsided_first_sighting_not_stale():
    v = mod.decide({"label": "Wake"}, _live_ev(42, 0),
                   {"yes_price_cents": 90, "status": "open"}, None, NOW)
    assert v["verdict"] == "NOT_STALE", v


def test_set_complete_stale():
    ev = _live_ev(6, 2, "Set 1 complete")
    ev["set_complete"] = True
    v = mod.decide({"label": "Tennis"}, ev,
                   {"yes_price_cents": 80, "status": "open"}, None, NOW)
    assert v["verdict"] == "STALE" and v["rule"] == "SET_COMPLETE_STALE", v


def test_missing_score_unknown():
    v = mod.decide({"label": "X"}, None,
                   {"yes_price_cents": 50, "status": "open"}, None, NOW)
    assert v["verdict"] == "UNKNOWN", v


def test_missing_price_unknown():
    v = mod.decide({"label": "X"}, _live_ev(), None, None, NOW)
    assert v["verdict"] == "UNKNOWN", v


def test_no_trade_code():
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stale_scan.py"),
               encoding="utf-8").read()
    for bad in ("requests.post", "POST /portfolio", "create_order"):
        # urlopen is used for GET reads only; assert no order/trade verbs exist
        if bad == "urlopen(":
            continue
        assert bad not in src, f"trade code found: {bad}"
    assert "urllib.request.Request(" in src  # GET reads only


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"{len(tests)}/{len(tests)} stale-scan tests passed")
