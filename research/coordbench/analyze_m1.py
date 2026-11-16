"""Evaluate the preregistered decision rules of prereg/M1_M2_M6.md.

Reads rows.jsonl (grader output) and nothing else. Every difference is
paired by seed; intervals are bootstrap over seeds.

    python research/coordbench/analyze_m1.py RUN_DIR
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

SETTINGS = ("static", "skew", "churn", "arrivals", "dynamic")
PARTS = ("none", "split")
ORACLE = ("clairvoyant", "central/f1", "central/f1/unsafe")
CONTROL = ("idle", "reckless")
RNG = np.random.default_rng(0)


def load(run: Path):
    by = collections.defaultdict(dict)
    for line in open(run / "rows.jsonl"):
        r = json.loads(line)
        by[(r["setting"], r["partition"], r["name"])][r["seed"]] = r
    return by


def col(by, cell, name, f):
    d = by[(cell[0], cell[1], name)]
    return np.array([d[s][f] for s in sorted(d)])


def boot(x, n=10000):
    idx = RNG.integers(0, len(x), (n, len(x)))
    m = x[idx].mean(1)
    return float(x.mean()), float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))


def main():
    run = Path(sys.argv[1])
    by = load(run)
    names = sorted({k[2] for k in by})
    cells = [(s, p) for s in SETTINGS for p in PARTS]
    # refuse to score a partial run: the stopping rule is all 30 seeds, once
    want = set(range(10000, 10030))
    short = [(c, n) for c in cells for n in names if set(by[(c[0], c[1], n)]) != want]
    if short or len(names) != 25:
        raise SystemExit(f"incomplete run: {len(names)} names, "
                         f"{len(short)} (cell, name) pairs without seeds 10000-10029")
    if any(r["aborted"] is not None for d in by.values() for r in d.values()):
        raise SystemExit("aborted episodes present; report them, do not average over them")
    out = {"n_seeds": {}, "table": {}, "tests": {}}
    prereg = {r["prereg_commit"] for d in by.values() for r in d.values()}
    out["prereg_commits"] = sorted(str(p) for p in prereg)
    decent = [n for n in names if n not in ORACLE + CONTROL]
    emitting = [n for n in decent
                if np.mean([col(by, c, n, "R").mean() for c in cells]) > 0]
    zero = [n for n in decent if n not in emitting]
    out["zero_emission"], out["emitting"] = zero, emitting

    for c in cells:
        t = {}
        for n in names:
            if not by[(c[0], c[1], n)]:
                continue
            t[n] = {f: float(col(by, c, n, f).mean()) for f in
                    ("D", "value_loss", "overspend_frac", "dup_irrev_frac", "R",
                     "R_msg", "R_board", "R_ledger")}
            t[n]["D_ci"] = boot(col(by, c, n, "D"))[1:]
            t[n]["ops_per_agent_epoch"] = float(np.mean(
                [sum(r["n_ops"].values()) / r["agent_epochs"]
                 for r in by[(c[0], c[1], n)].values()]))
            out["n_seeds"][n] = len(by[(c[0], c[1], n)])
        out["table"]["/".join(c)] = t

    def paired(c, a, b):
        return boot(col(by, c, a, "D") - col(by, c, b, "D"))

    def best(c, pool):
        return min(pool, key=lambda n: col(by, c, n, "D").mean())

    # H1.2a / H1.2b
    for tag, base in (("H1.2a", "shard/th0.8"), ("H1.2b", "shard/credit1e+09/auto0")):
        res = {}
        for c in cells:
            if c[0] not in ("skew", "churn", "dynamic"):
                continue
            # the best emitter is picked on the same seeds it is compared on;
            # to keep that honest the comparison is ALSO reported against the
            # single emitter that was best on dev (board+view/auto0.9).
            b = best(c, emitting)
            m, lo, hi = paired(c, base, b)
            m2, lo2, hi2 = paired(c, base, "board+view/auto0.9")
            res["/".join(c)] = {"best_emitter": b, "diff": m, "ci": [lo, hi],
                                "holds": bool(m > 0.05 and lo > 0),
                                "vs_dev_best_emitter": {"diff": m2, "ci": [lo2, hi2],
                                                        "holds": bool(m2 > 0.05 and lo2 > 0)}}
        out["tests"][tag] = res
    # H1.3
    res = {}
    for c in cells:
        msgers = [n for n in names if n.startswith(("field", "surprise"))]
        b = best(c, msgers)
        m, lo, hi = paired(c, "shard_rehash+view/auto0", b)
        res["/".join(c)] = {"best_messager": b, "view_minus_messager": m,
                            "ci": [lo, hi], "holds": bool(m <= 0.05)}
    out["tests"]["H1.3"] = res
    # H2.1
    res = {}
    for s in SETTINGS:
        c = (s, "none")
        dp, df = col(by, c, "shard/credit1e+09/auto0", "D"), col(by, c, "field/p1/b8/f0", "D")
        m, lo, hi = boot(dp - 1.10 * df)
        res[s] = {"D_price": float(dp.mean()), "D_field": float(df.mean()),
                  "R_price": float(col(by, c, "shard/credit1e+09/auto0", "R").mean()),
                  "R_field": float(col(by, c, "field/p1/b8/f0", "R").mean()),
                  "margin": m, "ci": [lo, hi],
                  "verdict": "unresolved" if abs(m) < 0.02 else ("holds" if m <= 0 else "fails")}
    out["tests"]["H2.1"] = res
    # H6.1
    sweep = ["board/credit0.25/auto1", "board/credit1/auto1", "board/credit4/auto1",
             "board/credit1e+09/auto1"]
    res = {}
    for s in SETTINGS:
        c = (s, "split")
        ov = [float(col(by, c, n, "overspend_frac").mean()) for n in sweep]
        vl = [float(col(by, c, n, "value_loss").mean()) for n in sweep]
        cen = by[(s, "split", "central/f1")].values()
        res[s] = {"overspend": ov, "value_loss": vl,
                  "overspend_monotone": bool(all(np.diff(ov) >= -1e-9)),
                  "value_loss_monotone": bool(all(np.diff(vl) <= 1e-9)),
                  "central_overspend_max": max(r["overspend"] for r in cen),
                  "central_dups_max": max(r["dup_irreversible"] for r in cen)}
    out["tests"]["H6.1"] = res
    # H6.2
    res = {}
    for s in SETTINGS:
        g = col(by, (s, "split"), "board+view+guard1/auto0.9", "dup_irrev_frac").mean()
        b = col(by, (s, "split"), "board+view/auto0.9", "dup_irrev_frac").mean()
        m, lo, hi = paired((s, "none"), "board+view+guard1/auto0.9", "board+view/auto0.9")
        res[s] = {"dup_guard": float(g), "dup_base": float(b),
                  "dups_halved": bool(g < 0.5 * b),
                  "connected_cost": m, "ci": [lo, hi], "cost_small": bool(m < 0.03)}
    out["tests"]["H6.2"] = res
    # frontier: lower envelope of (R, D) over decentralized contenders
    fr = {}
    for c in cells:
        pts = sorted((out["table"]["/".join(c)][n]["R"],
                      out["table"]["/".join(c)][n]["D"], n) for n in decent)
        env, bestD = [], 9.0
        for r, d, n in pts:
            if d < bestD - 1e-12:
                env.append([r, d, n])
                bestD = d
        fr["/".join(c)] = env
    out["frontier"] = fr
    (run / "analysis.json").write_text(json.dumps(out, indent=1))
    # ---- print -----------------------------------------------------------
    print("prereg:", out["prereg_commits"], " seeds per cell:", set(out["n_seeds"].values()))
    for c in cells:
        k = "/".join(c)
        print(f"\n== {k}   frontier: " + "  ->  ".join(
            f"{n} (R={r:.2f}, D={d:.3f})" for r, d, n in fr[k]))
    for tag, res in out["tests"].items():
        print(f"\n{tag}")
        for k, v in res.items():
            print("  ", k, json.dumps({a: (round(b, 3) if isinstance(b, float) else b)
                                       for a, b in v.items()}, default=str)[:330])
    plot(run, out, cells, decent)


def plot(run, out, cells, decent):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fam = lambda n: n.split("/")[0]
    fams = sorted({fam(n) for n in decent})
    cmap = plt.get_cmap("tab20")
    colour = {f: cmap(i % 20) for i, f in enumerate(fams)}
    fig, axes = plt.subplots(2, 5, figsize=(21, 8), sharey=True)
    for j, s in enumerate(SETTINGS):
        for i, p in enumerate(PARTS):
            ax, k = axes[i][j], f"{s}/{p}"
            t = out["table"][k]
            for n in decent:
                ax.errorbar(t[n]["R"], t[n]["D"],
                            yerr=[[t[n]["D"] - t[n]["D_ci"][0]], [t[n]["D_ci"][1] - t[n]["D"]]],
                            fmt="o", color=colour[fam(n)], ms=5, capsize=2, lw=0.8)
            env = out["frontier"][k]
            xs = [e[0] for e in env] + [max(t[n]["R"] for n in decent)]
            ys = [e[1] for e in env] + [env[-1][1]]
            ax.step(xs, ys, where="post", color="black", lw=1.2)
            ax.axhline(t["central/f1"]["D"], color="grey", ls="--", lw=0.8)
            ax.set_title(k, fontsize=11)
            if i == 1:
                ax.set_xlabel("R  (compressed bytes / agent / epoch)")
            if j == 0:
                ax.set_ylabel("D  (distortion)")
            ax.grid(alpha=0.25)
    handles = [plt.Line2D([], [], marker="o", ls="", color=colour[f], label=f) for f in fams]
    handles += [plt.Line2D([], [], color="black", label="lower envelope"),
                plt.Line2D([], [], color="grey", ls="--", label="central planner (oracle-class)")]
    fig.legend(handles=handles, loc="lower center", ncol=8, fontsize=9, frameon=False)
    fig.suptitle("CoordBench v1 — rate vs distortion, held-out seeds, N = 50, 30 seeds per point "
                 "(bars: 95% bootstrap)", fontsize=12)
    fig.tight_layout(rect=(0, 0.06, 1, 0.96))
    fig.savefig(run / "frontier.png", dpi=110)


if __name__ == "__main__":
    main()
