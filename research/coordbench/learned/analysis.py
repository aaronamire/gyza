"""What a trained signaler's messages carry, and whether the agents use it.

Four readouts, each with a control whose answer is known:

  behaviour   IMPLIED PRICE tau_i: the log density at which agent i's
              acceptance crosses 1/2. Law of one price: within an episode the
              tau_i should coincide (dispersion -> 0) and equal log lambda*.
              Autarky gives dispersion ratio 1; the planted control gives 0.
  probe       ridge regression from a representation to log lambda*, scored
              on held-out episodes; with the SAME probe on shuffled
              representations (must be ~0) and on what an agent knows
              without communication (the baseline to beat).
  causal      shift what every agent RECEIVES along the probe direction by an
              amount the probe reads as +delta in log price; the implied
              price must move by ~delta and spending must fall. A shift of
              equal size orthogonal to the probe is the control.
  rate        an upper bound on the channel's capacity in bits per agent per
              episode, from the measured message power and the channel noise.
"""
from __future__ import annotations

import math

import numpy as np
import torch

import budget_game as bg


def ridge(X, y, Xt, yt, alpha=1e-2):
    mu, sd = X.mean(0), X.std(0) + 1e-8
    A, At = (X - mu) / sd, (Xt - mu) / sd
    A1 = np.hstack([A, np.ones((len(A), 1))])
    reg = alpha * len(A) * np.eye(A1.shape[1])
    reg[-1, -1] = 0
    w = np.linalg.solve(A1.T @ A1 + reg, A1.T @ y)
    pred = np.hstack([At, np.ones((len(At), 1))]) @ w
    r2 = 1 - ((yt - pred) ** 2).sum() / ((yt - yt.mean()) ** 2).sum()
    return float(r2), w[:-1] / sd      # weights in raw feature units


def resid(X, y, Xt, yt):
    """Residual of y after a linear fit on X (fit on train, applied to both)."""
    A = np.hstack([X, np.ones((len(X), 1))])
    w = np.linalg.lstsq(A, y, rcond=None)[0]
    return y - A @ w, yt - np.hstack([Xt, np.ones((len(Xt), 1))]) @ w


