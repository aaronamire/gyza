"""Exclusivity with controllable complementarity (program milestone M4).

n agents, k items, each item usable by ONE agent. An agent picks one bundle:
nothing, one item, or a pair. A pair is worth the sum of its items plus
gamma x a private synergy, so gamma = 0 is additive (gross substitutes: item
prices support the optimum) and gamma > 0 makes items complements (they need
not). `unit=True` forbids pairs: the 1:1 assignment problem.

Collisions are MEASURED, NOT REFUSED, as in CoordBench: if several agents
claim an item, one (by a random priority unknown to them) gets it; every
other claim on it is a wasted execution costing `W_DUP`, and an agent that
misses any item of its bundle earns nothing.

Ground truth, computed by the experimenter and never shown to a learner:
  ILP   the best disjoint assignment, by enumerating all 11^4 joint choices
  LP    the configuration LP; its item duals are the candidate PRICES, and
        LP/ILP is the integrality gap. Walrasian item prices exist iff the
        gap is 1 (Bikhchandani & Mamer 1997).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import numpy as np
import torch
import torch.nn as nn
from scipy.optimize import linprog

N, K = 4, 4
W_DUP = 0.5
BUNDLES = [()] + [(j,) for j in range(K)] + list(itertools.combinations(range(K), 2))
NB = len(BUNDLES)
MEMB = torch.zeros(NB, K)
for _b, _items in enumerate(BUNDLES):
    for _j in _items:
        MEMB[_b, _j] = 1.0
SIZE = MEMB.sum(-1)
# joint-choice feasibility table: no item claimed twice
_grid = torch.cartesian_prod(*[torch.arange(NB)] * N)             # [NB^N, N]
_FEAS = (MEMB[_grid].sum(1) <= 1).all(-1)                          # [NB^N]


@dataclass
class Batch:
    v: torch.Tensor        # [E, N, K] single-item values
    syn: torch.Tensor      # [E, N, K, K] symmetric pair synergy (already x gamma)
    V: torch.Tensor        # [E, N, NB] bundle values (-inf where forbidden)
    prio: torch.Tensor     # [E, N] collision priority
    unit: bool


def generate(E, gen, gamma=0.0, unit=False) -> Batch:
    """gamma in [0, 1] is the COMPLEMENTARITY. Single items are worth
    (1 - gamma) of their value. Agents 0, 1, 2 each favour a different pair
    of items {0, 1, 2} -- the odd cycle on which item prices fail: any two
    of the three pairs overlap, so only one can be served, while the LP
    serves half of each. Agent 3 favours a random pair. Favoured pairs carry
    a synergy of about 3 * gamma. At gamma = 0 valuations are additive and
    the LP is integral; the integrality gap grows with gamma toward 1.5.
    (A first generator with random favoured pairs produced a gap above 1 in
    only ~10% of instances at any gamma: complementarity is not enough, the
    conflict graph has to contain an odd cycle.)"""
    q = torch.rand(E, 1, K, generator=gen)                 # common quality: contention
    v = (1.0 - gamma) * (q + torch.rand(E, N, K, generator=gen))
    s = torch.zeros(E, N, K, K)
    tri = [(0, 1), (1, 2), (0, 2)]
    for i, (j, k) in enumerate(tri):
        s[:, i, j, k] = 3.0 * gamma * (0.7 + 0.3 * torch.rand(E, generator=gen))
    pick = torch.randint(0, len(BUNDLES) - 1 - K, (E,), generator=gen)
    pairs = [bb for bb in BUNDLES if len(bb) == 2]
    for idx, (j, k) in enumerate(pairs):
        s[:, 3, j, k] = torch.where(pick == idx,
                                    3.0 * gamma * (0.7 + 0.3 * torch.rand(E, generator=gen)),
                                    torch.zeros(E))
    s = s + s.transpose(-1, -2)
    V = torch.zeros(E, N, NB)
    for b, items in enumerate(BUNDLES):
        if len(items) == 1:
            V[..., b] = v[..., items[0]]
        elif len(items) == 2:
            j, k = items
            V[..., b] = v[..., j] + v[..., k] + s[..., j, k]
            if unit:
                V[..., b] = float("-inf")
    prio = torch.rand(E, N, generator=gen)
    return Batch(v, s, V, prio, unit)


def welfare(b: Batch, acts: torch.Tensor):
    """acts [E, N] bundle indices -> (welfare [E], wasted claims [E])."""
    claims = MEMB[acts]                                            # [E, N, K]
    pr = b.prio.unsqueeze(-1) * claims + (claims - 1.0)            # -1 where no claim
    win = (pr == pr.max(1, keepdim=True).values) & (claims > 0)
    got = (win.sum(-1) == claims.sum(-1))
    val = b.V.gather(-1, acts.unsqueeze(-1)).squeeze(-1)
    val = torch.where(got & (acts > 0) & ~torch.isinf(val), val, torch.zeros_like(val))
    lost = (claims > 0).sum((-1, -2)) - win.sum((-1, -2))
    return val.sum(-1) - W_DUP * lost, lost


def ilp(b: Batch) -> torch.Tensor:
    tot = torch.zeros(b.V.shape[0], NB ** N)
    for i in range(N):
        tot = tot + b.V[:, i, _grid[:, i]]
    tot[:, ~_FEAS] = float("-inf")
    return tot.max(-1).values


def lp_prices(b: Batch):
    """Configuration LP per instance: (LP value, min item prices, interior
    item prices). Prices are the item duals. The dual optimum is a FACE, not
    a point: `pmin` minimizes the sum of prices over it (the canonical probe
    target); `pint` maximizes the least slack of the constraints the primal
    leaves unused, which puts it in the face's relative interior.

    The interior point matters. At a boundary price vector some agent is
    exactly indifferent between its own item and another's, price-taking
    then collides, and a first version of the control (midpoint of the
    min-sum and max-sum vertices, which share facets) lost 15% of the value
    in the plain 1:1 problem where prices are known to work. This is
    Bertsekas's epsilon in another form: a price signal has to carry slack."""
    E = b.V.shape[0]
    idx = [(i, bb) for i in range(N) for bb in range(1, NB)
           if not (b.unit and len(BUNDLES[bb]) == 2)]
    A = np.zeros((N + K, len(idx)))
    for c, (i, bb) in enumerate(idx):
        A[i, c] = 1
        for j in BUNDLES[bb]:
            A[N + j, c] = 1
    lp = np.zeros(E)
    pmin, pmax = np.zeros((E, K)), np.zeros((E, K))
    Vn = b.V.numpy()
    Ad = -A.T                                    # dual: u_i + sum p_j >= V_ib
    for e in range(E):
        c = np.array([Vn[e, i, bb] for i, bb in idx])
        r = linprog(-c, A_ub=A, b_ub=np.ones(N + K), bounds=(0, None), method="highs")
        lp[e] = -r.fun
        Aub = np.vstack([Ad, np.ones((1, N + K))])
        bub = np.concatenate([-c, [lp[e] + 1e-7]])
        d = linprog(np.concatenate([np.zeros(N), np.ones(K)]), A_ub=Aub, b_ub=bub,
                    bounds=(0, None), method="highs")
        pmin[e] = d.x[N:] if d.status == 0 else np.nan
        # Chebyshev-style interior point of the optimal dual face: maximize
        # the least slack over the constraints of bundles the primal does
        # NOT use (those it uses are tight on the whole face).
        unused = (r.x < 1e-9).astype(float)
        A2 = np.hstack([Aub, np.concatenate([unused, [0.0]])[:, None]])
        b2 = bub
        # ... and over "take nothing" for every agent the primal serves:
        # u_i >= t, so a served agent strictly prefers its bundle to none.
        served = [i for i in range(N)
                  if sum(r.x[cc] for cc, (ii, _) in enumerate(idx) if ii == i) > 0.5]
        for i in served:
            row = np.zeros(N + K + 1)
            row[i], row[-1] = -1.0, 1.0
            A2 = np.vstack([A2, row])
            b2 = np.concatenate([b2, [0.0]])
        obj = np.zeros(N + K + 1)
        obj[-1] = -1.0
        d2 = linprog(obj, A_ub=A2, b_ub=b2,
                     bounds=[(0, None)] * (N + K) + [(0, 1.0)], method="highs")
        pmax[e] = d2.x[N:N + K] if d2.status == 0 else np.nan
    return torch.tensor(lp, dtype=torch.float32), torch.tensor(pmin, dtype=torch.float32), \
        torch.tensor(pmax, dtype=torch.float32)


