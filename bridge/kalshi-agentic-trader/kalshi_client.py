# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Kalshi signed API client — official API, Ed25519 (recommended) + RSA.

Auth verified against https://docs.kalshi.com/getting_started/api_keys
(updated 2026-11-13):
  pre-sign text = timestamp_ms + HTTP_METHOD + path
  (path from /trade-api/v2, WITHOUT the query string)
  Ed25519: sign the string directly (RFC 8032)
  RSA: RSA-PSS with SHA-256 (MGF1-SHA-256, salt length = digest length)
  Headers: KALSHI-ACCESS-KEY, KALSHI-ACCESS-TIMESTAMP, KALSHI-ACCESS-SIGNATURE

Order endpoints verified Nov 14, 2026:
  Legacy POST /portfolio/orders was switched off late June 2026 (410).
  Use V2: POST /portfolio/events/orders, DELETE /portfolio/events/orders/{id}
  V2 is single-book, YES perspective: side "bid" = buy YES, "ask" = sell YES.
  Market orders were removed Feb 2026 — every order has a price.

Credentials: environment only. KALSHI_API_KEY_ID + KALSHI_PRIVATE_KEY_PATH
(path to PEM file) or KALSHI_PRIVATE_KEY_PEM (vault-injected PEM text).
Never hard-code a key, never print one, never log one.
"""
from __future__ import annotations

import base64
import json
import os
import time
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

PRODUCTION_BASE = "https://api.elections.kalshi.com/trade-api/v2"
DEMO_BASE = "https://demo-api.kalshi.co/trade-api/v2"
# Kalshi's recommended prod host is external-api.kalshi.com; same path.
# Override with KALSHI_BASE_URL if that host is the one in use.

DEFAULT_TIMEOUT = 15
# ZD-033: base-URL allowlist. Demo env can never reach a prod host and
# vice versa; prod additionally requires KALSHI_LIVE_TRADING=1. https only.
_DEMO_HOSTS={"demo-api.kalshi.co"}
_PROD_HOSTS={"api.elections.kalshi.com","external-api.kalshi.com"}
def validate_base_url(base_url, env):
    u=urlparse(base_url)
    if u.scheme!="https" or u.username or u.password or u.query or u.fragment or u.port not in (None,443) or u.path.rstrip("/")!="/trade-api/v2":
        raise ValueError(f"HOLD: Kalshi base URL not allowlisted: {base_url!r}")
    host=(u.hostname or "").lower()
    if host in _DEMO_HOSTS:
        if env!="demo": raise ValueError("HOLD: demo Kalshi host requires KALSHI_ENV=demo")
        return "demo"
    if host in _PROD_HOSTS:
        if env!="production": raise ValueError("HOLD: production Kalshi host requires KALSHI_ENV=production (demo gate cannot reach prod)")
        if os.environ.get("KALSHI_LIVE_TRADING")!="1": raise ValueError("HOLD: production Kalshi host requires KALSHI_LIVE_TRADING=1")
        return "production"
    raise ValueError(f"HOLD: Kalshi host not allowlisted: {host!r}")


class KalshiAuthError(RuntimeError):
    """401 from Kalshi — credentials rejected. Retrying the same key won't help."""


def _load_private_key(pem_bytes: bytes):
    return serialization.load_pem_private_key(pem_bytes, password=None)


def _key_type(private_key) -> str:
    name = type(private_key).__name__
    if "Ed25519" in name:
        return "ed25519"
    if "RSAPrivateKey" in name or "RSA" in name:
        return "rsa"
    raise ValueError(f"Unsupported private key type: {name}")


def sign_request(private_key, timestamp_ms: int, method: str, path: str) -> str:
    """Sign timestamp + method + path. Returns base64 signature. No key material leaves."""
    msg = f"{timestamp_ms}{method.upper()}{path}".encode("utf-8")
    ktype = _key_type(private_key)
    if ktype == "ed25519":
        sig = private_key.sign(msg)
    else:
        sig = private_key.sign(
            msg,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA256(),
        )
    return base64.b64encode(sig).decode("ascii")


