"""A convex shared-budget game for learned signalers (program milestone M3).

n agents each hold m private opportunities (value, cost). One budget B is
public. An agent may accept any of its own opportunities; total spend above B
is penalized, not refused. The full-information optimum is the fractional
knapsack: accept exactly the opportunities whose value density is at least
the budget's shadow price lambda*.

Agents exchange `d`-dimensional real messages for `K` rounds through a noisy
mean-aggregating channel, then act. NOTHING in the architecture, the inputs
or the loss mentions a price, a threshold or a dual: an agent sees its own
(log density, log cost) pairs and B/n, and is trained on task reward alone.
The shadow price is computed by the experimenter and used only AFTER
training, by `analysis.py`.

Why not train inside CoordBench itself: an episode there is ~1 s of SQLite
and Ed25519; a training run needs ~10^6 episodes. This game keeps the one
constraint M3 is about (a conserved, convex budget) and drops the rest.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import torch
import torch.nn as nn

KAPPA = 6.0      # overspend penalty per unit; exceeds every shadow price here
GRID_LO, GRID_HI, GRID_N = -3.0, 3.0, 121


@dataclass
class Batch:
    ell: torch.Tensor      # [E, n, m] log value density
    logc: torch.Tensor     # [E, n, m] log cost
    cost: torch.Tensor     # [E, n, m]
    value: torch.Tensor    # [E, n, m]
    B: torch.Tensor        # [E]
    share: torch.Tensor    # [E] log(B / n)
    lam: torch.Tensor      # [E] log shadow price (log lambda*)
    v_star: torch.Tensor   # [E] optimal value
    lam_loc: torch.Tensor  # [E, n] log AUTARKY price: own share B/n, own items
    rich: torch.Tensor     # [E, n] private richness
    size: torch.Tensor     # [E, n] private log size
    spread: torch.Tensor   # [E, n] private density spread


def _knapsack(ell, cost, value, B):
    """Fractional knapsack over the last dim. Returns (log lambda*, V*)."""
    o = torch.argsort(ell, dim=-1, descending=True)
    c, v, l = cost.gather(-1, o), value.gather(-1, o), ell.gather(-1, o)
    cum = c.cumsum(-1)
    full = cum <= B.unsqueeze(-1)
    k = full.sum(-1, keepdim=True).clamp(max=c.shape[-1] - 1)
    prev = torch.where(k > 0, cum.gather(-1, (k - 1).clamp(min=0)),
                       torch.zeros_like(B.unsqueeze(-1)))
    frac = ((B.unsqueeze(-1) - prev) / c.gather(-1, k)).clamp(0, 1)
    all_fit = full.all(-1, keepdim=True)
    v_star = (v * full).sum(-1, keepdim=True) + torch.where(
        all_fit, torch.zeros_like(frac), frac * v.gather(-1, k))
    lam = torch.where(all_fit, torch.full_like(frac, GRID_LO), l.gather(-1, k))
    return lam.squeeze(-1), v_star.squeeze(-1)


def generate(E: int, n: int, m: int, gen: torch.Generator,
             hetero: float = 1.0, solve: bool = True) -> Batch:
    """`hetero` scales the between-agent heterogeneity in SLOPE (spread and
    size). At 0 every agent has the same demand elasticity."""
    u = lambda *s: torch.rand(*s, generator=gen)
    z = lambda *s: torch.randn(*s, generator=gen)
    rho = (u(E, 1) - 0.5) * 1.6                       # episode richness
    rich = rho + 0.5 * z(E, n)                        # agent richness
    spread = 0.5 + hetero * (u(E, n) - 0.5) * 0.7     # in [0.15, 0.85]
    size = hetero * 0.6 * z(E, n)
    ell = rich.unsqueeze(-1) + spread.unsqueeze(-1) * z(E, n, m)
    cost = torch.exp(size).unsqueeze(-1) * (0.5 + u(E, n, m)) / m
    value = cost * torch.exp(ell)
    bfrac = 0.15 + 0.6 * u(E)
    B = bfrac * cost.sum((-1, -2))
    if not solve:
        # Training needs only a scale for the reward, not the optimum: the
        # learner is never shown lambda*, and here it is not even computed.
        nan = torch.full((E,), float("nan"))
        return Batch(ell, cost.log(), cost, value, B, (B / n).log(), nan,
                     value.sum((-1, -2)) * 0.5, nan.unsqueeze(-1).expand(E, n),
                     rich, size, spread)
    lam, v_star = _knapsack(ell.reshape(E, -1), cost.reshape(E, -1),
                            value.reshape(E, -1), B)
    lam_loc, _ = _knapsack(ell, cost, value, (B / n).unsqueeze(-1).expand(E, n))
    return Batch(ell, cost.log(), cost, value, B, (B / n).log(), lam, v_star,
                 lam_loc, rich, size, spread)


def mlp(i, h, o, depth=2):
    layers, d = [], i
    for _ in range(depth):
        layers += [nn.Linear(d, h), nn.Tanh()]
        d = h
    return nn.Sequential(*layers, nn.Linear(d, o))


class Signalers(nn.Module):
    """Parameter-shared agents. `K = 0` is the no-communication baseline."""

    def __init__(self, d: int = 2, K: int = 1, h: int = 32, noise: float = 0.1,
                 levels: int = 0, gate: bool = False):
        super().__init__()
        self.d, self.K, self.h, self.noise = d, K, h, noise
        self.levels, self.gate = levels, gate
        self.phi = mlp(2, h, h, 1)
        self.rho = mlp(h + 1, h, h, 1)
        self.msg = nn.ModuleList([mlp(h, h, d + (1 if gate else 0), 1) for _ in range(K)])
        self.upd = nn.ModuleList([mlp(h + d, h, h, 1) for _ in range(K)])
        self.act = mlp(h + 2, h, 1, 2)

    def embed(self, b: Batch) -> torch.Tensor:
        f = self.phi(torch.stack([b.ell, b.logc], -1)).mean(-2)
        s = b.share.view(-1, 1, 1).expand(-1, f.shape[1], 1)
        return self.rho(torch.cat([f, s], -1))

    def channel(self, raw: torch.Tensor, train: bool):
        """tanh-bounded, optionally quantized (straight-through) and gated,
        then additive Gaussian noise: a channel of finite capacity."""
        gate_p = None
        if self.gate:
            raw, g = raw[..., :-1], raw[..., -1:]
            gate_p = torch.sigmoid(g)
            hard = (gate_p > 0.5).float() if not train else torch.bernoulli(gate_p)
            gate = hard + gate_p - gate_p.detach()
        m = torch.tanh(raw)
        if self.levels:
            q = torch.round((m + 1) / 2 * (self.levels - 1)) / (self.levels - 1) * 2 - 1
            m = m + (q - m).detach()
        if self.gate:
            m = m * gate
        return m, gate_p

    def forward(self, b: Batch, train: bool = False, intervene=None,
                gen: torch.Generator | None = None):
        """Returns dict with hidden states, messages, aggregates. `intervene`
        is a function (round, aggregate) -> aggregate applied to what every
        agent RECEIVES."""
        h = self.embed(b)
        out = {"h0": h, "msgs": [], "aggs": [], "gates": []}
        n = h.shape[1]
        for k in range(self.K):
            m, gp = self.channel(self.msg[k](h), train)
            if self.noise > 0:
                m = m + self.noise * torch.randn(m.shape, generator=gen)
            agg = (m.sum(1, keepdim=True) - m) / (n - 1)
            if intervene is not None:
                agg = intervene(k, agg)
            h = self.upd[k](torch.cat([h, agg], -1))
            out["msgs"].append(m)
            out["aggs"].append(agg)
            out["gates"].append(gp)
        out["h"] = h
        return out

    def accept_logits(self, h: torch.Tensor, ell: torch.Tensor,
                      logc: torch.Tensor) -> torch.Tensor:
        hh = h.unsqueeze(-2).expand(*h.shape[:-1], ell.shape[-1], h.shape[-1])
        return self.act(torch.cat([hh, ell.unsqueeze(-1), logc.unsqueeze(-1)], -1)).squeeze(-1)

    def implied_price(self, h: torch.Tensor, logc: torch.Tensor) -> torch.Tensor:
        """The log density at which this agent's acceptance crosses 1/2,
        read off a grid by the area under the acceptance curve. For a step at
        tau the area above GRID_LO is GRID_HI - tau."""
        grid = torch.linspace(GRID_LO, GRID_HI, GRID_N)
        g = grid.view(*([1] * (h.dim() - 1)), -1).expand(*h.shape[:-1], GRID_N)
        c = logc.mean(-1, keepdim=True).expand_as(g)
        x = torch.sigmoid(self.accept_logits(h, g, c))
        return GRID_HI - x.mean(-1) * (GRID_HI - GRID_LO)


def reward(b: Batch, x: torch.Tensor):
    """Per-episode (reward / V*, value / V*, overspend / B)."""
    val = (b.value * x).sum((-1, -2))
    spend = (b.cost * x).sum((-1, -2))
    over = torch.relu(spend - b.B)
    return (val - KAPPA * over) / b.v_star, val / b.v_star, over / b.B


def n_params(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())


def train_dial(model: Signalers, steps: int, seed: int, n: int = 8, m: int = 12,
               batch: int = 256, lr: float = 2e-3, hetero: float = 1.0,
               gate_cost: float = 0.0, log_every: int = 0, hook=None):
    """Approach 1 (and 2 when the model is quantized/gated): gradients flow
    through the channel, as in DIAL. Loss is task reward only."""
    torch.manual_seed(seed)
    gen = torch.Generator().manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps)
    for step in range(steps):
        b = generate(batch, n, m, gen, hetero, solve=False)
        o = model(b, train=True, gen=gen)
        # temperature anneal: soft acceptance early, near-hard late
        temp = max(0.15, 1.0 - step / (0.7 * steps))
        x = torch.sigmoid(model.accept_logits(o["h"], b.ell, b.logc) / temp)
        r, _, _ = reward(b, x)
        loss = -r.mean()
        if model.gate and gate_cost > 0:
            loss = loss + gate_cost * sum(g.mean() for g in o["gates"])
        opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        if hook is not None and log_every and (step % log_every == 0 or step == steps - 1):
            hook(step, model)
    return model


def train_es(model: Signalers, iters: int, seed: int, n: int = 8, m: int = 12,
             pop: int = 64, sigma: float = 0.05, lr: float = 0.03,
             batch: int = 128, hetero: float = 1.0, log_every: int = 0, hook=None):
    """Approach 3: evolution strategies over the same architecture with HARD
    acceptance. No gradient passes through the channel or the action."""
    gen = torch.Generator().manual_seed(seed)
    theta = nn.utils.parameters_to_vector(model.parameters()).detach().clone()
    mom = torch.zeros_like(theta)
    v = torch.zeros_like(theta)

    @torch.no_grad()
    def fitness(vec, b):
        nn.utils.vector_to_parameters(vec, model.parameters())
        o = model(b, gen=gen)
        x = (model.accept_logits(o["h"], b.ell, b.logc) > 0).float()
        return reward(b, x)[0].mean()

    for it in range(iters):
        b = generate(batch, n, m, gen, hetero, solve=False)
        eps = torch.randn(pop // 2, theta.numel(), generator=gen)
        f = torch.stack([torch.stack([fitness(theta + sigma * e, b),
                                      fitness(theta - sigma * e, b)]) for e in eps])
        ranks = f.flatten().argsort().argsort().float().view_as(f)
        w = ranks / (ranks.numel() - 1) - 0.5
        grad = ((w[:, 0] - w[:, 1]).unsqueeze(-1) * eps).sum(0) / (pop * sigma)
        mom = 0.9 * mom + 0.1 * grad
        v = 0.999 * v + 0.001 * grad * grad
        mh, vh = mom / (1 - 0.9 ** (it + 1)), v / (1 - 0.999 ** (it + 1))
        theta = theta + lr * mh / (vh.sqrt() + 1e-8)
        if hook is not None and log_every and (it % log_every == 0 or it == iters - 1):
            nn.utils.vector_to_parameters(theta, model.parameters())
            hook(it, model)
    nn.utils.vector_to_parameters(theta, model.parameters())
    return model


class Planted(nn.Module):
    """POSITIVE CONTROL. Every agent broadcasts the true log shadow price
    (handed to it by the experimenter) and accepts strictly above the price
    it hears. Not learned, not a contender: it exists so that the probes, the
    law-of-one-price index and the intervention each have a case where the
    right answer is known in advance (R^2 = 1, dispersion = 0, slope = 1)."""
    d, K, noise, gate, levels = 1, 1, 0.0, False, 0
    SCALE = 3.0

    def forward(self, b: Batch, train=False, intervene=None, gen=None):
        m = (b.lam / self.SCALE).view(-1, 1, 1).expand(-1, b.ell.shape[1], 1)
        agg = m.clone()
        if intervene is not None:
            agg = intervene(0, agg)
        return {"h0": torch.zeros_like(m), "msgs": [m], "aggs": [agg],
                "gates": [None], "h": agg * self.SCALE}

    def accept_logits(self, h, ell, logc):
        return 200.0 * (ell - h - 1e-4)

    def implied_price(self, h, logc):
        return h.squeeze(-1)
