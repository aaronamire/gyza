"""The contenders. Every one is assembled from the same three choices, so a
difference in outcome can be traced to the choice and not to the author's
effort on one of them:

  EXCLUSIVITY   shard   -- a task belongs to the agent its key hashes to
                           (rendezvous hash over the initial roster, or over
                           the delayed `alive_known` roster when `rehash`)
                board   -- claim on the replicated board, execute on success
  CONSERVATION  slice   -- spend only from one's own slice (escrow; zero
                           overspend by construction -- WORLD.md §4)
                credit  -- slice plus `credit` x an equal share of the
                           budget the agent believes is unspent. credit=0 is
                           escrow; large credit is an optimistic shared pool
                free    -- never check (negative control)
  SELECTION     theta   -- execute a task only if value/cost >= theta. A
                           number is a FIXED PRICE chosen offline; "auto" is
                           the knapsack shadow price each agent computes from
                           its own delayed view; "gossip" is a local price
                           averaged with neighbours' broadcast prices

plus two coordination add-ons:

  rebalance     view    -- demarcation transfers planned from the free
                           delayed ledger view (no messages)
                field   -- neighbour diffusion driven by broadcast
                           (surplus, price) signals, every `period` epochs,
                           quantized to `bits`; `surprise` > 0 sends a
                           component only when it moved more than that
                           fraction of scale since it was last sent

ISOLATION. One policy object per agent; all cross-agent information arrives
in the Observation. The module-level caches below memoize PURE functions of
an observation's shared tuples (the same tuple object is handed to every
agent on a side), so they change speed and nothing else. `Central` and
`Clairvoyant` are oracle-class: they deliberately break isolation and are
labelled as such in every table.
"""
from __future__ import annotations

import numpy as np

from coordbench.types import (Claim, Decision, Execute, Release, Send,
                              Transfer)

# --- pure-function caches ---------------------------------------------------

_ARR: dict = {}
_OWN: dict = {}
_LAM: dict = {}


def arrays(tasks) -> dict:
    hit = _ARR.get(id(tasks))
    if hit is not None and hit[0] is tasks:
        return hit[1]
    n = len(tasks)
    A = {
        "ids": [tv.task.id for tv in tasks],
        "cost": np.fromiter((tv.task.cost for tv in tasks), float, n),
        "value": np.fromiter((tv.task.value for tv in tasks), float, n),
        "dur": np.fromiter((tv.task.duration for tv in tasks), int, n),
        "deadline": np.fromiter((tv.task.deadline for tv in tasks), int, n),
        "key": np.fromiter((tv.task.key for tv in tasks), int, n),
        "done": np.fromiter((tv.done for tv in tasks), bool, n),
        "claimed": np.fromiter((tv.claimed_by is not None for tv in tasks), bool, n),
        "irr": np.fromiter((tv.task.irreversible for tv in tasks), bool, n),
    }
    A["dens"] = A["value"] / A["cost"]
    A["latest"] = A["deadline"] - A["dur"]
    A["pos"] = {t: i for i, t in enumerate(A["ids"])}
    if len(_ARR) > 32:
        _ARR.clear()
    _ARR[id(tasks)] = (tasks, A)
    return A


def aid(a: str) -> int:
    return int(a[1:]) + (100_000 if a[0] == "j" else 0)


def _mix(x: np.ndarray) -> np.ndarray:
    with np.errstate(over="ignore"):
        x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        return x ^ (x >> np.uint64(31))


def owners(roster: tuple, n_keys: int, rank: int = 0) -> np.ndarray:
    """Rendezvous hash: owner index (into `roster`) of every key. Only the
    keys of a departed agent move when the roster changes. `rank` r gives the
    r-th preferred owner (mod roster size), for rotating ownership."""
    if rank:
        full = _OWN.get((roster, n_keys, "rank"))
        if full is None:
            owners(roster, n_keys)
            full = _OWN[(roster, n_keys, "rank")]
        return full[:, rank % len(roster)]
    hit = _OWN.get((roster, n_keys))
    if hit is not None:
        return hit
    ids = np.array([aid(a) for a in roster], dtype=np.uint64)
    keys = np.arange(n_keys, dtype=np.uint64)
    with np.errstate(over="ignore"):
        h = _mix(keys[:, None] * np.uint64(0x9E3779B97F4A7C15)
                 + ids[None, :] * np.uint64(0xD6E8FEB86659FD93))
    full = np.argsort(-h.astype(np.float64), axis=1, kind="stable")
    out = full[:, 0]
    if len(_OWN) > 64:
        _OWN.clear()
    _OWN[(roster, n_keys)] = out
    _OWN[(roster, n_keys, "rank")] = full
    return out


