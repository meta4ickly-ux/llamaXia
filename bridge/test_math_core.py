#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""Tests for math_core.py — all in one file, stdlib only."""
import math
from math_core import (
    exp_series, mat_exp, rotate, rotate_vector,
    softmax, cross_entropy, loss_from_logits,
    surprise_score, is_high_confidence,
)

def approx(a, b, tol=1e-9):
    return abs(a - b) < tol

def test_exp_series():
    assert approx(exp_series(0.0), 1.0)
    assert approx(exp_series(1.0), math.e, 1e-12)
    assert approx(exp_series(2.0), math.e ** 2, 1e-12)
    assert approx(exp_series(-1.0), 1 / math.e, 1e-12)

def test_rotate():
    # pi/2: (1,0) -> (0,1)
    x, y = rotate_vector((1, 0), math.pi / 2)
    assert approx(x, 0.0, 1e-9) and approx(y, 1.0, 1e-9)
    # 2pi: full circle, back to start (series error ~3e-9, use 1e-6)
    x, y = rotate_vector((1, 0), 2 * math.pi)
    assert approx(x, 1.0, 1e-6) and approx(y, 0.0, 1e-6)
    # length preserved
    x, y = rotate_vector((3, 4), 0.65)
    assert approx(math.hypot(x, y), 5.0, 1e-9)
    # rotate() matches cos/sin matrix
    r = rotate(0.65)
    assert approx(r[0][0], math.cos(0.65), 1e-9)
    assert approx(r[0][1], -math.sin(0.65), 1e-9)
    assert approx(r[1][0], math.sin(0.65), 1e-9)
    assert approx(r[1][1], math.cos(0.65), 1e-9)

def test_cross_entropy():
    assert approx(cross_entropy([1.0, 0.0], 0), 0.0)
    assert approx(cross_entropy([0.5, 0.5], 0), math.log(2))
    assert cross_entropy([0.1, 0.9], 0) > cross_entropy([0.9, 0.1], 0)
    # softmax sums to 1, loss from logits is finite
    assert approx(sum(softmax([2, 1, 0])), 1.0)
    assert loss_from_logits([2, 1, 0], 0) < loss_from_logits([2, 1, 0], 2)

def test_surprise():
    assert surprise_score(0.99) < surprise_score(0.51)
    assert is_high_confidence(0.99) is True
    assert is_high_confidence(0.51) is False
    assert is_high_confidence(0.9) is True

if __name__ == "__main__":
    test_exp_series(); test_rotate(); test_cross_entropy(); test_surprise()
    print("math_core tests: PASS 4/4")
