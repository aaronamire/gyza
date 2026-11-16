"""Train and analyse a grid of signalers. One JSON line per trained model.

    python run_m3.py OUT.jsonl TRAIN_SEEDS EVAL_SEED STEPS [GRID]

Each line carries the full configuration, the BLAKE3 of the trained weights
and (for confirmatory runs) the preregistration commit, so a number can be
traced to the model that produced it.
"""
from __future__ import annotations

import io
import json
import multiprocessing as mp
import sys
import time
from pathlib import Path

import blake3
import torch

sys.path.insert(0, str(Path(__file__).parent))
import analysis
import budget_game as bg

GRIDS = {
    # dimension x rounds, differentiable channel
    "main": [dict(method="dial", d=d, K=K) for K in (1, 2) for d in (1, 2, 4)]
            + [dict(method="dial", d=1, K=0)],
    # three training approaches at one architecture
    "methods": [dict(method="dial", d=2, K=1),
                dict(method="discrete", d=2, K=1, levels=5, gate=True),
                dict(method="es", d=2, K=1)],
    # channel capacity
    "noise": [dict(method="dial", d=2, K=1, noise=s) for s in (0.03, 0.3, 1.0, 3.0)],
    # exactly the configurations of prereg/M3.md
    "prereg": [dict(method="dial", d=1, K=0),
               dict(method="dial", d=1, K=1), dict(method="dial", d=2, K=1),
               dict(method="dial", d=4, K=1), dict(method="dial", d=2, K=2),
               dict(method="discrete", d=2, K=1, levels=5, gate=True),
               dict(method="es", d=2, K=1),
               dict(method="dial", d=1, K=1, hetero=0.0),
               dict(method="dial", d=2, K=1, hetero=0.0)],
    # slope heterogeneity off: the prediction is that d=1 then suffices
    "hetero": [dict(method="dial", d=d, K=1, hetero=0.0) for d in (1, 2)],
}


def one(job):
    cfg, seed, eval_seed, steps, prereg = job
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    c = dict(cfg)
    method = c.pop("method")
    hetero = c.pop("hetero", 1.0)
    model = bg.Signalers(**c)
    curve = []

    def hook(step, m):
        a = analysis.analyse(m, E=1000, seed=7, hetero=hetero)
        curve.append(dict(step=step, reward=a["reward"], gap_closed=a["gap_closed"],
                          lop_ratio=a["lop_ratio"],
                          probe_agg=a.get("probe_r2", {}).get("agg_in")))

    t0 = time.time()
    if method == "es":
        bg.train_es(model, steps // 4, seed, hetero=hetero,
                    log_every=max(1, steps // 40), hook=hook)
    else:
        bg.train_dial(model, steps, seed, batch=128, hetero=hetero,
                      gate_cost=0.01 if c.get("gate") else 0.0,
                      log_every=max(1, steps // 10), hook=hook)
    buf = io.BytesIO()
    torch.save(model.state_dict(), buf)
    res = analysis.analyse(model, E=4000, seed=eval_seed, hetero=hetero,
                           mlp_probe=True)
    return dict(cfg=cfg, train_seed=seed, eval_seed=eval_seed, steps=steps,
                params=bg.n_params(model), weights_blake3=blake3.blake3(buf.getvalue()).hexdigest(),
                prereg=prereg, train_s=round(time.time() - t0, 1), curve=curve, **res)


def main():
    out, seeds, eval_seed, steps = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    grids = sys.argv[5].split(",") if len(sys.argv) > 5 else list(GRIDS)
    prereg = sys.argv[6] if len(sys.argv) > 6 else None
    a, b = (int(x) for x in seeds.split("-"))
    jobs = [(cfg, s, eval_seed, steps, prereg)
            for g in grids for cfg in GRIDS[g] for s in range(a, b + 1)]
    workers = int(sys.argv[7]) if len(sys.argv) > 7 else 4
    with mp.get_context("fork").Pool(workers) as pool, open(out, "a") as f:
        for r in pool.imap_unordered(one, jobs):
            r["grid"] = [g for g in grids if r["cfg"] in GRIDS[g]]
            f.write(json.dumps(r) + "\n")
            f.flush()
            print(r["cfg"], r["train_seed"], "gap_closed=%.3f lop=%.3f" %
                  (r["gap_closed"], r["lop_ratio"]), flush=True)


if __name__ == "__main__":
    main()
