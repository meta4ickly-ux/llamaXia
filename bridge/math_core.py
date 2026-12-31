#!/usr/bin/env python3
# NOXELS(TM) SEALED — Copyright (c) 2026 Jose Marquez / Nox Agency. Proprietary, all rights reserved. See LICENSE.
"""
llamaXia math_core — ALL the study math in ONE file.
Nov 9, 2026 — from the 3Blue1Brown cross-entropy / e^x / rotation study.

One module, no new dependencies, pure stdlib. Pay stays DISABLED.
Nothing here touches a wallet, a key, or a chain.

What lives here, in order:
  1. e^x as a Taylor series — e^x = sum x^n / n!
  2. Matrix exponential — same sum, with matrices. e^M rotates.
  3. Rotation — e^([[0,-1],[1,0]] * t) = [[cos t, -sin t],[sin t, cos t]]
  4. Softmax + cross-entropy — Loss = Information.
     A model predicts the next token, cross-entropy is how surprised
     it was by the real one. Lower loss = better compression = it
     learned the pattern, not just memorized words.
  5. Judge surprise — the bridge use: turn a judge's confidence
     into a surprise score, so Hype never pays alone and a confident
     guess is not mistaken for knowledge.

Usage:
  python3 math_core.py --demo
  python3 -m pytest test_math_core.py -v   # or: python3 test_math_core.py
"""

import math

# --- 1. e^x as a series -------------------------------------------------------
# e^x = x^0/0! + x^1/1! + x^2/2! + ... + x^n/n! + ...
# Machines don't "know" e — they add terms until it's close enough.

def exp_series(x, terms=20):
    """e^x via Taylor series. terms=20 is accurate to ~1e-15 for |x| < 5."""
    total = 0.0
    term = 1.0  # x^0 / 0!
    for n in range(terms):
        if n > 0:
            term *= x / n
        total += term
    return total


# --- 2. Matrices, plain lists -------------------------------------------------
# 2x2 matrices only — enough for rotation, no numpy needed.

def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(2)) for j in range(2)]
            for i in range(2)]

def mat_add(a, b):
    return [[a[i][j] + b[i][j] for j in range(2)] for i in range(2)]

def mat_scale(a, s):
    return [[a[i][j] * s for j in range(2)] for i in range(2)]

IDENTITY = [[1.0, 0.0], [0.0, 1.0]]
# The rotation generator: [[0, -1], [1, 0]]
ROT_GEN = [[0.0, -1.0], [1.0, 0.0]]

def mat_exp(m, terms=30):
    """e^M via the same series: I + M + M^2/2! + M^3/3! + ..."""
    total = [row[:] for row in IDENTITY]
    power = [row[:] for row in IDENTITY]  # M^0
    factorial = 1
    for n in range(1, terms):
        power = mat_mul(power, m)
        factorial *= n
        total = mat_add(total, mat_scale(power, 1.0 / factorial))
    return total

def rotate(t):
    """e^(ROT_GEN * t) — should equal [[cos t, -sin t],[sin t, cos t]]."""
    return mat_exp(mat_scale(ROT_GEN, t))

def rotate_vector(vec, t):
    """Spin a 2D vector (x, y) by angle t radians. Same length, new direction."""
    r = rotate(t)
    x, y = vec
    return (r[0][0] * x + r[0][1] * y, r[1][0] * x + r[1][1] * y)


# --- 3. Softmax + cross-entropy ----------------------------------------------
# Model outputs raw scores (logits). Softmax turns them into probabilities.
# Cross-entropy = -log(p_true). Surprised = high loss. Confident + right = low loss.

def softmax(logits):
    m = max(logits)
    exps = [math.exp(v - m) for v in logits]
    s = sum(exps)
    return [e / s for e in exps]

def cross_entropy(probs, true_index):
    """Loss in nats. p_true = 1.0 -> loss 0. p_true = 0.01 -> loss ~4.6."""
    p = max(probs[true_index], 1e-15)
    return -math.log(p)

def loss_from_logits(logits, true_index):
    return cross_entropy(softmax(logits), true_index)


# --- 4. Judge surprise (bridge use) ------------------------------------------
# The Codex rule: hype never pays alone, high confidence only.
# A judge that says APPROVE with p=0.99 is surprised 0.01 nats if right.
# A judge that says APPROVE with p=0.51 is surprised 0.67 nats — not confident.
# Use this as a *gate*, never as a verdict on its own.

def surprise_score(confidence):
    """confidence in (0, 1] -> surprise in nats. Lower = more confident."""
    return -math.log(max(min(confidence, 1.0), 1e-15))

def is_high_confidence(confidence, threshold=0.9):
    return confidence >= threshold


def demo():
    print("e^1 series (20 terms):", exp_series(1.0), "vs math.e:", math.e)
    print("e^0 series:", exp_series(0.0))
    print("rotate(0.65) [x0,y0]=[4,0]:", rotate_vector((4, 0), 0.65))
    print("rotate(pi/2) (1,0) ->", rotate_vector((1, 0), math.pi / 2))
    print("rotate(2pi) (1,0) ->", rotate_vector((1, 0), 2 * math.pi))
    print("softmax([2, 1, 0]):", [round(p, 3) for p in softmax([2, 1, 0])])
    print("cross-entropy, p_true=0.9:", round(cross_entropy([0.9, 0.1], 0), 3))
    print("cross-entropy, p_true=0.1:", round(cross_entropy([0.1, 0.9], 0), 3))
    print("surprise p=0.99:", round(surprise_score(0.99), 3),
          "| p=0.51:", round(surprise_score(0.51), 3))
    print("high confidence 0.99?", is_high_confidence(0.99),
          "| 0.51?", is_high_confidence(0.51))


if __name__ == "__main__":
    import sys
    if "--demo" in sys.argv:
        demo()
    else:
        print("math_core: e^x series, matrix rotation, softmax + cross-entropy, judge surprise.")
        print("Run: python3 math_core.py --demo")