@torch.no_grad()
def analyse(model, n=8, m=12, E=4000, seed=1, hetero=1.0, mlp_probe=False):
    torch.manual_seed(seed)
    gen = torch.Generator().manual_seed(seed)
    b = bg.generate(E, n, m, gen, hetero)
    o = model(b, gen=gen)
    x = (model.accept_logits(o["h"], b.ell, b.logc) > 0).float()
    r, val, over = bg.reward(b, x)
    x_or = (b.ell > b.lam.view(-1, 1, 1)).float()
    r_or = bg.reward(b, x_or)[0]
    x_au = (b.ell > b.lam_loc.unsqueeze(-1)).float()
    r_au = bg.reward(b, x_au)[0]
    res = {
        "reward": r.mean().item(), "value": val.mean().item(),
        "overspend": over.mean().item(),
        "reward_oracle": r_or.mean().item(), "reward_autarky": r_au.mean().item(),
        # share of the autarky->oracle gap that the signalers close
        "gap_closed": ((r.mean() - r_au.mean()) / (r_or.mean() - r_au.mean())).item(),
    }
    # ---- behaviour: the law of one price --------------------------------
    tau = model.implied_price(o["h"], b.logc)                      # [E, n]
    lam = b.lam.view(-1, 1).expand_as(tau)
    live = (b.lam > bg.GRID_LO + 1e-6)                             # budget binds
    t, l, a = tau[live].numpy(), lam[live].numpy(), b.lam_loc[live].numpy()
    res["lop_dispersion"] = float(t.var(1).mean())
    res["autarky_dispersion"] = float(a.var(1).mean())
    res["lop_ratio"] = res["lop_dispersion"] / res["autarky_dispersion"]
    tf, lf = t.reshape(-1), l.reshape(-1)
    res["tau_vs_lam_r2"] = float(np.corrcoef(tf, lf)[0, 1] ** 2)
    res["tau_vs_lam_slope"] = float(np.polyfit(lf, tf, 1)[0])
    res["tau_rmse"] = float(np.sqrt(((tf - lf) ** 2).mean()))
    res["autarky_rmse"] = float(np.sqrt(((a.reshape(-1) - lf) ** 2).mean()))
    if hasattr(model, "act"):
        hi = model.implied_price(o["h"], b.logc + 1.0)
        res["cost_sensitivity"] = float((hi - tau).abs().mean())
    if getattr(model, "K", 0) == 0:
        return res
    # ---- probes ---------------------------------------------------------
    half = E // 2
    idx = np.arange(E)
    tr, te = idx[:half], idx[half:]

    def flat(tn, rows):
        return tn[rows].reshape(-1, tn.shape[-1]).numpy()

    y = b.lam.view(-1, 1).expand(E, n)
    ytr, yte = y[tr].reshape(-1).numpy(), y[te].reshape(-1).numpy()
    known = torch.cat([b.share.view(-1, 1, 1).expand(E, n, 1),
                       b.rich.unsqueeze(-1), b.size.unsqueeze(-1),
                       b.spread.unsqueeze(-1), b.lam_loc.unsqueeze(-1)], -1)
    reps = {"own_h0": o["h0"], "msg_out": o["msgs"][-1], "agg_in": o["aggs"][-1],
            "h_final": o["h"], "private_facts": known}
    probes = {}
    for k, v in reps.items():
        probes[k] = ridge(flat(v, tr), ytr, flat(v, te), yte)[0]
    # control: the same probe on aggregates shuffled across episodes
    perm = torch.randperm(E, generator=gen)
    probes["agg_in_shuffled"] = ridge(flat(o["aggs"][-1][perm], tr), ytr,
                                      flat(o["aggs"][-1][perm], te), yte)[0]
    # what the aggregate adds beyond everything the agent knew privately
    rtr, rte = resid(flat(known, tr), ytr, flat(known, te), yte)
    probes["agg_in_beyond_private"] = ridge(flat(o["aggs"][-1], tr), rtr,
                                            flat(o["aggs"][-1], te), rte)[0]
    # does one agent's outgoing message carry the GLOBAL price, or its own?
    yl_tr = b.lam_loc[tr].reshape(-1).numpy()
    yl_te = b.lam_loc[te].reshape(-1).numpy()
    probes["msg_out_to_autarky_price"] = ridge(flat(o["msgs"][-1], tr), yl_tr,
                                               flat(o["msgs"][-1], te), yl_te)[0]
    if mlp_probe:
        from sklearn.neural_network import MLPRegressor
        mp = MLPRegressor(hidden_layer_sizes=(32, 32), max_iter=300, random_state=0)
        mp.fit(flat(o["aggs"][-1], tr), ytr)
        probes["agg_in_mlp"] = float(mp.score(flat(o["aggs"][-1], te), yte))
    res["probe_r2"] = probes
    # ---- causal ---------------------------------------------------------
    _, w = ridge(flat(o["aggs"][-1], tr), ytr, flat(o["aggs"][-1], te), yte)
    wt = torch.tensor(w, dtype=torch.float32)
    u = wt / (wt @ wt)                       # probe reads +1 per unit of u
    last = model.K - 1
    causal = {}
    for name, direction in (("probe", u), ("orthogonal", _orth(u, gen))):
        if direction is None:
            continue
        rows = []
        for delta in (-0.5, -0.25, 0.25, 0.5):
            torch.manual_seed(seed)
            g2 = torch.Generator().manual_seed(seed + 1)
            base = model(b, gen=torch.Generator().manual_seed(seed + 1))
            sh = model(b, gen=g2, intervene=lambda k, agg: agg + delta * direction
                       if k == last else agg)
            t0 = model.implied_price(base["h"], b.logc)
            t1 = model.implied_price(sh["h"], b.logc)
            s0 = (b.cost * (model.accept_logits(base["h"], b.ell, b.logc) > 0)).sum((-1, -2))
            s1 = (b.cost * (model.accept_logits(sh["h"], b.ell, b.logc) > 0)).sum((-1, -2))
            rows.append((delta, float((t1 - t0).mean()), float((s1 / s0.clamp(min=1e-9)).mean() - 1)))
        d = np.array([r[0] for r in rows]); dt = np.array([r[1] for r in rows])
        causal[name] = {"slope": float((d @ dt) / (d @ d)), "rows": rows}
    res["causal"] = causal
    # ---- interchange: no linearity assumed ------------------------------
    # Every agent hears what the agents of ANOTHER episode said (all rounds).
    # If the messages carry the price and the agents use it, each implied
    # price moves by the difference between the donor's lambda* and its own.
    donor = torch.randperm(E, generator=torch.Generator().manual_seed(seed + 2))
    base = model(b, gen=torch.Generator().manual_seed(seed + 1))
    sw = model(b, gen=torch.Generator().manual_seed(seed + 1),
               intervene=lambda k, agg: base["aggs"][k][donor])
    dt = (model.implied_price(sw["h"], b.logc)
          - model.implied_price(base["h"], b.logc))
    dl = (b.lam[donor] - b.lam).view(-1, 1).expand_as(dt)
    ok = (b.lam > bg.GRID_LO + 1e-6) & (b.lam[donor] > bg.GRID_LO + 1e-6)
    x, yv = dl[ok].reshape(-1).numpy(), dt[ok].reshape(-1).numpy()
    inter = {"slope": float((x @ yv) / (x @ x)),
             "r2": float(np.corrcoef(x, yv)[0, 1] ** 2)}
    # the same, split by the receiving agent's own richness: a PRICE moves
    # everyone alike
    rich = b.rich[ok].reshape(-1).numpy()
    for tag, m in (("poor", rich < np.median(rich)), ("rich", rich >= np.median(rich))):
        inter[f"slope_{tag}"] = float((x[m] @ yv[m]) / (x[m] @ x[m]))
    # control: donors with nearly the same lambda* should move nothing
    order = torch.argsort(b.lam)
    near = torch.empty_like(order)
    near[order] = torch.roll(order, 1)
    sw2 = model(b, gen=torch.Generator().manual_seed(seed + 1),
                intervene=lambda k, agg: base["aggs"][k][near])
    dt2 = model.implied_price(sw2["h"], b.logc) - model.implied_price(base["h"], b.logc)
    inter["same_price_donor_abs_shift"] = float(dt2[ok].abs().mean())
    inter["random_donor_abs_shift"] = float(dt[ok].abs().mean())
    res["interchange"] = inter
    # ---- rate -----------------------------------------------------------
    if getattr(model, "noise", 0) > 0:
        bits = 0.0
        for msg in o["msgs"]:
            sig = msg.var(dim=(0, 1)).numpy()             # includes noise power
            snr = np.maximum(sig - model.noise ** 2, 1e-12) / model.noise ** 2
            bits += float(0.5 * np.log2(1 + snr).sum())
        res["rate_bits_per_agent"] = bits
    return res


def _orth(u, gen):
    if u.numel() < 2:
        return None
    v = torch.randn(u.shape, generator=gen)
    v = v - (v @ u) / (u @ u) * u
    return v / v.norm() * u.norm()
