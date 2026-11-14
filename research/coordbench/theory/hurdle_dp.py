"""Exact commit hurdle for an irreversible task under stale information.

State: belief `pi` that the task is still open (nobody else has executed it),
and `d` epochs to the deadline. Each epoch the agent may COMMIT (pay c, earn
v if the task was open, else pay the duplicate penalty w as well) or WAIT.
While it waits, others execute the task with hazard `h` per epoch, and with
probability `g` fresh information arrives, after which the agent knows the
truth and commits only if the task is open.

    W(pi, d) = max( pi*v - c - (1-pi)*w ,
                    g * pi*(1-h) * max(v-c, 0) + (1-g) * W(pi*(1-h), d-1) )
    W(pi, 0) = max( pi*v - c - (1-pi)*w , 0 )

The HURDLE is the least v at which committing now is optimal.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


def hurdle(age: int, d: int, h_obs: float, h_wait: float, g: float,
           c: float = 1.0, w: float = 1.0) -> float:
    pi0 = (1 - h_obs) ** age

    def commit_is_optimal(v: float) -> bool:
        @lru_cache(None)
        def W(k: int, dd: int) -> float:
            pi = pi0 * (1 - h_wait) ** k
            now = pi * v - c - (1 - pi) * w
            if dd == 0:
                return max(now, 0.0)
            wait = (g * pi * (1 - h_wait) * max(v - c, 0.0)
                    + (1 - g) * W(k + 1, dd - 1))
            return max(now, wait)
        now = pi0 * v - c - (1 - pi0) * w
        return now >= W(0, d) - 1e-12 and now >= 0

    lo, hi = c, 1e6
    if not commit_is_optimal(hi):
        return float("inf")
    for _ in range(80):
        mid = (lo + hi) / 2
        if commit_is_optimal(mid):
            hi = mid
        else:
            lo = mid
    return hi


def static_hurdle(age, h_obs, c=1.0, w=1.0):
    """No option to wait (d = 0): commit iff pi*v - c - (1-pi)*w >= 0."""
    pi = (1 - h_obs) ** age
    return (c + (1 - pi) * w) / pi


def main():
    out = {"static_check": [], "free_waiting": [], "by_age": [],
           "by_deadline": [], "by_info_rate": [], "by_penalty": []}
    worst = 0.0
    for age in (0, 1, 2, 4, 8):
        for w in (0.0, 1.0, 3.0):
            a = hurdle(age, 0, 0.05, 0.05, 0.3, w=w)
            b = static_hurdle(age, 0.05, w=w)
            worst = max(worst, abs(a - b) / b)
            out["static_check"].append([age, w, a, b])
    out["static_max_rel_err"] = worst
    # If waiting costs nothing (no hazard while waiting) and information can
    # arrive, committing before the deadline is NEVER optimal for a stale
    # belief: the hurdle is infinite. A closed form written before this DP
    # was run claimed a finite hurdle here; the DP refuted it.
    for age in (1, 4):
        for d in (1, 5):
            out["free_waiting"].append([age, d, hurdle(age, d, 0.05, 0.0, 0.2)])
    for age in range(0, 16):
        out["by_age"].append([age, hurdle(age, 10, 0.05, 0.05, 0.1)])
    for d in range(0, 16):
        out["by_deadline"].append([d, hurdle(4, d, 0.05, 0.05, 0.1)])
    for g in (0.0, 0.05, 0.1, 0.2, 0.4, 0.8):
        out["by_info_rate"].append([g, hurdle(4, 10, 0.05, 0.05, g)])
    for w in (0.0, 0.5, 1.0, 2.0, 5.0):
        out["by_penalty"].append([w, hurdle(4, 10, 0.05, 0.05, 0.1, w=w)])
    Path(__file__).with_name("hurdle_dp.json").write_text(json.dumps(out, indent=1))
    print("static hurdle vs DP at d=0, max relative error: %.2e" % worst)
    print("free waiting (h_wait=0, g>0, d>0):", out["free_waiting"])
    for k in ("by_age", "by_deadline", "by_info_rate", "by_penalty"):
        print(k, " ".join("%g:%.3f" % (x, y) for x, y in out[k]))


if __name__ == "__main__":
    main()
