# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
Noxcript — the crew's private log language. Live-ready, not test-only.

Purpose: the llamaXia log is write-only and pilot-led. Noxcript lets
Watch write a log line and Judge / the pilot read it, while anyone
else reading the raw log sees only ciphered Hangul-like text they
cannot parse — no plain English, no plain numbers, no plain amounts.

Layers
------
1. Lexicon: known log terms are replaced with Noxcript (Hangul)
   tokens before anything else. Unknown words stay as Latin — they
   are still ciphered in layer 2, so they are not readable either.
2. Cipher: a keyed character shift over a fixed alphabet, driven
   by SHA-256 of the key. Reversible only with the same key.

Key
---
The key lives in the environment ONLY, as LOGLANG_KEY (or
NOXCRIPT_KEY). It is never hard-coded, never written to a file,
never printed, never put in a log line. No key in the environment
means encode()/decode() raise — except the __main__ self-test,
which generates one ephemeral in-memory key for that run only.

Wrong key: decode() does NOT raise on a wrong key. The cipher
has no authentication, so a wrong key returns garbage text
instead of an error. A clean decode is lowercase English log
words only; if the result still contains Hangul, digits mixed
with symbols, or unreadable characters, the key is wrong (or
the line was encoded under a different key — demo vs live).
The reader (noxcript-reader.py) now warns on that. This is
obfuscation for the crew log, not authenticated crypto — the
spec says so, and a bad verdict in Noxcript is still a bad
verdict.

Pen-test Dec 9, 2026 (L-7): the cipher is unauthenticated
obfuscation BY DESIGN and is left exactly as-is. Integrity does
NOT come from this cipher — it comes from the HMAC chain in
integrity.py, which signs the plain JSONL log lines and the
ledger rows (key from env LLAMAXIA_HMAC_KEY only). Do not "fix"
this cipher into authenticated crypto; that would change the
log language itself, which is a founder decision.

Live use (NOT wired in yet — that is a founder decision)
--------------------------------------------------------
- Watch:  encode_log_line(plain, key)  -> write the result to the log.
- Judge:  decode_log_line(encoded, key) -> read it, judge it, log the verdict.
- Pilot:  holds the decoder (the key, in environment only).
- The bridge (bridge.py) is NOT changed by this file. No Pay,
  no live wiring, no credentials.

Usage
-----
    LOGLANG_KEY='<your key>' python3 loglang.py encode "watch crew saved civilian"
    LOGLANG_KEY='<your key>' python3 loglang.py decode "<noxcript text>"
    python3 loglang.py --test        # round-trip test, ephemeral key
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sys

# ---------------------------------------------------------------------------
# Lexicon: English log term -> Noxcript token (Hangul, invented tokens).
# Tokens are invented Noxcript words written in Hangul script. The script
# is Korean Hangul; the words themselves are crew-invented, not standard
# Korean, and not a dialect claim about any real place or people.
# ---------------------------------------------------------------------------

LEXICON = {
    # Loop — the core, in order
    "quiet": "녹잠",
    "watch": "녹시",
    "hype": "불소리",
    "judge": "녹심",
    "pay": "녹값",
    "log": "녹서",
    "rest": "녹쉼",
    # People / roles
    "pilot": "녹장",
    "crew": "녹무리",
    "civilian": "녹민",
    "clippy": "녹삐",
    "josiah": "녹시아",
    "sol": "녹솔",
    "nox": "녹스",
    "glacia": "녹빙",
    "ember": "녹불",
    "jev": "녹젭",
    "qwen": "녹퀜",
    # Outcomes / states
    "saved": "구했",
    "save": "구함",
    "swarm": "떼무리",
    "stop": "멈춤",
    "cap": "한도",
    "floor": "바닥",
    "launch": "날음",
    "wing": "날개",
    "galaxy": "별무리",
    "town": "녹읍",
    "workshop": "녹방",
    "war": "전장",
    "room": "방",
    "singularity": "하나됨",
    "humanity": "사람무리",
    "amount": "값수",
    "units": "단위",
    "approved": "허가",
    "denied": "거절",
    "blocked": "막힘",
    "ready": "준비",
}

REVERSE_LEXICON = {v: k for k, v in LEXICON.items()}

# Numbers are never left plain: digits are cipher-shifted in layer 2,
# and amounts are always written as "<n> units" in the plain line
# (e.g. "pay 5 units") so the word "units" maps to 단위 and the digit
# itself is scrambled. No amount ever appears as plain text in a log.

