"""Evaluate the preregistered decision rules of prereg/M3.md.

Reads a confirm.jsonl written by learned/run_m3.py and re-runs the planted
control on the evaluation seed. Refuses to score an incomplete or mixed run:
every preregistered configuration must have exactly the three training
seeds, one preregistration commit, one evaluation seed and one step count.

    python research/coordbench/analyze_m3.py RUNS_DIR/confirm.jsonl
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).parent / "learned"))
import analysis  # noqa: E402
import budget_game as bg  # noqa: E402
import run_m3  # noqa: E402

SEEDS = (100, 101, 102)
EVAL_SEED, STEPS = 10000, 3000

K0 = dict(method="dial", d=1, K=0)
D1 = dict(method="dial", d=1, K=1)
D2 = dict(method="dial", d=2, K=1)
DISC = dict(method="discrete", d=2, K=1, levels=5, gate=True)
ES = dict(method="es", d=2, K=1)
D1_FLAT = dict(method="dial", d=1, K=1, hetero=0.0)
D2_FLAT = dict(method="dial", d=2, K=1, hetero=0.0)


def key(cfg):
    return json.dumps(cfg, sort_keys=True)


def load(path):
    rows = [json.loads(line) for line in open(path)]
    by = {}
    for r in rows:
        k = (key(r["cfg"]), r["train_seed"])
        if k in by:
            raise SystemExit(f"duplicate model {k}")
        by[k] = r
    want = {(key(c), s) for c in run_m3.GRIDS["prereg"] for s in SEEDS}
    if set(by) != want:
        raise SystemExit(f"run is not the preregistered set: missing "
                         f"{sorted(want - set(by))}, extra {sorted(set(by) - want)}")
    for f, v in (("eval_seed", EVAL_SEED), ("steps", STEPS)):
        if {r[f] for r in rows} != {v}:
            raise SystemExit(f"{f} is not uniformly {v}")
    commits = {r["prereg"] for r in rows}
    if len(commits) != 1 or None in commits:
        raise SystemExit(f"preregistration commit not unique: {commits}")
    return by, commits.pop()


def main():
    by, commit = load(sys.argv[1])

    def vals(cfg, f):
        """The three per-seed values of f(row), in seed order."""
        return [f(by[(key(cfg), s)]) for s in SEEDS]

    def med(cfg, f):
        return statistics.median(vals(cfg, f))

    out = {"prereg": commit, "tests": {}}

    # ---- the control that voids the run if it fails ----------------------
    p = analysis.analyse(bg.Planted(), E=4000, seed=EVAL_SEED)
    planted = {"probe_r2": p["probe_r2"]["agg_in"], "lop_ratio": p["lop_ratio"],
               "interchange_slope": p["interchange"]["slope"]}
    planted["ok"] = bool(planted["probe_r2"] >= 0.99 and planted["lop_ratio"] <= 0.01
                         and 0.95 <= planted["interchange_slope"] <= 1.05)
    out["planted_control"] = planted

    # ---- descriptive table: all three values, always ---------------------
    table = {}
    for cfg in run_m3.GRIDS["prereg"]:
        table[key(cfg)] = {
            "gap_closed": vals(cfg, lambda r: r["gap_closed"]),
            "lop_ratio": vals(cfg, lambda r: r["lop_ratio"]),
            "tau_vs_lam_r2": vals(cfg, lambda r: r["tau_vs_lam_r2"]),
            "overspend": vals(cfg, lambda r: r["overspend"]),
            "probe_agg_in": vals(cfg, lambda r: r.get("probe_r2", {}).get("agg_in")),
            "interchange_slope": vals(cfg, lambda r: r.get("interchange", {}).get("slope")),
            "rate_bits_per_agent": vals(cfg, lambda r: r.get("rate_bits_per_agent")),
        }
    out["table"] = table

    def lop_test(cfg):
        """H3.1a for one configuration, judged on medians."""
        lop, lop0 = med(cfg, lambda r: r["lop_ratio"]), med(K0, lambda r: r["lop_ratio"])
        r2 = med(cfg, lambda r: r["tau_vs_lam_r2"])
        return {"lop_ratio": vals(cfg, lambda r: r["lop_ratio"]), "lop_median": lop,
                "lop_K0": vals(K0, lambda r: r["lop_ratio"]), "lop_K0_median": lop0,
                "tau_r2": vals(cfg, lambda r: r["tau_vs_lam_r2"]), "tau_r2_median": r2,
                "dispersion_holds": bool(lop <= 0.10 and lop < lop0),
                "holds": bool(lop <= 0.10 and lop < lop0 and r2 >= 0.70)}

    out["tests"]["H3.1a"] = lop_test(D2)

    pr = lambda name: (lambda r: r["probe_r2"][name])
    a, s, b = med(D2, pr("agg_in")), med(D2, pr("agg_in_shuffled")), med(D2, pr("agg_in_beyond_private"))
    out["tests"]["H3.1b"] = {
        "agg_in": vals(D2, pr("agg_in")), "shuffled": vals(D2, pr("agg_in_shuffled")),
        "beyond_private": vals(D2, pr("agg_in_beyond_private")),
        "private_facts": vals(D2, pr("private_facts")),
        "agg_in_mlp": vals(D2, pr("agg_in_mlp")),
        "medians": [a, s, b], "holds": bool(a >= 0.70 and s <= 0.05 and b >= 0.30)}

    it = lambda name: (lambda r: r["interchange"][name])
    slope, r2 = med(D2, it("slope")), med(D2, it("r2"))
    gap = med(D2, lambda r: abs(r["interchange"]["slope_poor"] - r["interchange"]["slope_rich"]))
    ratio = med(D2, lambda r: r["interchange"]["same_price_donor_abs_shift"]
                / r["interchange"]["random_donor_abs_shift"])
    out["tests"]["H3.1c"] = {
        "slope": vals(D2, it("slope")), "r2": vals(D2, it("r2")),
        "slope_poor": vals(D2, it("slope_poor")), "slope_rich": vals(D2, it("slope_rich")),
        "same_over_random_shift": vals(D2, lambda r: r["interchange"]["same_price_donor_abs_shift"]
                                       / r["interchange"]["random_donor_abs_shift"]),
        "medians": {"slope": slope, "r2": r2, "poor_rich_gap": gap, "shift_ratio": ratio},
        "parts": {"slope>=0.25": bool(slope >= 0.25), "r2>=0.50": bool(r2 >= 0.50),
                  "poor_rich_gap<=0.10": bool(gap <= 0.10), "shift_ratio<0.5": bool(ratio < 0.5)},
        "holds": bool(slope >= 0.25 and r2 >= 0.50 and gap <= 0.10 and ratio < 0.5),
        # reported, not a decision criterion (prereg)
        "linear_direction": {"probe": vals(D2, lambda r: r["causal"]["probe"]["slope"]),
                             "orthogonal": vals(D2, lambda r: r["causal"]["orthogonal"]["slope"])}}

    rhos, lens = [], []
    for sd in SEEDS:
        c = by[(key(D2), sd)]["curve"]
        lens.append(len(c))
        rho = spearmanr([x["probe_agg"] for x in c], [x["gap_closed"] for x in c]).statistic
        rhos.append(float(rho))            # nan (a constant series) counts as a failure
    out["tests"]["H3.2"] = {"spearman": rhos, "checkpoints": lens,
                            "holds": bool(sum(r >= 0.70 for r in rhos) >= 2)}

    own = vals(D2, pr("msg_out_to_autarky_price"))
    glob = vals(D2, pr("msg_out"))
    out["tests"]["NEG"] = {"msg_to_own_autarky_price": own, "msg_to_log_lam": glob,
                           "holds": bool(all(o > g for o, g in zip(own, glob)))}

    g = lambda r: r["gap_closed"]
    on, off = med(D2, g) - med(D1, g), med(D2_FLAT, g) - med(D1_FLAT, g)
    out["tests"]["P-DIM"] = {
        "hetero_on": {"d1": vals(D1, g), "d2": vals(D2, g), "median_margin": on},
        "hetero_off": {"d1": vals(D1_FLAT, g), "d2": vals(D2_FLAT, g), "median_margin": off},
        "paired_margins_on": [x - y for x, y in zip(vals(D2, g), vals(D1, g))],
        "paired_margins_off": [x - y for x, y in zip(vals(D2_FLAT, g), vals(D1_FLAT, g))],
        "holds": bool(on >= 0.05 and off < 0.05)}

    out["tests"]["H3.3"] = {"discrete": lop_test(DISC), "es": lop_test(ES),
                            "es_gap_closed": vals(ES, g), "discrete_gap_closed": vals(DISC, g)}
    out["tests"]["H3.3"]["holds"] = bool(out["tests"]["H3.3"]["discrete"]["dispersion_holds"]
                                         and out["tests"]["H3.3"]["es"]["dispersion_holds"])

    Path(sys.argv[1]).with_name("analysis_m3.json").write_text(json.dumps(out, indent=1))
    rnd = lambda o: (round(o, 3) if isinstance(o, float) else
                     [rnd(x) for x in o] if isinstance(o, list) else
                     {k: rnd(v) for k, v in o.items()} if isinstance(o, dict) else o)
    print("prereg:", commit)
    print("planted control:", rnd(planted), "" if planted["ok"] else "  ** RUN VOID **")
    print("\nper-configuration values (seeds 100, 101, 102)")
    for k, t in table.items():
        print(" ", k)
        for f, v in t.items():
            print("     %-20s %s" % (f, rnd(v)))
    for tag, res in out["tests"].items():
        print(f"\n{tag}: {'HOLDS' if res['holds'] else 'FAILS'}")
        print("  ", json.dumps(rnd(res)))


if __name__ == "__main__":
    main()
