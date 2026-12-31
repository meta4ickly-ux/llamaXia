#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Noxcript tests — run: python3 test_loglang.py

Checks, all with the throwaway demo key `noxcript-demo-2026`
(demo only, never the live key) plus one ephemeral key:
1. Lexicon is 39 terms, all unique, and matches the spec table.
2. The spec's 3 worked examples encode exactly as written.
3. The Watch sector's 3 worked examples encode exactly as written.
4. The bridge README yawser line encodes exactly as written.
5. Round-trip: every sample line decodes back to itself.
6. Wrong key does NOT decode cleanly.
7. No key in the environment raises ValueError (clean error).
8. Reader warns on a wrong-key decode.

No live key, no pay, no network. Exit 0 = all pass.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loglang import LEXICON, SAMPLE_LINES, decode, encode  # noqa: E402

DEMO_KEY = "noxcript-demo-2026"  # demo only, never the live key

SPEC_EXAMPLES = [
    ("watch crew saved civilian", "a전스y닥춤f녹퀜6-솔"),
    ("quiet pilot judge pay 5 units approved", "a하스y쉼막2음6거.)r멈q방나x가"),
    ("stop swarm launch wing rest", "ja스3닥춤f단시6?람w잠,"),
]
WATCH_EXAMPLES = [
    ("watch crew market confirmed", "a전스y닥춤fp함n하pf멈도허84i솔가6쉼"),
    ("watch qwen launch ready", "a전스y음막1장6장녹"),
    ("watch crew swarm blocked", "a전스y닥춤f막람도u사읍"),
]
README_EXAMPLE = ("watch crew market likely", "a전스y닥춤fp함n하pf멈바춤53l위")

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def main() -> int:
    # 1. Lexicon count + uniqueness + spec table match
    check("lexicon is 39 terms", len(LEXICON) == 39, f"got {len(LEXICON)}")
    check("lexicon tokens unique", len(set(LEXICON.values())) == len(LEXICON))
    spec_text = open(
        os.path.expanduser("~/workspace/goals/llamaxia/files/log-language-spec.md"),
        encoding="utf-8",
    ).read()
    spec_rows = dict(re.findall(r"\| (\w+) \| (\S+) \|", spec_text))
    spec_rows.pop("English", None)
    check("spec table matches code lexicon", spec_rows == LEXICON,
          f"spec={len(spec_rows)} code={len(LEXICON)}")

    # 2–4. Worked examples, demo key
    for plain, claimed in SPEC_EXAMPLES + WATCH_EXAMPLES + [README_EXAMPLE]:
        check(f"encode {plain!r}", encode(plain, DEMO_KEY) == claimed,
              f"got {encode(plain, DEMO_KEY)!r} claimed {claimed!r}")
        check(f"decode {plain!r}", decode(claimed, DEMO_KEY) == plain)

    # 5. Round-trip, demo key + ephemeral key
    for line in SAMPLE_LINES:
        check(f"round-trip {line!r}", decode(encode(line, DEMO_KEY), DEMO_KEY) == line)
    from loglang import _self_test
    check("loglang --test self-test", _self_test())

    # 6. Wrong key does not decode cleanly
    wrong = decode(encode(SAMPLE_LINES[0], DEMO_KEY), "a-different-key")
    check("wrong key does not decode", wrong != SAMPLE_LINES[0], f"got {wrong!r}")

    # 7. No key raises cleanly (subprocess, env scrubbed)
    env = {k: v for k, v in os.environ.items() if k not in ("LOGLANG_KEY", "NOXCRIPT_KEY")}
    r = subprocess.run(
        [sys.executable, "loglang.py", "encode", "watch crew saved civilian"],
        capture_output=True, text=True, env=env,
        cwd=os.path.dirname(os.path.abspath(__file__)),
    )
    check("no key: clean error, exit 1, no traceback",
          r.returncode == 1 and "Traceback" not in r.stderr and "Noxcript key missing" in r.stderr,
          f"exit={r.returncode} stderr={r.stderr[:120]!r}")

    # 8. Reader warns on wrong-key decode
    r = subprocess.run(
        [sys.executable, "noxcript-reader.py", "--no-shake", SPEC_EXAMPLES[0][1]],
        capture_output=True, text=True,
        env={**os.environ, "LOGLANG_KEY": "wrong-key"},
        cwd=os.path.dirname(os.path.abspath(__file__)),
    )
    check("reader warns on wrong key", "WARNING" in r.stderr and "wrong key" in r.stderr)
    r = subprocess.run(
        [sys.executable, "noxcript-reader.py", "--no-shake", SPEC_EXAMPLES[0][1]],
        capture_output=True, text=True,
        env={**os.environ, "LOGLANG_KEY": DEMO_KEY},
        cwd=os.path.dirname(os.path.abspath(__file__)),
    )
    check("reader clean decode has no warning", "WARNING" not in r.stderr
          and "watch crew saved civilian" in r.stdout)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURES: {FAILURES}")
        return 1
    print("All Noxcript tests PASS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
