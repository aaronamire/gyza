"""NEXT_ROUTE Step 1: how much of a contender's loss is OWNERSHIP?

The reference LP (`coordbench/oracle.py`) pools all agents into one capacity
row per epoch: a planner may give any task to any agent. A contender with
static hash ownership cannot. This module solves the same problem with that
ownership imposed, from the genesis record alone, so that

    V_free  >=  V_owned  >=  V_owned_sliced

and every contender's distortion splits into

    ownership    (V_free  - V_owned) / V_free      what fixed ownership costs a planner
    budget split (V_owned - V_sliced) / V_free     what private slices cost on top
    coordination (V_owned - value)  / V_free       what the contender loses GIVEN ownership

THE RESTRICTION IS EXACT, NOT ASSUMED. It mirrors the world (`world.py`):
owner = rendezvous hash over the SORTED initial roster with n_keys = N (the
roster `shard` contenders use; `rehash` contenders move keys and are not
covered); an agent may start a task only while alive (`start_epoch` removes a
leaver before it acts at its leave epoch, so starts are at s < L); value is
credited at start iff start + duration <= deadline and a later departure does
not revoke it; one task at a time per agent (`busy_until`). Joiners own
nothing under the initial roster.

Per agent the capacity rows form an interval matrix (totally unimodular), so
without the budget row the LP is integral; with it, the LP is an upper bound
and the ILP is solved as well so the gap is visible, as in the free oracle.

    python research/coordbench/ownership.py RUN_DIR [RUN_DIR ...]
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp
from scipy.sparse import coo_matrix

from coordbench.config import make_config
from coordbench.contenders import owners
from coordbench.run import genesis


def owner_of(g: dict) -> dict:
    roster = tuple(sorted(g["initial_agents"]))
    own = owners(roster, g["config"]["n_agents"])
    return {t["id"]: roster[own[t["key"]]] for t in g["tasks"]}


def leave_epoch(g: dict) -> dict:
    out = {}
    for k, v in g["leaves"].items():
        for a in v:
            out[a] = int(k)
    return out


def solve_owned(g: dict, sliced: bool = False, ilp: bool = True) -> dict:
    H = g["config"]["horizon"]
    own, leave = owner_of(g), leave_epoch(g)
    agents = sorted(g["initial_agents"])
    ai = {a: i for i, a in enumerate(agents)}
    tasks = g["tasks"]
    index, c, rows, cols, data = [], [], [], [], []
    n_t, n_a = len(tasks), len(agents)
    # rows: [0, n_t) exclusivity; budget rows; then (agent, epoch) capacity
    n_b = n_a if sliced else 1
    cap0 = n_t + n_b
    for j, t in enumerate(tasks):
        a = own[t["id"]]
        lo = t["arrival"]
        hi = min(t["deadline"] - t["duration"], H - 1, leave.get(a, H) - 1)
        for s in range(lo, hi + 1):
            k = len(index)
            index.append((t["id"], s))
            c.append(-float(t["value"]))
            rows += [j, n_t + (ai[a] if sliced else 0)]
            cols += [k, k]
            data += [1.0, float(t["cost"])]
            for u in range(s, min(s + t["duration"], H)):
                rows.append(cap0 + ai[a] * H + u); cols.append(k); data.append(1.0)
    if not index:
        return {"lp": 0.0, "ilp": 0.0, "lam": 0.0}
    A = coo_matrix((data, (rows, cols)), shape=(cap0 + n_a * H, len(index))).tocsr()
    budget = ([float(g["initial_slices"][a]) for a in agents] if sliced
              else [float(g["budget"])])
    b = np.concatenate([np.ones(n_t), budget, np.ones(n_a * H)])
    c = np.asarray(c)
    res = linprog(c, A_ub=A, b_ub=b, bounds=(0, 1), method="highs")
    if res.status != 0:
        raise RuntimeError(res.message)
    y = -res.ineqlin.marginals
    out = {"lp": -res.fun, "lam": float(y[n_t]) if not sliced else None,
           "cap_dual_mass": float(y[cap0:].sum()),
           "cap_rows_binding": int((y[cap0:] > 1e-9).sum())}
    if ilp:
        m = milp(c, constraints=LinearConstraint(A, -np.inf, b),
                 integrality=np.ones(len(c)), bounds=Bounds(0, 1),
                 options={"time_limit": 60, "mip_rel_gap": 1e-4})
        out["ilp"] = -float(m.fun) if m.x is not None else None
    return out


def main():
    rows = []
    for d in sys.argv[1:]:
        rows += [json.loads(line) for line in open(Path(d) / "rows.jsonl")]
    refs = {}
    for r in rows:
        k = (r["setting"], r["partition"], r["n_agents"], r["seed"])
        if k not in refs:
            g = genesis(make_config(r["n_agents"], r["setting"], r["partition"],
                                    **r["overrides"]), r["seed"])
            # LP only: the owned ILP takes ~45 s an instance and sits <1% under
            # the LP (checked on a sample, reported in the journal)
            refs[k] = {"owned": solve_owned(g, ilp=False),
                       "sliced": solve_owned(g, sliced=True, ilp=False)}
    agg = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        ref = refs[(r["setting"], r["partition"], r["n_agents"], r["seed"])]
        vf, vo, vs = r["v_oracle"], ref["owned"]["lp"], ref["sliced"]["lp"]
        a = agg[(r["setting"], r["partition"], r["name"])]
        a["D"].append(r["D"])
        a["own"].append((vf - vo) / vf)
        a["split"].append((vo - vs) / vf)
        a["coord_owned"].append((vo - r["value"]) / vf)
        a["coord_sliced"].append((vs - r["value"]) / vf)
        a["spent_frac"].append(r["spent"] / r["budget"])
        a["value_loss"].append(r["value_loss"])
        a["cap_rows_binding"].append(ref["owned"]["cap_rows_binding"])
        a["lam_owned"].append(ref["owned"]["lam"])
        a["lam_free"].append(r["lam_star"])
    # THE CHECK THAT CAN FAIL: a contender bound by static ownership cannot
    # earn more than V_owned, nor a slice-bound one more than V_sliced. One
    # violation means the restriction does not describe the world.
    owned_bound = ("shard/", "shard+view/")      # NOT rot12 or rehash: they move keys
    sliced_bound = ("shard/th", "shard/local")
    viol = collections.Counter()
    for r in rows:
        ref = refs[(r["setting"], r["partition"], r["n_agents"], r["seed"])]
        if r["name"].startswith(owned_bound) and r["value"] > ref["owned"]["lp"] + 1e-6:
            viol[("owned", r["name"])] += 1
        if r["name"].startswith(sliced_bound) and r["value"] > ref["sliced"]["lp"] + 1e-6:
            viol[("sliced", r["name"])] += 1
    print("BOUND VIOLATIONS:", dict(viol) or "none")
    out = {"/".join(k): {f: float(np.nanmean(v)) for f, v in a.items()} | {"n": len(a["D"])}
           for k, a in sorted(agg.items())}
    Path(sys.argv[1], "ownership.json").write_text(json.dumps(out, indent=1))
    names = sorted({k[2] for k in agg})
    for part in ("none", "split"):
        print(f"\n=== partition={part}   columns: value_loss | ownership | +slices | "
              "coordination given ownership (global budget)")
        for s in ("static", "skew", "churn", "arrivals", "dynamic"):
            print(f"-- {s}")
            for n in names:
                v = out.get(f"{s}/{part}/{n}")
                if v:
                    print(f"   {n:26s} VL={v['value_loss']:.3f}  own={v['own']:.3f}  "
                          f"split={v['split']:.3f}  coord|own={v['coord_owned']:+.3f}  "
                          f"coord|sliced={v['coord_sliced']:+.3f}  spent/B={v['spent_frac']:.2f}")
    print("\nreference diagnostics (any contender's row; same per cell):")
    for s in ("static", "skew", "churn", "arrivals", "dynamic"):
        v = out[f"{s}/none/{names[0]}"]
        print(f"  {s:9s} lam_free={v['lam_free']:.3f} lam_owned={v['lam_owned']:.3f} "
              f"binding owner-capacity rows={v['cap_rows_binding']:.0f}")


if __name__ == "__main__":
    main()