# ---------------------------------------------------------------------------
# Cipher alphabet — every character that can appear in a Noxcript line.
# ---------------------------------------------------------------------------

_HANGUL_CHARS = sorted({ch for token in LEXICON.values() for ch in token})
_ALPHABET_CHARS = (
    list("abcdefghijklmnopqrstuvwxyz0123456789")
    + [" ", ".", ",", ";", ":", "!", "?", "-", "'", '"', "(", ")", "[", "]", "→", "_"]
    + _HANGUL_CHARS
)
ALPHABET = "".join(dict.fromkeys(_ALPHABET_CHARS))
_INDEX = {ch: i for i, ch in enumerate(ALPHABET)}


def _get_key(key: str | None) -> str:
    if key:
        return key
    env_key = os.environ.get("LOGLANG_KEY") or os.environ.get("NOXCRIPT_KEY")
    if env_key:
        return env_key
    raise ValueError(
        "Noxcript key missing: set LOGLANG_KEY in the environment. "
        "The key is never hard-coded and never printed."
    )


def _keystream(key: str, length: int) -> list[int]:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return [digest[i % len(digest)] for i in range(length)]


def _to_noxcript(plain: str) -> str:
    """Layer 1: lexical substitution, word by word."""
    def repl(match: re.Match) -> str:
        word = match.group(0).lower()
        return LEXICON.get(word, word)

    return re.sub(r"[a-z]+", repl, plain.lower())


def _from_noxcript(text: str) -> str:
    """Reverse layer 1: Noxcript tokens back to English, token by token."""
    def repl(match: re.Match) -> str:
        token = match.group(0)
        return REVERSE_LEXICON.get(token, token)

    return re.sub(r"[가-힣]+", repl, text)


def _cipher(text: str, key: str, encode: bool) -> str:
    shifts = _keystream(key, len(text))
    out = []
    for i, ch in enumerate(text):
        if ch not in _INDEX:
            out.append(ch)
            continue
        shift = shifts[i] % len(ALPHABET)
        idx = _INDEX[ch]
        new_idx = (idx + shift) % len(ALPHABET) if encode else (idx - shift) % len(ALPHABET)
        out.append(ALPHABET[new_idx])
    return "".join(out)


def encode(text: str, key: str | None = None) -> str:
    """Encode a plain English log line into Noxcript. Key from env if omitted."""
    k = _get_key(key)
    return _cipher(_to_noxcript(text), k, encode=True)


def decode(text: str, key: str | None = None) -> str:
    """Decode a Noxcript log line back to English. Key from env if omitted."""
    k = _get_key(key)
    return _from_noxcript(_cipher(text, k, encode=False))


# Live-ready helpers — same functions, named for the log path.
def encode_log_line(plain: str, key: str | None = None) -> str:
    return encode(plain, key)


def decode_log_line(encoded: str, key: str | None = None) -> str:
    return decode(encoded, key)


SAMPLE_LINES = [
    "watch crew saved civilian",
    "quiet pilot judge pay 5 units approved",
    "stop swarm launch wing rest",
]


def _self_test() -> bool:
    """Round-trip test with an ephemeral in-memory key. Never prints the key."""
    test_key = secrets.token_hex(16)
    ok = True
    for line in SAMPLE_LINES:
        encoded = encode(line, test_key)
        decoded = decode(encoded, test_key)
        passed = decoded == line
        ok = ok and passed
        print(f"{'PASS' if passed else 'FAIL'}: {line!r} -> {encoded!r} -> {decoded!r}")
    # A wrong key must NOT decode cleanly.
    wrong = decode(encode(SAMPLE_LINES[0], test_key), secrets.token_hex(16))
    wrong_ok = wrong != SAMPLE_LINES[0]
    print(f"{'PASS' if wrong_ok else 'FAIL'}: wrong key does not decode")
    return ok and wrong_ok


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--test":
        sys.exit(0 if _self_test() else 1)
    if len(sys.argv) >= 3 and sys.argv[1] in ("encode", "decode"):
        fn = encode if sys.argv[1] == "encode" else decode
        try:
            print(fn(" ".join(sys.argv[2:])))
        except ValueError as e:
            # Clean error, no traceback: missing key is a usage
            # error, not a crash. (Fixed Nov 8, 2026.)
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    print(__doc__)
    print("Usage: python3 loglang.py --test | encode <line> | decode <line>")
    sys.exit(2)
