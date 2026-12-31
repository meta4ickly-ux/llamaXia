#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Noxcript reader — hits like an earthquake.

Reads a Noxcript-encoded log line or file, decodes it with the key
from the environment (LOGLANG_KEY / NOXCRIPT_KEY, never hard-coded,
never printed), and prints it plain + encoded, with an earthquake
reveal: the line shakes in, then lands.

Reuses loglang.py encode/decode — does NOT rewrite it.
The demo key is NEVER a live key; it is only for the --demo example.

Usage:
    # The example line below is the DEMO line, encoded with the
    # throwaway demo key — decode it ONLY with that demo key.
    # A live key will NOT decode it; it garbles it, with no error.
    LOGLANG_KEY='noxcript-demo-2026' python3 noxcript-reader.py "a전스y닥춤f단시6?람wx4"
    LOGLANG_KEY='<your key>' python3 noxcript-reader.py --file logline.txt
    LOGLANG_KEY='<your key>' python3 noxcript-reader.py --file log.txt --shake
    python3 noxcript-reader.py --demo        # demo line, throwaway key, labelled
    python3 noxcript-reader.py --test        # round-trip test

Wrong key: the cipher has no authentication, so a wrong key
returns garbage instead of an error. reveal() warns when the
decoded text still contains Hangul or other non-log
characters — that means wrong key, or demo line vs live key.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loglang import decode, decode_log_line, encode, encode_log_line  # noqa: E402

DEMO_KEY = "noxcript-demo-2026"  # demo only, never the live key
DEMO_LINE = "watch crew launch wing ready"


def shake_print(text: str, shakes: int = 6, delay: float = 0.07) -> None:
    """Earthquake reveal: print the line shaking side to side, then land."""
    for i in range(shakes):
        offset = random.choice([-3, -2, -1, 1, 2, 3])
        pad = " " * max(0, 3 + offset)
        sys.stdout.write(f"\r{pad}{text}")
        sys.stdout.flush()
        time.sleep(delay)
    sys.stdout.write(f"\r{text}\n")
    sys.stdout.flush()


def looks_like_clean_log_line(text: str) -> bool:
    """A clean decode is lowercase English log words, digits and
    plain punctuation only. Hangul left in the result means the
    key was wrong (or demo line vs live key) — the cipher returns
    garbage, not an error. Added Nov 8, 2026."""
    import re

    if re.search(r"[가-힣]", text):
        return False
    return bool(re.fullmatch(r"[a-z0-9 .,;:!?\-'\"()\[\]→_]+", text))


def reveal(encoded: str, shake: bool = True, delay: float = 0.07) -> str:
    """Decode one encoded line and reveal it with the earthquake hit."""
    plain = decode_log_line(encoded)
    print("— NOXCRIPT —")
    print(f"encoded: {encoded}")
    print("decoding… the ground shakes…")
    if shake:
        shake_print(plain, delay=delay)
    else:
        print(plain)
    print(f"plain:   {plain}")
    if not looks_like_clean_log_line(plain):
        print(
            "WARNING: decoded line still contains Hangul / non-log "
            "characters — wrong key, or demo line decoded with a "
            "live key (or live line with the demo key).",
            file=sys.stderr,
        )
    print("— QUAKE LANDED —")
    return plain


def main() -> int:
    p = argparse.ArgumentParser(description="Noxcript reader — earthquake reveal")
    p.add_argument("line", nargs="?", help="one encoded Noxcript line")
    p.add_argument("--file", help="file with one encoded line per line")
    p.add_argument("--shake", action="store_true", default=True,
                   help="shake reveal (default on)")
    p.add_argument("--no-shake", dest="shake", action="store_false",
                   help="no shake, plain print")
    p.add_argument("--demo", action="store_true",
                   help="decode the demo line with the throwaway demo key")
    p.add_argument("--test", action="store_true", help="round-trip test")
    args = p.parse_args()

    if args.test:
        from loglang import _self_test
        return 0 if _self_test() else 1

    if args.demo:
        encoded = encode(DEMO_LINE, DEMO_KEY)
        print("[demo only — throwaway key, never the live key]")
        print(f"plain (demo): {DEMO_LINE}")
        print(f"encoded: {encoded}")
        return 0 if decode(encoded, DEMO_KEY) == DEMO_LINE else 1

    lines: list[str] = []
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
    elif args.line:
        lines = [args.line]
    else:
        p.print_help()
        return 2

    for encoded in lines:
        try:
            reveal(encoded, shake=args.shake)
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