class KalshiClient:
    def __init__(self, base_url: str | None = None, key_id: str | None = None,
                 private_key_path: str | None = None, private_key_pem: str | None = None,
                 session: requests.Session | None = None):
        env = (os.environ.get("KALSHI_ENV") or "demo").lower()
        self.base_url = (base_url or os.environ.get("KALSHI_BASE_URL")
                         or (PRODUCTION_BASE if env == "production" else DEMO_BASE)).rstrip("/")
        self.env = validate_base_url(self.base_url, env)  # ZD-033
        self.key_id = key_id or os.environ.get("KALSHI_API_KEY_ID")
        if not self.key_id:
            raise ValueError("KALSHI_API_KEY_ID is not set (environment / secure vault only).")
        pem_bytes: bytes | None = None
        if private_key_pem:
            pem_bytes = private_key_pem.encode("utf-8")
        elif private_key_path or os.environ.get("KALSHI_PRIVATE_KEY_PATH"):
            with open(private_key_path or os.environ["KALSHI_PRIVATE_KEY_PATH"], "rb") as f:
                pem_bytes = f.read()
        elif os.environ.get("KALSHI_PRIVATE_KEY_PEM"):
            pem_bytes = os.environ["KALSHI_PRIVATE_KEY_PEM"].encode("utf-8")
        if not pem_bytes:
            raise ValueError("No Kalshi private key: set KALSHI_PRIVATE_KEY_PATH or KALSHI_PRIVATE_KEY_PEM.")
        self._private_key = _load_private_key(pem_bytes)
        self.key_type = _key_type(self._private_key)
        self.session = session or requests.Session()

    # -- low-level -----------------------------------------------------------
    def _headers(self, method: str, path: str) -> dict:
        ts = int(time.time() * 1000)
        return {
            "KALSHI-ACCESS-KEY": self.key_id,
            "KALSHI-ACCESS-TIMESTAMP": str(ts),
            "KALSHI-ACCESS-SIGNATURE": sign_request(self._private_key, ts, method, path),
            "Content-Type": "application/json",
        }

    def request(self, method: str, path: str, params: dict | None = None,
                body: dict | None = None) -> dict:
        # Signature covers the path WITHOUT the query string (per Kalshi docs).
        url = self.base_url + path
        resp = self.session.request(method, url, headers=self._headers(method, path),
                                    params=params, json=body, timeout=DEFAULT_TIMEOUT)
        if resp.status_code == 401:
            raise KalshiAuthError(f"Kalshi 401: {resp.text[:300]}")
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    # -- public (no key needed, but signed client can call them too) ---------
    def get_market(self, ticker: str) -> dict:
        return self.request("GET", f"/markets/{ticker}")

    def get_orderbook(self, ticker: str) -> dict:
        return self.request("GET", f"/markets/{ticker}/orderbook")

    # -- portfolio (auth, scope: read) ---------------------------------------
    def get_balance(self) -> dict:
        return self.request("GET", "/portfolio/balance")

    def get_positions(self) -> list[dict]:
        data = self.request("GET", "/portfolio/positions")
        return data.get("positions", data if isinstance(data, list) else [])

    def get_orders(self, status: str = "resting") -> list[dict]:
        data = self.request("GET", "/portfolio/orders", params={"status": status})
        return data.get("orders", [])

    # -- orders V2 (auth, scope: write::trade) -------------------------------
    def create_order(self, ticker: str, side: str, price_cents: int,
                     count: int, client_order_id: str | None = None) -> dict:
        """V2 create. side: 'bid' (buy YES) or 'ask' (sell YES). price in cents (1-99)."""
        if side not in ("bid", "ask"):
            raise ValueError("side must be 'bid' or 'ask' (YES perspective)")
        if not (1 <= price_cents <= 99):
            raise ValueError("price_cents must be 1-99")
        if count < 1:
            raise ValueError("count must be >= 1")
        body = {"ticker": ticker, "side": side, "price": price_cents, "count": count}
        if client_order_id:
            body["client_order_id"] = client_order_id
        return self.request("POST", "/portfolio/events/orders", body=body)

    def cancel_order(self, order_id: str, market_ticker: str) -> dict:
        return self.request("DELETE", f"/portfolio/events/orders/{order_id}",
                            params={"market_ticker": market_ticker})

    def set_exit_trigger(self, ticker: str, price_cents: int) -> dict:
        """Kalshi-native exit trigger (scope write::trade).
        VERIFY: method/fields against current docs before relying on this —
        the limit-sell path in cashout.py is the primary cash-out route.
        """
        return self.request("POST", f"/portfolio/positions/{ticker}/exit_trigger",
                            body={"price": price_cents})

    def delete_exit_trigger(self, ticker: str) -> dict:
        return self.request("DELETE", f"/portfolio/positions/{ticker}/exit_trigger")