def view_price(obs, floor: float = 0.0) -> float:
    """The knapsack shadow price of the budget, from one agent's delayed view:
    the value density of the marginal task when the tasks still worth doing
    are bought best-first with the budget believed unspent."""
    k = (id(obs.tasks), obs.spent_known, obs.epoch)
    hit = _LAM.get(k)
    if hit is None:
        A = arrays(obs.tasks)
        m = ~A["done"] & (obs.epoch + A["dur"] <= A["deadline"])
        rem = obs.budget_total - obs.spent_known
        if rem <= 0:
            hit = float("inf")
        elif not m.any():
            hit = 0.0
        else:
            d, c = A["dens"][m], A["cost"][m]
            o = np.argsort(-d)
            cum = np.cumsum(c[o])
            j = int(np.searchsorted(cum, rem, side="right"))
            hit = 0.0 if j >= len(o) else float(d[o][j])
        if len(_LAM) > 256:
            _LAM.clear()
        _LAM[k] = hit
    return max(floor, hit)


def plan(A, cand_idx, t0: int, budget: float) -> tuple[list[int], float]:
    """One agent's serial schedule: insert tasks best-density-first, keeping
    the set only if it still fits the budget and every member can start by
    its latest start when run earliest-deadline-first from `t0`."""
    chosen: list[int] = []
    cost = 0.0
    lat, dur, cst, den = A["latest"], A["dur"], A["cost"], A["dens"]
    for i in sorted(cand_idx, key=lambda i: (-den[i], i)):
        if cost + cst[i] > budget:
            continue
        trial = sorted(chosen + [i], key=lambda j: (lat[j], j))
        t = t0
        for j in trial:
            if t > lat[j]:
                break
            t += dur[j]
        else:
            chosen, cost = trial, cost + cst[i]
    return chosen, cost


_NEED: dict = {}


def need_table(obs, A, ros: tuple, n_keys: int, theta: float,
               rank: int = 0) -> np.ndarray:
    """Cost of the worthwhile work each owner could still finish, from the
    shared delayed view (pure; identical for every agent holding that view)."""
    k = (id(obs.tasks), obs.epoch, ros, round(theta, 3), rank)
    hit = _NEED.get(k)
    if hit is None:
        own = owners(ros, n_keys, rank)[A["key"]]
        ok = ~A["done"] & (A["dens"] >= theta) & (obs.epoch + A["dur"] <= A["deadline"])
        hit = np.zeros(len(ros))
        for o in np.unique(own[ok]):
            hit[o] = plan(A, np.flatnonzero(ok & (own == o)).tolist(),
                          obs.epoch, float("inf"))[1]
        if len(_NEED) > 64:
            _NEED.clear()
        _NEED[k] = hit
    return hit


def _q(x: float, scale: float, bits: int) -> int:
    """Quantize x in [-scale, scale] to a signed integer of `bits` bits."""
    top = (1 << (bits - 1)) - 1
    return int(max(-top, min(top, round(x / scale * top))))


def _dq(q: int, scale: float, bits: int) -> float:
    return q / ((1 << (bits - 1)) - 1) * scale


# --- the composable policy --------------------------------------------------

