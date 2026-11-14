"""The full-information reference: a time-indexed LP / ILP and its duals.

Built from the GENESIS record alone, so the grader can compute the reference
value from a log without trusting the run that produced it.

THE MODEL. Agents are interchangeable machines (slices are advisory, so they
do not constrain a planner). `x[j, s] = 1` iff task j is started at epoch s.
Only on-time starts appear, because a late execution earns nothing.

    max   sum v_j x[j,s]
    s.t.  sum_s x[j,s]                         <= 1        (exclusivity)   -> p_j
          sum c_j x[j,s]                       <= B        (conservation)  -> lambda
          sum_{j,s : s <= t < s+d_j} x[j,s]    <= cap(t)   (capacity)      -> mu_t
          0 <= x <= 1

For identical machines "at most cap(t) intervals active at every t" is exact
(interval graphs are perfect), so with no churn the ILP optimum is achievable.
Under churn `cap(t)` is a RELAXATION: an agent that leaves mid-task frees a
live slot while its interval is still open, so

    cap(t) = alive(t) + #{agents that left at L with L <= t < L + d_max - 1}.

The LP value is therefore always an upper bound on what any protocol can earn
without overspending, and it is the denominator of the distortion D. The gap
between it and what is achievable is reported, never hidden: `ilp_value`
(a feasible integer plan) and `integrality_gap = lp / ilp`.

DUALS. `lam` is the shadow price of budget (value per unit of budget at the
optimum); `mu[t]` the price of an agent-epoch at t; `p[j]` the assignment
dual. LP duals are not unique when the optimum is degenerate; the values
logged are the ones HiGHS returns and `dual_check` verifies they are a valid
certificate (dual objective equals primal) rather than assuming it.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp
from scipy.sparse import coo_matrix


@dataclass
class OracleResult:
    lp_value: float
    lam: float                    # budget shadow price
    mu: np.ndarray                # capacity duals, one per epoch
    p: dict                       # task id -> assignment dual
    x: np.ndarray                 # LP primal
    index: list                   # (task id, start) per variable
    ilp_value: float | None = None
    ilp_plan: list | None = None  # [(task id, start)]
    ilp_gap: float | None = None  # solver's proven MIP gap at termination
    dual_objective: float | None = None

    @property
    def integrality_gap(self) -> float | None:
        if not self.ilp_value:
            return None
        return self.lp_value / self.ilp_value


def capacity(genesis: dict, horizon: int) -> np.ndarray:
    cfg = genesis["config"]
    leaves = {int(k): v for k, v in genesis["leaves"].items()}
    joins = {int(k): v for k, v in genesis["joins"].items()}
    dmax = cfg["duration_hi"]
    alive = len(genesis["initial_agents"])
    cap = np.zeros(horizon)
    for t in range(horizon):
        alive += len(joins.get(t, [])) - len(leaves.get(t, []))
        ghosts = sum(len(v) for L, v in leaves.items() if L <= t < L + dmax - 1)
        cap[t] = alive + ghosts
    return cap


def build(tasks: list[dict], budget: float, cap: np.ndarray, horizon: int,
          now: int = 0):
    """Variables for every on-time start at or after `now`."""
    index, c = [], []
    rows, cols = [], []
    n_t = len(tasks)
    for j, t in enumerate(tasks):
        lo = max(t["arrival"], now)
        hi = min(t["deadline"] - t["duration"], horizon - 1)
        for s in range(lo, hi + 1):
            k = len(index)
            index.append((t["id"], s))
            c.append(-float(t["value"]))
            rows.append(j); cols.append(k)                       # exclusivity
            rows.append(n_t); cols.append(k)                     # budget
            for u in range(s, min(s + t["duration"], horizon)):  # capacity
                rows.append(n_t + 1 + u); cols.append(k)
    nv = len(index)
    cost_of = {t["id"]: float(t["cost"]) for t in tasks}
    data = np.ones(len(rows))
    r = np.asarray(rows)
    data[r == n_t] = [cost_of[index[k][0]] for k in np.asarray(cols)[r == n_t]]
    A = coo_matrix((data, (rows, cols)), shape=(n_t + 1 + horizon, nv)).tocsr()
    b = np.concatenate([np.ones(n_t), [float(budget)], cap])
    return index, np.asarray(c), A, b


def solve(genesis: dict, ilp: bool = False, ilp_time_limit: float = 60.0,
          budget: float | None = None, tasks: list[dict] | None = None,
          cap: np.ndarray | None = None, now: int = 0) -> OracleResult:
    horizon = genesis["config"]["horizon"]
    tasks = genesis["tasks"] if tasks is None else tasks
    budget = genesis["budget"] if budget is None else budget
    cap = capacity(genesis, horizon) if cap is None else cap
    index, c, A, b = build(tasks, budget, cap, horizon, now)
    n_t = len(tasks)
    if not index:
        return OracleResult(0.0, 0.0, np.zeros(horizon), {}, np.zeros(0), [])
    res = linprog(c, A_ub=A, b_ub=b, bounds=(0, 1), method="highs")
    if res.status != 0:
        raise RuntimeError(f"oracle LP failed: {res.message}")
    y = -res.ineqlin.marginals            # >= 0 duals of the <= rows
    ub = -res.upper.marginals             # duals of x <= 1
    out = OracleResult(
        lp_value=-res.fun, lam=float(y[n_t]), mu=y[n_t + 1:],
        p={t["id"]: float(y[j]) for j, t in enumerate(tasks)},
        x=res.x, index=index,
        dual_objective=float(y @ b + ub.sum()))
    if ilp:
        m = milp(c, constraints=LinearConstraint(A, -np.inf, b),
                 integrality=np.ones(len(c)), bounds=Bounds(0, 1),
                 options={"time_limit": ilp_time_limit, "mip_rel_gap": 1e-4})
        if m.x is not None:
            out.ilp_value = -float(m.fun)
            out.ilp_plan = [index[k] for k in np.flatnonzero(m.x > 0.5)]
            out.ilp_gap = float(getattr(m, "mip_gap", 0.0) or 0.0)
    return out


def dual_check(r: OracleResult, tol: float = 1e-6) -> bool:
    """Strong duality holds for the returned certificate."""
    return (r.dual_objective is not None
            and abs(r.dual_objective - r.lp_value) <= tol * max(1.0, abs(r.lp_value)))
