"""Numerical checks for research/coordbench/theory/partition_bound.md.

Nothing here is a proof. Each function is a check that COULD have falsified
a statement in the theory note, run before the statement was written down:

  brute_force   enumerate EVERY decentralized policy pair on a small discrete
                instance and compare the lower-left frontier of (E[O], E[L])
                with the frontier of cap policies alone   (Theorem 1)
  correlated    the same enumeration with dependent demands, where the
                theorem's hypothesis fails -- the control that shows the
                check can tell the difference
  sqrt_T        Monte Carlo of the escrow loss and the free-spending
                overspend against partition length            (Theorem 3)
  fractile      the optimal split equalizes stock-out probability (Theorem 2)

Run:  python research/coordbench/theory/partition_lab.py
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np


def outcomes(s1, s2, d1, d2, B):
    """Overspend and lost value for realized spends and demands (unit density)."""
    S = s1 + s2
    return np.maximum(S - B, 0), np.maximum(np.minimum(d1 + d2, B) - S, 0)


def policies(m):
    """Every sigma: {0..m} -> spend with sigma(d) <= d."""
    return [np.array(p) for p in itertools.product(*[range(d + 1) for d in range(m + 1)])]


def lower_hull(pts):
    """Lower-left convex hull of points (o, l): the frontier reachable with
    shared randomness."""
    pts = sorted(set((round(o, 12), round(l, 12)) for o, l in pts))
    hull = []
    for p in pts:
        if hull and p[1] >= hull[-1][1] - 1e-12:
            continue                       # dominated: more O and no less L
        while len(hull) >= 2:
            (x1, y1), (x2, y2) = hull[-2], hull[-1]
            if (x2 - x1) * (p[1] - y1) - (y2 - y1) * (p[0] - x1) <= 1e-12:
                hull.pop()
            else:
                break
        hull.append(p)
    return hull


def hull_value(hull, w_o, w_l):
    return min(w_o * o + w_l * l for o, l in hull)


def brute_force(m, B, joint):
    """joint[d1, d2] = P(D1=d1, D2=d2). Returns (all-policy hull, cap hull,
    worst gap over a sweep of weights)."""
    P = policies(m)
    d1, d2 = np.meshgrid(np.arange(m + 1), np.arange(m + 1), indexing="ij")
    all_pts, cap_pts = [], []
    caps = [np.minimum(np.arange(m + 1), c) for c in range(m + 1)]
    cap_set = {tuple(c) for c in caps}
    for p1 in P:
        s1 = p1[d1]
        for p2 in P:
            o, l = outcomes(s1, p2[d2], d1, d2, B)
            pt = (float((o * joint).sum()), float((l * joint).sum()))
            all_pts.append(pt)
            if tuple(p1) in cap_set and tuple(p2) in cap_set:
                cap_pts.append(pt)
    ha, hc = lower_hull(all_pts), lower_hull(cap_pts)
    gap = max(hull_value(hc, w, 1 - w) - hull_value(ha, w, 1 - w)
              for w in np.linspace(0.01, 0.99, 99))
    return ha, hc, gap, len(all_pts)


def independent(m, rng):
    a, b = rng.dirichlet(np.ones(m + 1)), rng.dirichlet(np.ones(m + 1))
    return np.outer(a, b)


def sqrt_T(Ts, n=400_000, mu=10.0, sd=4.0, seed=0):
    """Critically loaded: B = E[D1 + D2]. Escrow at the even split; free
    spending. Loss / sqrt(T) should be flat."""
    rng = np.random.default_rng(seed)
    rows = []
    for T in Ts:
        # per-epoch demand: gamma with the requested mean and sd, summed over T
        k, th = (mu / sd) ** 2, sd ** 2 / mu
        D1 = rng.gamma(k * T, th, n)
        D2 = rng.gamma(k * T, th, n)
        B = 2 * mu * T
        s = B / 2
        _, L_esc = outcomes(np.minimum(D1, s), np.minimum(D2, s), D1, D2, B)
        O_free, _ = outcomes(D1, D2, D1, D2, B)
        rows.append(dict(T=T, L_escrow=float(L_esc.mean()),
                         O_free=float(O_free.mean()),
                         L_over_sd_sqrtT=float(L_esc.mean() / (sd * np.sqrt(T))),
                         O_over_sd_sqrtT=float(O_free.mean() / (sd * np.sqrt(T)))))
    return rows


def fractile(n=400_000, seed=1):
    """Asymmetric sides: the loss-minimizing split equalizes P(D_k > s_k)."""
    rng = np.random.default_rng(seed)
    D1 = rng.gamma(4.0, 25.0, n)       # mean 100, sd 50
    D2 = rng.gamma(25.0, 8.0, n)       # mean 200, sd 40
    B = 300.0
    best = None
    for s1 in np.linspace(40, 200, 321):
        s2 = B - s1
        _, L = outcomes(np.minimum(D1, s1), np.minimum(D2, s2), D1, D2, B)
        if best is None or L.mean() < best[1]:
            best = (s1, float(L.mean()), float((D1 > s1).mean()),
                    float((D2 > s2).mean()))
    _, L_even = outcomes(np.minimum(D1, B / 2), np.minimum(D2, B / 2), D1, D2, B)
    _, L_mean = outcomes(np.minimum(D1, 100.0), np.minimum(D2, 200.0), D1, D2, B)
    return dict(s1=best[0], L=best[1], p_stockout_1=best[2], p_stockout_2=best[3],
                L_even_split=float(L_even.mean()),
                L_split_by_mean=float(L_mean.mean()))


def main():
    out = {}
    rng = np.random.default_rng(7)
    bf = []
    for trial in range(12):
        m = 4
        B = int(rng.integers(2, 2 * m))
        ha, hc, gap, n = brute_force(m, B, independent(m, rng))
        bf.append(dict(m=m, B=B, policy_pairs=n, gap=gap,
                       hull_all=len(ha), hull_cap=len(hc)))
    out["independent"] = bf
    # THE HYPOTHESIS FAILS: dependent demands. Side 1's demand tells it side
    # 2's, so its best spend is not monotone in its own demand:
    #   D1=1 -> D2=4,  D1=2 -> D2=4,  D1=3 -> D2=0,   B=4.
    # Zero loss and zero overspend need S1 = (1, 1, 3) at d = (1, 2, 3),
    # which no cap can produce. (A first attempt at this control used
    # PERFECTLY correlated demands and showed gap 0 -- correctly: there the
    # even cap B/2 is optimal. A control that cannot fail is not a control.)
    m, B = 4, 4
    joint = np.zeros((m + 1, m + 1))
    joint[1, 4] = joint[2, 4] = joint[3, 0] = 1 / 3
    ha, hc, gap, n = brute_force(m, B, joint)
    out["correlated"] = dict(m=m, B=B, gap=gap, hull_all=ha, hull_cap=hc)
    out["sqrt_T"] = sqrt_T([5, 10, 15, 20, 30, 60, 120, 240])
    out["fractile"] = fractile()
    c = 2 * 0.25 * (2 / np.sqrt(np.pi)) * (np.sqrt(2) - 1)
    out["predicted_escrow_constant"] = float(c)
    out["predicted_free_constant"] = float(np.sqrt(2) / np.sqrt(2 * np.pi))
    Path(__file__).with_name("partition_lab.json").write_text(json.dumps(out, indent=1))
    print("brute force, independent demands (gap must be 0):")
    for r in bf:
        print("  m=%d B=%d pairs=%d gap=%.2e" % (r["m"], r["B"], r["policy_pairs"], r["gap"]))
    print("correlated control (gap should be > 0): %.4f" % out["correlated"]["gap"])
    print("sqrt-T:")
    for r in out["sqrt_T"]:
        print("  T=%3d  L_escrow/(sd sqrtT)=%.4f  O_free/(sd sqrtT)=%.4f"
              % (r["T"], r["L_over_sd_sqrtT"], r["O_over_sd_sqrtT"]))
    print("  predicted %.4f and %.4f" % (out["predicted_escrow_constant"],
                                        out["predicted_free_constant"]))
    print("fractile:", out["fractile"])


if __name__ == "__main__":
    sys.exit(main())
