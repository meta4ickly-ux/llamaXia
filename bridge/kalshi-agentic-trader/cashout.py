# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Kalshi agentic cash-out engine.

Rules, in order — Caro-Kann: solid first, no trade without a target:
  1. Demo by default. Live needs KALSHI_ENV=production AND
     KALSHI_LIVE_TRADING=1 AND the --live flag. Anything else = dry run.
  2. No target in config.json for a position -> watch + log only, never sell.
  3. Take-profit: current value >= take_profit_total_cents -> limit sell
     at take_profit_price_cents (or the live bid, whichever is lower,
     so the sell actually rests where buyers are).
  4. Stop-loss: current value <= stop_loss_total_cents -> limit sell
     at stop_loss_price_cents.
  5. Caps: max_contracts_per_order / max_notional_cents_per_order.
     Over a cap -> refuse and log, never split silently.
  6. Resting sell already at the target price -> leave it alone.
     Stale resting sell -> cancel and replace.

Prices are Kalshi cents (1-99). Values are cents.
Current price = best YES bid from the order book, falling back to the
market's yes_bid / last_price. If no price is available, do nothing
and log "no_price" — never sell blind.

Every decision is logged to decisions.jsonl, and (if LOGLANG_KEY /
NOXCRIPT_KEY is in the environment) also as a Noxcript line via the
llamaXia bridge loglang.py. No credentials are ever logged.

Usage:
  python3 cashout.py --dry-run            # default: places nothing
  python3 cashout.py --env demo           # demo, real demo orders
  KALSHI_ENV=production KALSHI_LIVE_TRADING=1 python3 cashout.py --live
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # for loglang.py

from kalshi_client import KalshiClient  # noqa: E402

CONFIG_PATH = HERE / "config.json"
LOG_PATH = HERE / "decisions.jsonl"


def load_config(path: Path = CONFIG_PATH) -> dict:
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found — copy config.example.json to config.json and set your targets.")
    with open(path) as f:
        return json.load(f)


def _int_field(d: dict, *names, default=None):
    for n in names:
        if n in d and d[n] is not None:
            try:
                return int(d[n])
            except (TypeError, ValueError):
                continue
    return default


def position_value_cents(position: dict, price_cents: int) -> int:
    count = _int_field(position, "position", "count", "contracts", default=0)
    return count * price_cents


def current_price_cents(client, ticker: str) -> int | None:
    """Best YES bid (cents), else market yes_bid / last_price. None if unknown."""
    try:
        book = client.get_orderbook(ticker)
        bids = (book.get("orderbook") or {}).get("yes_bids") or book.get("yes_bids") or []
        if bids:
            # bids are [price, count] pairs, highest first
            return int(bids[0][0])
    except Exception:
        pass
    try:
        m = client.get_market(ticker)
        market = m.get("market", m)
        for key in ("yes_bid", "yes_bid_dollars", "last_price", "yes_price"):
            v = market.get(key)
            if v is not None:
                return int(float(v) * 100) if float(v) < 2 else int(v)
    except Exception:
        pass
    return None


def decide(position: dict, price_cents: int | None, target: dict | None,
           caps: dict) -> dict:
    """Pure decision logic — no network, no trades. Returns a decision dict."""
    ticker = position.get("ticker") or position.get("market_ticker", "?")
    count = _int_field(position, "position", "count", "contracts", default=0)
    base = {"ticker": ticker, "contracts": count, "price_cents": price_cents,
            "action": "hold", "reason": ""}
    if count <= 0:
        return {**base, "reason": "no_position"}
    if target is None:
        return {**base, "reason": "no_target_no_trade"}
    if price_cents is None:
        return {**base, "reason": "no_price_no_trade"}
    value = count * price_cents
    base["value_cents"] = value
    max_contracts = caps.get("max_contracts_per_order", 0) or 0
    max_notional = caps.get("max_notional_cents_per_order", 0) or 0
    if max_contracts and count > max_contracts:
        return {**base, "action": "refuse", "reason": "over_contract_cap"}
    if max_notional and value > max_notional:
        return {**base, "action": "refuse", "reason": "over_notional_cap"}
    tp_total = target.get("take_profit_total_cents")
    sl_total = target.get("stop_loss_total_cents")
    if tp_total is not None and value >= tp_total:
        sell_price = min(target.get("take_profit_price_cents") or price_cents, price_cents)
        return {**base, "action": "sell", "reason": "take_profit",
                "sell_price_cents": sell_price, "sell_count": count}
    if sl_total is not None and value <= sl_total:
        sell_price = min(target.get("stop_loss_price_cents") or price_cents, price_cents)
        return {**base, "action": "sell", "reason": "stop_loss",
                "sell_price_cents": sell_price, "sell_count": count}
    return {**base, "reason": "below_take_profit_above_stop"}