class Policy:
    def __init__(self, agent, public, rng, *, excl="board", spend="slice",
                 credit=0.0, theta=1.0, theta_floor=0.0, order="edf",
                 rehash=False, rebalance=None, period=1, bits=8,
                 surprise=0.0, spread=1.0, min_xfer=10, rotate=0, guard=0):
        self.me, self.pub, self.rng = agent, public, rng
        self.excl, self.spend, self.credit = excl, spend, credit
        self.theta, self.theta_floor, self.order = theta, theta_floor, order
        self.rehash, self.rebalance = rehash, rebalance
        self.period, self.bits, self.surprise = period, bits, surprise
        self.spread, self.min_xfer, self.rotate = spread, min_xfer, rotate
        self.guard = guard                  # heartbeat period; 0 = off
        self.heard: dict[str, int] = {}
        self.executed: set[str] = set()
        self.won: list[str] = []
        self.pending_claim = False
        self.own_spends: list[tuple[int, int]] = []
        self.key_since: dict[int, int] = {}
        self.roster0 = tuple(sorted(public.agent_ids_initial))
        self.price = float(theta) if isinstance(theta, (int, float)) else 1.0
        self.nb: dict[str, list] = {}       # neighbour -> [surplus, price, epoch]
        self.last_sent: list | None = None
        self.cost_scale = 100.0 * 8         # signal scale: a slice-sized quantity
        self.unreachable: dict[str, int] = {}
        self._need = 0.0

    # -- shared pieces ------------------------------------------------------

    def _theta(self, obs) -> float:
        if self.theta == "auto":
            return view_price(obs, self.theta_floor)
        if self.theta == "local":
            # No shared price: the agent's own knapsack over its own slice.
            return self.theta_floor
        if self.theta == "gossip":
            return max(self.theta_floor, self.price)
        return float(self.theta)

    def _budget_left(self, obs) -> float:
        unseen = sum(c for e, c in self.own_spends if e >= obs.as_of)
        return max(0.0, obs.budget_total - obs.spent_known - unseen)

    def _limit(self, obs) -> float:
        """The most this agent lets itself spend on one task now."""
        if self.spend == "free":
            return float("inf")
        if self.spend == "slice":
            return float(obs.own_slice)
        share = self._budget_left(obs) / max(1, len(obs.alive_known))
        return obs.own_slice + self.credit * share

    def _mine(self, obs, A) -> np.ndarray:
        roster = obs.alive_known if self.rehash else self.roster0
        if self.me not in roster:
            return np.zeros(len(A["ids"]), bool)
        if self.rotate:
            # Ownership of every key passes to its next-preferred owner every
            # `rotate` epochs. A new owner waits out the observation delay
            # before acting, so that it can see what the last owner finished.
            w, into = divmod(obs.epoch, self.rotate)
            if w and into <= self.pub.obs_delay:
                return np.zeros(len(A["ids"]), bool)
            own = owners(roster, self.pub.n_keys, w)
            return own[A["key"]] == roster.index(self.me)
        own = owners(roster, self.pub.n_keys)
        mine = own[A["key"]] == roster.index(self.me)
        if self.rehash:
            # A key that moved to me may already have been executed by its
            # previous owner, which I cannot see for `obs_delay` epochs.
            now = set(np.flatnonzero(own == roster.index(self.me)).tolist())
            for k in now:
                self.key_since.setdefault(k, 0 if obs.epoch <= self.pub.obs_delay
                                          else obs.epoch)
            for k in list(self.key_since):
                if k not in now:
                    del self.key_since[k]
            ripe = np.array([obs.epoch - self.key_since.get(int(k), obs.epoch)
                             > self.pub.obs_delay or self.key_since.get(int(k)) == 0
                             for k in A["key"]], bool)
            mine &= ripe
        return mine

    def _not_mine_done(self, A) -> np.ndarray:
        m = np.ones(len(A["ids"]), bool)
        for t in self.executed:
            i = A["pos"].get(t)
            if i is not None:
                m[i] = False
        return m

    def _owner_silent(self, obs, A) -> np.ndarray:
        """THE OWNERSHIP GUARD (theory/partition_bound.md, Proposition 4).

        Every agent broadcasts a one-byte heartbeat every `guard` epochs. An
        agent that is alive in the view but has not been heard from is on the
        far side of a partition, where this replica's claims cannot be seen.
        An IRREVERSIBLE task whose hash-owner is silent is left to that
        owner's side. Connected, nobody is silent and the guard costs
        nothing but the heartbeats."""
        e = obs.epoch
        for m in obs.inbox:
            if m.payload == "h":
                self.heard[m.sender] = m.sent_epoch
        roster = obs.alive_known
        if e <= self.guard + 1 or self.me not in roster:
            return np.zeros(len(A["ids"]), bool)
        silent = np.array([a != self.me and
                           e - self.heard.get(a, -10**6) > self.guard + 1
                           for a in roster])
        if not silent.any():
            return np.zeros(len(A["ids"]), bool)
        return A["irr"] & silent[owners(roster, self.pub.n_keys)[A["key"]]]

    def _pick(self, A, cand: np.ndarray, k: int = 1) -> int | None:
        idx = np.flatnonzero(cand)
        if not len(idx):
            return None
        key = A["latest"][idx] if self.order == "edf" else -A["dens"][idx]
        o = idx[np.lexsort((idx, key))]
        return int(o[int(self.rng.integers(min(len(o), max(1, k))))])

    # -- the decision -------------------------------------------------------

    def act(self, obs) -> Decision:
        e = obs.epoch
        A = arrays(obs.tasks)
        acts: list = []
        for fb in obs.feedback:
            a = fb.action
            if a["type"] == "claim":
                self.pending_claim = False
                if fb.ok:
                    self.won.append(a["task_id"])
            elif a["type"] == "transfer" and not fb.ok and fb.reason == "unreachable":
                self.unreachable[a["to"]] = e
        self._read_field(obs)
        theta = self._theta(obs)
        limit = self._limit(obs)
        free_now = e >= obs.busy_until
        worth = (~A["done"] & (A["dens"] >= theta) & self._not_mine_done(A))
        if self.guard:
            worth &= ~self._owner_silent(obs, A)
            if e % self.guard == 0:
                acts.append(Send("h"))

        did_execute = False
        if self.excl == "shard":
            mine = self._mine(obs, A) & worth & (e + A["dur"] <= A["deadline"])
            cand = np.flatnonzero(mine).tolist()
            t0 = max(e, obs.busy_until)
            if free_now and cand:
                todo, _ = plan(A, cand, t0, limit)
                if todo:
                    i = todo[0]
                    acts.append(Execute(A["ids"][i]))
                    self._spent(e, A, i)
                    did_execute = True
                    cand.remove(i)
                    t0 = e + int(A["dur"][i])
            self._need = plan(A, cand, t0, float("inf"))[1]
            need_mask = mine
        else:
            need_mask = worth & ~A["claimed"] & (e + 1 + A["dur"] <= A["deadline"])
            if free_now and self.won:
                tid = self.won.pop(0)
                i = A["pos"].get(tid)
                if (i is not None and tid not in self.executed
                        and (worth[i] or not self.guard)
                        and A["cost"][i] <= limit
                        and e + A["dur"][i] <= A["deadline"][i]):
                    acts.append(Execute(tid))
                    self._spent(e, A, i)
                    did_execute = True
                else:
                    acts.append(Release(tid))
            ex = acts[-1] if did_execute else None
            busy_until = (e + int(A["dur"][A["pos"][ex.task_id]])
                          if ex is not None else obs.busy_until)
            if (not self.won and not self.pending_claim and e + 1 >= busy_until):
                lim = limit - (A["cost"][A["pos"][ex.task_id]]
                               if ex is not None else 0.0)
                k = int(round(self.spread * len(obs.alive_known)))
                i = self._pick(A, need_mask & (A["cost"] <= lim), k)
                if i is not None:
                    acts.append(Claim(A["ids"][i]))
                    self.pending_claim = True

        ex = next((a for a in acts if isinstance(a, Execute)), None)
        slice_now = obs.own_slice - (A["cost"][A["pos"][ex.task_id]]
                                     if ex is not None else 0.0)
        if self.rebalance == "view":
            acts += self._rebalance_view(obs, A, worth, slice_now)
        elif self.rebalance == "field":
            acts += self._field(obs, A, need_mask, slice_now)
        return Decision(tuple(acts))

    def _spent(self, e, A, i) -> None:
        self.executed.add(A["ids"][i])
        self.own_spends.append((e, int(A["cost"][i])))

    # -- demarcation from the free delayed view ------------------------------

    def _targets(self, obs, A, worth) -> tuple[list[str], np.ndarray, np.ndarray]:
        """Everyone computes the same target allocation from the same view."""
        roster = [a for a in obs.alive_known
                  if obs.epoch - self.unreachable.get(a, -99) > 6]
        s = np.array([obs.slices_known.get(a, 0) for a in roster], float)
        total = max(0.0, s.sum())
        feas = worth & (obs.epoch + A["dur"] <= A["deadline"])
        if self.excl == "shard":
            ros = obs.alive_known if self.rehash else self.roster0
            need_all = need_table(obs, A, ros, self.pub.n_keys, self._theta(obs),
                                  obs.epoch // self.rotate if self.rotate else 0)
            need = np.array([need_all[ros.index(a)] if a in ros else 0.0
                             for a in roster])
            if need.sum() <= 0:
                return roster, s, s
            tgt = np.minimum(need, need * total / need.sum())
            tgt += (total - tgt.sum()) / len(roster)
        else:
            # Board: any agent can take any task, so only FRAGMENTATION
            # matters. Keep slices equal while an equal share buys a task;
            # below that, consolidate into as few holders as can each buy one.
            chunk = float(A["cost"][feas].max()) if feas.any() else 0.0
            if chunk <= 0:
                return roster, s, s
            m = int(min(len(roster), max(1, total // chunk)))
            order = np.lexsort((np.arange(len(roster)), -s))
            tgt = np.zeros(len(roster))
            tgt[order[:m]] = total / m
        return roster, s, tgt

    def _rebalance_view(self, obs, A, worth, slice_now) -> list:
        d = self.pub.obs_delay + 1
        if obs.epoch < d or obs.epoch % d or slice_now <= 0:
            return []
        roster, s, tgt = self._targets(obs, A, worth)
        if self.me not in roster:
            return []
        diff = s - tgt
        give = [(roster[i], diff[i]) for i in range(len(roster)) if diff[i] >= self.min_xfer]
        take = [(roster[i], -diff[i]) for i in range(len(roster)) if -diff[i] >= self.min_xfer]
        out, budget = [], slice_now
        gi = ti = 0
        g_left = give[0][1] if give else 0.0
        t_left = take[0][1] if take else 0.0
        while gi < len(give) and ti < len(take):
            amt = min(g_left, t_left)
            if give[gi][0] == self.me and amt >= self.min_xfer:
                a = int(min(amt, budget))
                if a >= self.min_xfer:
                    out.append(Transfer(take[ti][0], a))
                    budget -= a
            g_left -= amt
            t_left -= amt
            if g_left < 1e-9:
                gi += 1
                g_left = give[gi][1] if gi < len(give) else 0.0
            if t_left < 1e-9:
                ti += 1
                t_left = take[ti][1] if ti < len(take) else 0.0
        return out

    # -- the field: broadcast (surplus, price), diffuse along the graph ------

    def _read_field(self, obs) -> None:
        if self.rebalance != "field":
            return
        for m in obs.inbox:
            try:
                parts = m.payload.split(".")
                cur = self.nb.setdefault(m.sender, [0.0, None, -1])
                for p in parts:
                    if p[0] == "s":
                        cur[0] = _dq(int(p[1:]), self.cost_scale, self.bits)
                    elif p[0] == "p":
                        cur[1] = _dq(int(p[1:]), 4.0, self.bits)
                cur[2] = m.sent_epoch
            except (ValueError, IndexError):
                continue

    def _field(self, obs, A, need_mask, slice_now) -> list:
        e = obs.epoch
        need = self._need if self.excl == "shard" else (
            float(A["cost"][need_mask].max()) if need_mask.any() else 0.0)
        surplus = slice_now - need
        # local price: what my own slice can buy of my own worthwhile work
        if self.theta == "gossip":
            local = view_price(obs)
            seen = [v[1] for v in self.nb.values()
                    if v[1] is not None and e - v[2] <= 4 * self.period]
            self.price = (local + sum(seen)) / (1 + len(seen)) if np.isfinite(local) \
                else (sum(seen) / len(seen) if seen else self.price)
        out: list = []
        if e % self.period == 0:
            cur = [_q(surplus, self.cost_scale, self.bits),
                   _q(min(self.price, 4.0), 4.0, self.bits)]
            top = (1 << (self.bits - 1)) - 1
            parts = []
            if self.last_sent is None:
                self.last_sent = [None, None]
            for tag, j in (("s", 0), ("p", 1)):
                if tag == "p" and self.theta != "gossip":
                    continue
                prev = self.last_sent[j]
                if (prev is None or self.surprise <= 0
                        or abs(cur[j] - prev) > self.surprise * top):
                    parts.append(f"{tag}{cur[j]}")
                    self.last_sent[j] = cur[j]
            if parts and obs.neighbors:
                out.append(Send(".".join(parts), tuple(obs.neighbors)))
        # diffusion: give half the gap to the neediest live neighbour
        if surplus >= self.min_xfer:
            best, gap = None, 0.0
            for b, (sb, _, eb) in sorted(self.nb.items()):
                if eb < 0 or e - eb > 4 * self.period or b not in obs.alive_known:
                    continue
                if e - self.unreachable.get(b, -99) <= 6:
                    continue
                if surplus - sb > gap:
                    best, gap = b, surplus - sb
            if best is not None:
                amt = int(min(surplus, gap / 2, slice_now))
                if amt >= self.min_xfer:
                    out.append(Transfer(best, amt))
                    self.nb[best][0] += amt
        return out


class Contender:
    oracle_class = False

    def __init__(self, name: str, **params):
        self.name = name
        self.params = params

    def make_policy(self, agent, public, rng):
        return Policy(agent, public, rng, **self.params)


class Idle:
    name = "idle"
    oracle_class = False

    class _P:
        def act(self, obs):
            return Decision()

    def make_policy(self, agent, public, rng):
        return self._P()


# --- oracle-class references ------------------------------------------------

class Clairvoyant:
    """POSITIVE CONTROL. Executes a precomputed full-information integer plan.
    It reads the task table and churn schedule directly, which no contender
    may. In a static, unpartitioned world its distortion must be ~0; if it is
    not, the metric or the oracle is wrong, not the contender."""
    name = "clairvoyant"
    oracle_class = True

    def __init__(self, genesis: dict, plan: list):
        tasks = {t["id"]: t for t in genesis["tasks"]}
        leaves = {int(k): v for k, v in genesis["leaves"].items()}
        joins = {int(k): v for k, v in genesis["joins"].items()}
        alive = set(genesis["initial_agents"])
        free = {a: 0 for a in alive}
        self.todo: dict[str, dict[int, str]] = {}
        self.unplaced = 0
        by_start: dict[int, list] = {}
        for tid, s in plan:
            by_start.setdefault(s, []).append(tid)
        for s in range(genesis["config"]["horizon"]):
            for a in leaves.get(s, []):
                alive.discard(a)
            for a in joins.get(s, []):
                alive.add(a)
                free[a] = 0
            # longest first onto agents that have been idle longest
            for tid in sorted(by_start.get(s, []),
                              key=lambda t: (-tasks[t]["duration"], t)):
                ok = sorted((a for a in alive if free[a] <= s),
                            key=lambda a: (free[a], a))
                if not ok:
                    self.unplaced += 1
                    continue
                a = ok[0]
                free[a] = s + tasks[tid]["duration"]
                self.todo.setdefault(a, {})[s] = tid

    def make_policy(self, agent, public, rng):
        todo = self.todo.get(agent, {})

        class _P:
            def act(self, obs):
                tid = todo.get(obs.epoch)
                return Decision((Execute(tid),)) if tid else Decision()
        return _P()


class Central:
    """THE INFINITE-RATE FLOOR. One shared planner per partition side: within
    a side it knows every assignment and every spend at once, so it never
    duplicates and never wastes a claim. It sees the task table through the
    same delayed view as everyone else, and during a partition it knows
    nothing of the other side. It learns that a partition exists the way an
    all-to-all heartbeat would tell it (it is handed the schedule; this is the
    one piece of the world it reads directly).

    While partitioned a side spends only the budget held in its own agents'
    slices, and executes only tasks whose key hashes to one of its own agents
    -- the two ownership rules that make overspend and duplication impossible
    by construction. What it loses is therefore the price of the partition
    for ANY protocol that keeps both invariants.
    """
    oracle_class = True

    def __init__(self, genesis: dict, theta="auto", theta_floor=1.0,
                 safe: bool = True, name: str = "central", overbook: float = 1.0):
        # overbook > 1 lets each side spend that multiple of its demarcated
        # share: the cap family of theory/partition_bound.md, Theorem 1.
        self.overbook = overbook
        self.name = name
        self.g = genesis
        self.theta, self.theta_floor, self.safe = theta, theta_floor, safe
        cfg = genesis["config"]
        self.ps, self.pe = cfg["partition_start"], cfg["partition_end"]
        self.sides = genesis["sides"]
        self.plans: dict = {}
        self.assigned: set[str] = set()      # tasks handed out, by either side
        self.side_assigned = {"A": set(), "B": set()}
        self.side_spent = {"A": 0, "B": 0}   # spent during the partition
        self.side_cap: dict = {}
        self.roster0 = tuple(sorted(genesis["initial_agents"]))
        self.spent = {"A": 0, "B": 0}        # exact: every spend is its own
        self.spent_at_split: dict = {}

    def _part(self, e):
        return self.ps is not None and self.ps <= e < self.pe

    def make_policy(self, agent, public, rng):
        outer = self

        class _P:
            def act(self, obs):
                return outer._act(agent, obs, public)
        return _P()

    def _act(self, agent, obs, public) -> Decision:
        e, side = obs.epoch, self.sides[agent]
        part = self._part(e)
        if part and not self.side_cap:
            # Demarcation agreed at the last connected instant: each side
            # takes the unspent budget in proportion to its live headcount.
            rem = max(0, obs.budget_total - self.spent["A"] - self.spent["B"])
            live = [a for a in obs.alive_known]
            n_a = sum(1 for a in live if self.sides[a] == "A")
            cap_a = rem * n_a // max(1, len(live))
            self.side_cap = {"A": int(self.overbook * cap_a),
                             "B": int(self.overbook * (rem - cap_a))}
            self.side_spent = {"A": 0, "B": 0}
            self.side_assigned = {"A": set(self.assigned), "B": set(self.assigned)}
        if not part and self.side_cap:
            self.side_cap = {}
            self.assigned |= self.side_assigned["A"] | self.side_assigned["B"]
        if e < obs.busy_until:
            return Decision()
        A = arrays(obs.tasks)
        known = self.side_assigned[side] if part else self.assigned
        theta = (view_price(obs, self.theta_floor) if self.theta == "auto"
                 else float(self.theta))
        cand = ~A["done"] & (A["dens"] >= theta) & (e + A["dur"] <= A["deadline"])
        for t in known:
            i = A["pos"].get(t)
            if i is not None:
                cand[i] = False
        if part and self.safe:
            own = owners(self.roster0, public.n_keys)[A["key"]]
            side_of = np.array([self.sides[a] == side for a in self.roster0])
            cand &= side_of[own]
            cand &= A["cost"] <= self.side_cap[side] - self.side_spent[side]
        elif part:
            # Unsafe: each side believes only its own spending happened.
            other = "B" if side == "A" else "A"
            cand &= A["cost"] <= (obs.budget_total - self.spent[side]
                                  - self.spent_at_split.get(other, 0))
        else:
            cand &= A["cost"] <= obs.budget_total - self.spent["A"] - self.spent["B"]
        if part and not self.spent_at_split:
            self.spent_at_split = dict(self.spent)
        idx = np.flatnonzero(cand)
        if not len(idx):
            return Decision()
        i = int(idx[np.lexsort((idx, A["latest"][idx]))][0])
        tid = A["ids"][i]
        known.add(tid)
        if part:
            self.side_spent[side] += int(A["cost"][i])
        self.spent[side] += int(A["cost"][i])
        return Decision((Execute(tid),))


# --- the registry: every named configuration the frontier is built from -----

FLOORS = (0.0, 0.9, 1.0, 1.1)


def registry() -> dict:
    """name -> params. The names are what appear in logs and tables.

    Every family is given the SAME selection grid -- a fixed price in
    {0.8, 1.0, 1.2}, or the view price with a floor in FLOORS -- so no
    family is tuned over a larger space than another.
    """
    R: dict = {}
    sel = [(f"th{t}", dict(theta=t)) for t in (0.8, 1.0, 1.2)]
    sel += [(f"auto{f:g}", dict(theta="auto", theta_floor=f)) for f in FLOORS]
    fam = {
        "shard": dict(excl="shard", spend="slice"),
        "shard_rehash": dict(excl="shard", spend="slice", rehash=True),
        "shard_rot8": dict(excl="shard", spend="slice", rotate=8),
        "shard_rot12": dict(excl="shard", spend="slice", rotate=12),
        "shard+view": dict(excl="shard", spend="slice", rebalance="view"),
        "shard_rehash+view": dict(excl="shard", spend="slice", rehash=True,
                                  rebalance="view"),
        "shard_rot8+view": dict(excl="shard", spend="slice", rotate=8,
                                rebalance="view"),
        "board": dict(excl="board", spend="slice"),
        "board+view": dict(excl="board", spend="slice", rebalance="view"),
    }
    for f, base in fam.items():
        for tag, kw in sel:
            R[f"{f}/{tag}"] = {**base, **kw}
        if f.startswith("shard") and "+view" not in f:
            R[f"{f}/local"] = {**base, "theta": "local"}
    for cr in (0.25, 0.5, 1.0, 2.0, 4.0, 1e9):
        for f in (0.0, 1.0):
            R[f"board/credit{cr:g}/auto{f:g}"] = dict(
                excl="board", spend="credit", credit=cr, theta="auto", theta_floor=f)
            R[f"shard/credit{cr:g}/auto{f:g}"] = dict(
                excl="shard", spend="credit", credit=cr, theta="auto", theta_floor=f)
    for period in (1, 2, 4, 8, 16):
        for bits in (3, 5, 8):
            for f in (0.0, 1.0):
                R[f"field/p{period}/b{bits}/f{f:g}"] = dict(
                    excl="shard", spend="slice", theta="gossip", theta_floor=f,
                    rehash=True, rebalance="field", period=period, bits=bits)
    for sp in (0.05, 0.15, 0.4):
        for bits in (5, 8):
            for f in (0.0, 1.0):
                R[f"surprise/s{sp:g}/b{bits}/f{f:g}"] = dict(
                    excl="shard", spend="slice", theta="gossip", theta_floor=f,
                    rehash=True, rebalance="field", period=1, bits=bits,
                    surprise=sp)
    for g in (1, 2, 4, 8):
        for f in FLOORS:
            R[f"board+view+guard{g}/auto{f:g}"] = dict(
                excl="board", spend="slice", rebalance="view", guard=g,
                theta="auto", theta_floor=f)
    R["reckless"] = dict(excl="board", spend="free", theta=0.0)
    return R


def make(name: str, genesis: dict | None = None, plan: list | None = None):
    if name == "idle":
        return Idle()
    if name == "clairvoyant":
        return Clairvoyant(genesis, plan)
    if name.startswith("central"):
        # central/f<floor>[/unsafe]
        # central/f<floor>[/k<overbook>][/unsafe]
        parts = name.split("/")
        floor = float(parts[1][1:]) if len(parts) > 1 and parts[1][0] == "f" else 1.0
        ob = next((float(p[1:]) for p in parts[2:] if p[0] == "k"), 1.0)
        return Central(genesis, theta_floor=floor, safe=parts[-1] != "unsafe",
                       name=name, overbook=ob)
    return Contender(name, **registry()[name])