def mlp(i, h, o, depth=1):
    layers, d = [], i
    for _ in range(depth):
        layers += [nn.Linear(d, h), nn.Tanh()]
        d = h
    return nn.Sequential(*layers, nn.Linear(d, o))


class Bidders(nn.Module):
    """Parameter-shared agents exchanging one d-dim message PER ITEM per
    round, summed over the other agents. No price, bid or auction rule is
    built in: an agent sees its own values and what it hears."""

    def __init__(self, d=1, K_rounds=2, h=32, noise=0.05):
        super().__init__()
        self.d, self.R, self.h, self.noise = d, K_rounds, h, noise
        self.phi = mlp(4, h, h)
        self.msg = nn.ModuleList([mlp(h, h, d) for _ in range(K_rounds)])
        self.upd = nn.ModuleList([mlp(2 * h + d, h, h) for _ in range(K_rounds)])
        self.psi = mlp(h + 2, h, 1, 2)

    def features(self, b: Batch):
        best_syn = b.syn.max(-1).values
        mean_syn = b.syn.mean(-1)
        rel = b.v - b.v.mean(-1, keepdim=True)
        return torch.stack([b.v, rel, best_syn, mean_syn], -1)      # [E, N, K, 4]

    def forward(self, b: Batch, intervene=None, gen=None):
        z = self.phi(self.features(b))
        out = {"aggs": [], "msgs": []}
        for r in range(self.R):
            m = torch.tanh(self.msg[r](z))
            if self.noise > 0:
                m = m + self.noise * torch.randn(m.shape, generator=gen)
            agg = m.sum(1, keepdim=True) - m
            if intervene is not None:
                agg = intervene(r, agg)
            ctx = z.mean(2, keepdim=True).expand_as(z)
            z = self.upd[r](torch.cat([z, ctx, agg], -1))
            out["aggs"].append(agg)
            out["msgs"].append(m)
        zb = torch.einsum("bj,enjh->enbh", MEMB, z)                # sum of item states
        Vc = torch.where(torch.isinf(b.V), torch.zeros_like(b.V), b.V)
        feat = torch.cat([zb, Vc.unsqueeze(-1),
                          SIZE.view(1, 1, NB, 1).expand(*Vc.shape, 1)], -1)
        logits = self.psi(feat).squeeze(-1)
        out["logits"] = logits.masked_fill(torch.isinf(b.V), -1e9)
        out["z"] = z
        return out


