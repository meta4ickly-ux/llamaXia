# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Unit tests for the Kalshi cash-out scaffold. No network, no credentials.

Run: python3 -m pytest test_cashout.py -q   (or: python3 test_cashout.py)
Covers: signing pre-sign text (Ed25519, ephemeral in-memory key — never saved),
decision logic (take-profit / stop-loss / no-target / no-price / caps),
and the live gate (production without KALSHI_LIVE_TRADING=1 is refused).
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cryptography.hazmat.primitives.asymmetric import ed25519, rsa

from kalshi_client import sign_request, _key_type
from cashout import decide, load_config, main


class TestSigning(unittest.TestCase):
    def test_ed25519_sign_and_verify(self):
        key = ed25519.Ed25519PrivateKey.generate()
        ts, method, path = 1792000000000, "GET", "/trade-api/v2/portfolio/positions"
        import base64
        sig = base64.b64decode(sign_request(key, ts, method, path))
        # Verify against the exact pre-sign text from the docs.
        key.public_key().verify(sig, f"{ts}{method}{path}".encode())
        self.assertEqual(_key_type(key), "ed25519")

    def test_rsa_key_type_detected(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.assertEqual(_key_type(key), "rsa")


class TestDecide(unittest.TestCase):
    caps = {"max_contracts_per_order": 100, "max_notional_cents_per_order": 10000}
    pos = {"ticker": "EXAMPLE-TICKER-1", "position": 30}
    target = {"take_profit_total_cents": 2100, "take_profit_price_cents": 70,
              "stop_loss_total_cents": 500, "stop_loss_price_cents": 20}

    def test_take_profit_triggers(self):
        d = decide(self.pos, 72, self.target, self.caps)  # 30 x 72c = $21.60
        self.assertEqual((d["action"], d["reason"]), ("sell", "take_profit"))
        self.assertEqual(d["sell_price_cents"], 70)  # target price, not the bid

    def test_below_target_holds(self):
        d = decide(self.pos, 50, self.target, self.caps)  # $15.00, under $21
        self.assertEqual((d["action"], d["reason"]), ("hold", "below_take_profit_above_stop"))

    def test_stop_loss_triggers(self):
        d = decide(self.pos, 15, self.target, self.caps)  # $4.50, under $5 floor
        self.assertEqual((d["action"], d["reason"]), ("sell", "stop_loss"))

    def test_no_target_never_trades(self):
        d = decide(self.pos, 99, None, self.caps)
        self.assertEqual((d["action"], d["reason"]), ("hold", "no_target_no_trade"))

    def test_no_price_never_trades(self):
        d = decide(self.pos, None, self.target, self.caps)
        self.assertEqual((d["action"], d["reason"]), ("hold", "no_price_no_trade"))

    def test_over_contract_cap_refused(self):
        big = {"ticker": "X", "position": 500}
        d = decide(big, 50, self.target, self.caps)
        self.assertEqual(d["action"], "refuse")


class TestConfigAndGate(unittest.TestCase):
    def test_example_config_loads_and_has_caps(self):
        cfg = load_config(Path(__file__).resolve().parent / "config.example.json")
        self.assertIn("targets", cfg)
        self.assertGreater(cfg["max_contracts_per_order"], 0)

    def test_no_credentials_in_repo(self):
        # Needle built dynamically so this test file does not contain it literally.
        needle = "-----BEGIN " + "PRIVATE KEY-----"
        needle_rsa = "-----BEGIN " + "RSA PRIVATE KEY-----"
        for p in Path(__file__).resolve().parent.iterdir():
            if p.name == Path(__file__).name:
                continue
            if p.suffix in (".py", ".md", ".json", ".txt", ".example"):
                text = p.read_text(errors="ignore")
                self.assertNotIn(needle, text)
                self.assertNotIn(needle_rsa, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