def log_decision(decision: dict, dry_run: bool, live: bool):
    entry = {"ts": int(time.time()), "env": os.environ.get("KALSHI_ENV", "demo"),
             "mode": "live" if live else ("dry_run" if dry_run else "demo"),
             **decision}
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")
    # Noxcript line, best-effort, never with amounts in plain text beyond
    # the "units" convention of the bridge log language.
    try:
        from loglang import encode_log_line
        plain = (f"watch kalshi {decision.get('ticker','')} "
                 f"{decision.get('action','hold')} {decision.get('reason','')} "
                 f"{decision.get('contracts',0)} units")
        with open(LOG_PATH, "a") as f:
            f.write(json.dumps({"noxcript": encode_log_line(plain)}) + "\n")
    except Exception:
        pass
    return entry


def run(client, config: dict, dry_run: bool, live: bool) -> list[dict]:
    targets = config.get("targets", {})
    caps = {"max_contracts_per_order": config.get("max_contracts_per_order", 100),
            "max_notional_cents_per_order": config.get("max_notional_cents_per_order", 10000)}
    decisions = []
    positions = client.get_positions()
    resting = {}
    try:
        for o in client.get_orders(status="resting"):
            resting.setdefault(o.get("ticker") or o.get("market_ticker"), []).append(o)
    except Exception:
        pass
    for pos in positions:
        ticker = pos.get("ticker") or pos.get("market_ticker")
        if not ticker:
            continue
        price = current_price_cents(client, ticker)
        decision = decide(pos, price, targets.get(ticker), caps)
        # If a resting sell is already at the target price, leave it alone.
        if decision["action"] == "sell":
            for o in resting.get(ticker, []):
                if o.get("side") in ("ask", "sell") and _int_field(o, "price", "yes_price") == decision["sell_price_cents"]:
                    decision = {**decision, "action": "hold",
                                "reason": "resting_sell_already_at_target"}
                    break
            else:
                # Cancel stale resting sells for this ticker before replacing.
                if not dry_run and live:
                    for o in resting.get(ticker, []):
                        if o.get("side") in ("ask", "sell"):
                            client.cancel_order(o["order_id"], ticker)
        if decision["action"] == "sell" and not dry_run and live:
            order = client.create_order(ticker, side="ask",
                                        price_cents=decision["sell_price_cents"],
                                        count=decision["sell_count"])
            decision = {**decision, "order": order}
        elif decision["action"] == "sell":
            decision = {**decision, "would_place": "limit_sell_ask",
                        "note": "dry_run_or_demo_gate — no order placed" if dry_run else "demo_mode"}
        log_decision(decision, dry_run=dry_run, live=live)
        decisions.append(decision)
        print(json.dumps(decision))
    return decisions


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Kalshi agentic cash-out (demo first)")
    ap.add_argument("--dry-run", action="store_true", default=True,
                    help="default: place nothing, log what would happen")
    ap.add_argument("--live", action="store_true",
                    help="actually place orders — requires production env + KALSHI_LIVE_TRADING=1")
    ap.add_argument("--env", choices=["demo", "production"], default=None)
    ap.add_argument("--config", default=str(CONFIG_PATH))
    args = ap.parse_args(argv)
    if args.env:
        os.environ["KALSHI_ENV"] = args.env
    env = os.environ.get("KALSHI_ENV", "demo").lower()
    # Live in DEMO (fake money) needs only --live. Live in PRODUCTION
    # needs production env + KALSHI_LIVE_TRADING=1 + --live.
    live_ok = args.live and (
        env == "demo"
        or (env == "production" and os.environ.get("KALSHI_LIVE_TRADING") == "1"))
    dry_run = not live_ok
    if args.live and not live_ok:
        print("LIVE REFUSED: production needs KALSHI_ENV=production + "
              "KALSHI_LIVE_TRADING=1 + --live. Running as dry run instead.",
              file=sys.stderr)
    config = load_config(Path(args.config))
    try:
        client = KalshiClient()  # ZD-033 host/env/live-flag validated inside
    except ValueError as e:
        print(f"LIVE REFUSED: {e}", file=sys.stderr); return 2
    if live_ok and client.env == "production" and os.environ.get("KALSHI_LIVE_TRADING") != "1":
        print("LIVE REFUSED: prod host without KALSHI_LIVE_TRADING=1", file=sys.stderr); return 2
    print(f"env={env} mode={'live' if live_ok else 'dry_run'} "
          f"targets={len(config.get('targets', {}))}")
    run(client, config, dry_run=dry_run, live=live_ok)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