def train(model: Bidders, steps: int, seed: int, gamma=0.0, unit=False,
          batch=256, lr=2e-3, ent0=0.05):
    """Exact all-action policy gradient: for each agent, the team reward of
    every one of its bundles against the others' SAMPLED choices. The channel
    is differentiable; the reward is the true discrete one."""
    torch.manual_seed(seed)
    gen = torch.Generator().manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps)
    for step in range(steps):
        b = generate(batch, gen, gamma, unit)
        o = model(b, gen=gen)
        logp = torch.log_softmax(o["logits"], -1)
        p = logp.exp()
        acts = torch.multinomial(p.reshape(-1, NB), 1, generator=gen).view(batch, N)
        with torch.no_grad():
            Q = torch.zeros(batch, N, NB)
            for i in range(N):
                for a in range(NB):
                    alt = acts.clone()
                    alt[:, i] = a
                    Q[:, i, a] = welfare(b, alt)[0]
            Q = torch.where(torch.isinf(b.V), torch.zeros_like(Q), Q)
            Q = Q - (p * Q).sum(-1, keepdim=True)
        ent = -(p * logp).sum(-1).mean()
        loss = -(p * Q).sum(-1).mean() - ent0 * (1 - step / steps) * ent
        opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
    return model


def price_taker_actions(b: Batch, prices: torch.Tensor) -> torch.Tensor:
    """THE DESIGNED PRICE-ONLY CONTENDER and the planted control: every agent
    is told one price per item and takes its best bundle at those prices."""
    cost = torch.einsum("bj,ej->eb", MEMB, prices).unsqueeze(1)
    return (b.V - cost).argmax(-1)
