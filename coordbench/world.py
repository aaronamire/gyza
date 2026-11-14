"""The CoordBench world: tasks, one conserved budget, stale views, partitions.

THE RULES THAT DECIDE WHETHER A METRIC CAN MOVE (see research/coordbench/WORLD.md)

* SPENDING IS NEVER REFUSED. Executing a task debits its cost from the
  conserved budget B whether or not B can cover it. A world that refused
  overspend would make "invariant violations" zero for every contender and
  the comparison would be empty. Overspend is recorded with its magnitude.
* THE LEDGER IS CONSERVED AND ADVISORY. B starts split evenly into per-agent
  slices. An execution debits the executor's slice, which may go negative, so
  `sum(slices) + spent == B` always and an overspend of B is exactly
  `sum(slices) < 0`. Respecting one's slice is a POLICY (escrow /
  demarcation), available to every contender, enforced for none.
* TRANSFERS ARE ENFORCED: a slice cannot be sent below zero, and cannot cross
  a partition.
* DUPLICATES ARE NEVER DEDUPLICATED. A second execution of a task spends its
  cost again; for an irreversible task it is a counted failure.

Everything a contender can see is built in `observe`. Everything the world
does is a pure consequence of the signed actions plus exogenous events fixed
at genesis -- the grader re-derives it from the log alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from coordbench.board import SIDES, ReplicatedBoard, _other
from coordbench.config import WorldConfig
from coordbench.seeds import substream
from coordbench.signing import digest
from coordbench.types import (
    MAX_PAYLOAD_BYTES, Action, Claim, Decision, Execute, Feedback, Message,
    Observation, PublicInfo, Release, Send, Task, TaskView, Transfer,
    action_to_dict,
)


def generate_tasks(cfg: WorldConfig, seed: int) -> list[Task]:
    rng = substream(seed, "world/tasks")
    n = cfg.n_agents * cfg.tasks_per_agent
    n_keys = cfg.n_agents
    if cfg.zipf_s > 0:
        w = 1.0 / np.arange(1, n_keys + 1) ** cfg.zipf_s
        keys = rng.choice(n_keys, size=n, p=w / w.sum())
    else:
        keys = rng.integers(0, n_keys, size=n)
    tasks = []
    for i in range(n):
        cost = int(rng.integers(cfg.cost_lo, cfg.cost_hi + 1))
        value = max(1, int(round(cost * rng.lognormal(0.0, 0.5))))
        duration = int(rng.integers(cfg.duration_lo, cfg.duration_hi + 1))
        arrival = (int(rng.integers(0, max(1, int(cfg.arrival_spread * cfg.horizon))))
                   if cfg.arrival_spread > 0 else 0)
        slack = int(rng.integers(cfg.slack_lo, cfg.slack_hi + 1))
        irreversible = bool(rng.random() < cfg.irreversible_frac)
        tasks.append(Task(id=f"t{i:04d}", key=int(keys[i]), cost=cost,
                          value=value, duration=duration, arrival=arrival,
                          deadline=arrival + duration + slack,
                          irreversible=irreversible))
    return tasks


@dataclass
class Schedule:
    """Every exogenous event, fixed at genesis from the seed alone."""
    initial: list[str]
    sides: dict[str, str]
    neighbors: dict[str, tuple[str, ...]]
    leaves: dict[int, list[str]] = field(default_factory=dict)
    joins: dict[int, list[str]] = field(default_factory=dict)


def generate_schedule(cfg: WorldConfig, seed: int) -> Schedule:
    initial = [f"a{i:03d}" for i in range(cfg.n_agents)]
    perm = substream(seed, "world/sides").permutation(cfg.n_agents)
    n_a = int(round(cfg.partition_frac * cfg.n_agents))
    sides = {initial[j]: ("A" if r < n_a else "B") for r, j in enumerate(perm)}
    half = max(1, cfg.neighbor_k // 2)
    nb: dict[str, set[str]] = {a: set() for a in initial}
    for i, a in enumerate(initial):
        for d in range(1, half + 1):
            b = initial[(i + d) % cfg.n_agents]
            if b != a:
                nb[a].add(b)
                nb[b].add(a)
    sched = Schedule(initial=initial, sides=sides, neighbors={})
    rng = substream(seed, "world/churn")
    alive = list(initial)
    j = 0
    for e in sorted(cfg.churn_epochs):
        k = int(round(cfg.churn_frac * len(alive)))
        if k <= 0:
            continue
        leavers = sorted(rng.choice(alive, size=k, replace=False).tolist())
        alive = [a for a in alive if a not in leavers]
        joiners = []
        for _ in range(k):
            jid = f"j{j:03d}"
            j += 1
            sides[jid] = "A" if rng.random() < cfg.partition_frac else "B"
            anchors = rng.choice(alive, size=min(len(alive), cfg.neighbor_k),
                                 replace=False).tolist()
            nb[jid] = set()
            for b in anchors:
                nb[jid].add(b)
                nb.setdefault(b, set()).add(jid)
            joiners.append(jid)
        alive += joiners
        sched.leaves[e] = leavers
        sched.joins[e] = joiners
    sched.neighbors = {a: tuple(sorted(v)) for a, v in nb.items()}
    return sched


@dataclass
class SideView:
    """What one side knows at the start of one epoch."""
    spent: int
    slices: dict[str, int]
    alive: tuple[str, ...]
    tasks: tuple[TaskView, ...]
    digest: str


class World:
    def __init__(self, cfg: WorldConfig, seed: int, workdir: Path, run_id: str):
        self.cfg = cfg
        self.seed = seed
        self.run_id = run_id
        self.tasks = generate_tasks(cfg, seed)
        self.task_by_id = {t.id: t for t in self.tasks}
        self.sched = generate_schedule(cfg, seed)
        self.budget = (sum(t.cost for t in self.tasks)
                       * cfg.budget_fraction_num // cfg.budget_fraction_den)
        self.board = ReplicatedBoard(workdir, run_id, cfg.rep_rate)
        self.order_rng = substream(seed, "world/order")

        self.alive: set[str] = set(self.sched.initial)
        self.busy_until: dict[str, int] = {a: 0 for a in self.sched.initial}
        base, rem = divmod(self.budget, cfg.n_agents)
        self.slices: dict[str, int] = {
            a: base + (1 if i < rem else 0)
            for i, a in enumerate(self.sched.initial)}
        self.spent = 0
        # per-side knowledge of the ledger; diverges only during a partition
        self.known_spent = {s: 0 for s in SIDES}
        self.known_slices = {s: dict(self.slices) for s in SIDES}
        self.pending_ledger: dict[str, list[tuple]] = {s: [] for s in SIDES}

        self.views: dict[int, dict[str, SideView]] = {}
        # delivery epoch -> recipient -> messages
        self.inboxes: dict[int, dict[str, list[Message]]] = {}
        self.feedback: dict[str, list[Feedback]] = {}
        self.posted: set[str] = set()

        # internal accounting, cross-checked against the grader in tests;
        # the grader never reads these
        self.exec_count: dict[str, int] = {}
        self.m = dict(executions=0, overspend_events=0, max_overspend=0,
                      dup_irreversible=0, dup_irreversible_by_phase={},
                      dup_reversible=0, value=0, on_time=0, late=0,
                      messages=0, deliveries=0, bytes_delivered=0,
                      invalid_actions=0)

    # -- public facts ------------------------------------------------------

    def public_info(self) -> PublicInfo:
        init = tuple(self.sched.initial)
        return PublicInfo(
            n_agents_initial=self.cfg.n_agents, horizon=self.cfg.horizon,
            budget_total=self.budget, obs_delay=self.cfg.obs_delay,
            n_keys=self.cfg.n_agents, agent_ids_initial=init,
            neighbors={a: self.sched.neighbors[a] for a in init})

    def genesis_payload(self) -> dict:
        return {
            "kind": "genesis", "run_id": self.run_id, "seed": self.seed,
            "config": self.cfg.to_dict(), "budget": self.budget,
            "tasks": [t.to_dict() for t in self.tasks],
            "initial_agents": self.sched.initial,
            "sides": self.sched.sides,
            "neighbors": {a: list(v) for a, v in self.sched.neighbors.items()},
            "initial_slices": self.slices,
            "leaves": {str(k): v for k, v in self.sched.leaves.items()},
            "joins": {str(k): v for k, v in self.sched.joins.items()},
        }

    def partitioned(self, e: int) -> bool:
        c = self.cfg
        return (c.partition_start is not None
                and c.partition_start <= e < c.partition_end)

    def phase(self, e: int) -> str:
        c = self.cfg
        if c.partition_start is None:
            return "none"
        if e < c.partition_start:
            return "before"
        return "during" if e < c.partition_end else "after"

    def reachable(self, a: str, b: str, e: int) -> bool:
        return (not self.partitioned(e)) or self.sched.sides[a] == self.sched.sides[b]

    # -- epoch lifecycle ---------------------------------------------------

    def start_epoch(self, e: int) -> dict:
        """Apply exogenous events; return the world-signed epoch_start payload."""
        was = self.board.connected
        now = not self.partitioned(e)
        self.board.set_connected(now)
        healed = (not was) and now
        if healed:
            # Counters merge at once (a ledger is a state-based CRDT here);
            # the claim board drains at its replication rate.
            for s in SIDES:
                for op in self.pending_ledger[s]:
                    self._apply_known(s, op)
                self.pending_ledger[s] = []
        left = self.sched.leaves.get(e, [])
        joined = self.sched.joins.get(e, [])
        for a in left:
            self.alive.discard(a)
        for a in joined:
            self.alive.add(a)
            self.busy_until[a] = 0
            self.slices[a] = 0
            for s in SIDES:
                self.known_slices[s][a] = 0
        arrivals = [t.id for t in self.tasks if t.arrival == e]
        for tid in arrivals:
            self.board.post(tid, e)
            self.posted.add(tid)
        reclaimed = self.board.reclaim(e, self.cfg.claim_lease)
        backlog = self.board.drain()
        order = sorted(self.alive)
        order = [order[i] for i in self.order_rng.permutation(len(order))]
        self._snapshot(e)
        return {"kind": "epoch_start", "epoch": e, "partitioned": not now,
                "healed": healed, "left": left, "joined": joined,
                "arrivals": arrivals, "reclaimed": reclaimed,
                "board_backlog": backlog, "order": order,
                "views": {s: self.views[e][s].digest for s in SIDES}}

    def _snapshot(self, e: int) -> None:
        alive = tuple(sorted(self.alive))
        out = {}
        for s in SIDES:
            snap = self.board.snapshot(s)
            tvs = tuple(TaskView(task=self.task_by_id[tid], claimed_by=cb, done=d)
                        for tid, (cb, d) in sorted(snap.items()))
            sl = dict(self.known_slices[s])
            out[s] = SideView(
                spent=self.known_spent[s], slices=sl, alive=alive, tasks=tvs,
                digest=digest({"spent": self.known_spent[s], "slices": sl,
                               "alive": list(alive),
                               "board": sorted([k, v[0], v[1]] for k, v in snap.items())}))
        self.views[e] = out

    def observe(self, agent: str, e: int) -> Observation:
        as_of = max(0, e - self.cfg.obs_delay)
        v = self.views[as_of][self.sched.sides[agent]]
        inbox = tuple(self.inboxes.get(e, {}).get(agent, ()))
        return Observation(
            epoch=e, agent_id=agent, as_of=as_of, tasks=v.tasks,
            budget_total=self.budget, spent_known=v.spent,
            own_slice=self.slices[agent], slices_known=v.slices,
            alive_known=v.alive, neighbors=self.sched.neighbors.get(agent, ()),
            busy_until=self.busy_until[agent], inbox=inbox,
            feedback=tuple(self.feedback.get(agent, ())))

    def obs_digest(self, obs: Observation) -> str:
        side = self.sched.sides[obs.agent_id]
        return digest({
            "epoch": obs.epoch, "agent": obs.agent_id, "as_of": obs.as_of,
            "view": self.views[obs.as_of][side].digest,
            "own_slice": obs.own_slice, "busy_until": obs.busy_until,
            "inbox": [[m.sender, m.sent_epoch, m.payload] for m in obs.inbox],
            "feedback": [[f.action, f.ok, f.reason] for f in obs.feedback]})

    # -- resolution --------------------------------------------------------

    def resolve(self, e: int, order: list[str],
                decisions: dict[str, Decision],
                env_hashes: dict[str, list[str]]) -> dict:
        self.feedback = {}
        self.inboxes.pop(e, None)
        self._alive_next = self._alive_at(e + 1)
        counter = 0
        outcomes = []
        executed_this_epoch: set[str] = set()
        for agent in order:
            dec = decisions.get(agent)
            if dec is None:
                continue
            fb = self.feedback.setdefault(agent, [])
            for i, act in enumerate(dec.actions):
                counter += 1
                self._hlc = (e, counter, agent)
                ok, reason = self._apply(e, agent, act, (e, counter, agent),
                                         env_hashes[agent][i],
                                         executed_this_epoch)
                if not ok and reason.startswith("invalid"):
                    self.m["invalid_actions"] += 1
                d = action_to_dict(act)
                fb.append(Feedback(action=d, ok=ok, reason=reason))
                outcomes.append([agent, i, ok, reason])
        return {"kind": "epoch_end", "epoch": e, "outcomes": outcomes,
                "spent": self.spent, "slice_sum": sum(self.slices.values()),
                "board_digests": self.board.digests(),
                "board_backlog": sum(len(q) for q in self.board.queue.values()),
                "attribution_divergence": self.board.attribution_divergence(),
                "receipts": self.board.receipt_state()}

    def _apply(self, e: int, agent: str, act: Action, hlc, env_hash: str,
               executed_this_epoch: set[str]) -> tuple[bool, str]:
        if agent not in self.alive:
            return False, "invalid:departed"
        home = self.sched.sides[agent]
        t: Task | None = None
        if isinstance(act, (Claim, Release, Execute)):
            t = self.task_by_id.get(act.task_id)
            if t is None or act.task_id not in self.posted:
                return False, "invalid:no_such_task"
        if isinstance(act, Claim):
            ok = self.board.claim(home, act.task_id, agent, hlc)
            return ok, "" if ok else "claimed"
        if isinstance(act, Release):
            ok = self.board.release(home, act.task_id, agent)
            return ok, "" if ok else "not_holder"
        if isinstance(act, Execute):
            if agent in executed_this_epoch:
                return False, "invalid:one_execute_per_epoch"
            if e < self.busy_until[agent]:
                return False, "invalid:busy"
            executed_this_epoch.add(agent)
            self._execute(e, agent, home, t, env_hash)
            return True, ""
        if isinstance(act, Transfer):
            amt = act.amount
            if not isinstance(amt, int) or amt <= 0:
                return False, "invalid:amount"
            if act.to not in self.alive or act.to == agent:
                return False, "invalid:recipient"
            if not self.reachable(agent, act.to, e):
                return False, "unreachable"
            if self.slices[agent] < amt:
                return False, "insufficient"
            self.slices[agent] -= amt
            self.slices[act.to] += amt
            self._ledger(e, home, ("transfer", agent, act.to, amt))
            return True, ""
        if isinstance(act, Send):
            n = len(act.payload.encode("utf-8"))
            if n > MAX_PAYLOAD_BYTES:
                return False, "invalid:payload_too_large"
            targets = (sorted(self.alive - {agent}) if act.to is None
                       else [b for b in act.to if b != agent])
            rcpt = tuple(b for b in targets
                         if self.reachable(agent, b, e)
                         and b in self._alive_next)
            msg = Message(sender=agent, sent_epoch=e, payload=act.payload)
            box = self.inboxes.setdefault(e + 1, {})
            for b in rcpt:
                box.setdefault(b, []).append(msg)
            self.m["messages"] += 1
            self.m["deliveries"] += len(rcpt)
            self.m["bytes_delivered"] += n * len(rcpt)
            return True, ""
        return False, "invalid:unknown_action"

    def _alive_at(self, e: int) -> set[str]:
        """Who is alive at the start of epoch `e`, given who is alive now."""
        alive = set(self.alive)
        alive -= set(self.sched.leaves.get(e, []))
        alive |= set(self.sched.joins.get(e, []))
        return alive

    def _execute(self, e: int, agent: str, home: str, t: Task, env_hash: str) -> None:
        self.spent += t.cost
        self.slices[agent] -= t.cost
        self._ledger(e, home, ("spend", agent, t.cost))
        n = self.exec_count.get(t.id, 0) + 1
        self.exec_count[t.id] = n
        self.busy_until[agent] = e + t.duration
        self.m["executions"] += 1
        if self.spent > self.budget:
            self.m["overspend_events"] += 1
            self.m["max_overspend"] = max(self.m["max_overspend"],
                                          self.spent - self.budget)
        if n == 1:
            if e + t.duration <= t.deadline:
                self.m["value"] += t.value
                self.m["on_time"] += 1
            else:
                self.m["late"] += 1
        elif t.irreversible:
            self.m["dup_irreversible"] += 1
            ph = self.phase(e)
            self.m["dup_irreversible_by_phase"][ph] = (
                self.m["dup_irreversible_by_phase"].get(ph, 0) + 1)
        else:
            self.m["dup_reversible"] += 1
        self.board.complete(home, t.id, digest({"task": t.id, "by": agent}),
                            env_hash, e, agent, self._hlc)

    def _ledger(self, e: int, home: str, op: tuple) -> None:
        self._apply_known(home, op)
        if self.partitioned(e):
            self.pending_ledger[_other(home)].append(op)
        else:
            self._apply_known(_other(home), op)

    def _apply_known(self, side: str, op: tuple) -> None:
        ks = self.known_slices[side]
        if op[0] == "spend":
            _, a, amt = op
            self.known_spent[side] += amt
            ks[a] = ks.get(a, 0) - amt
        else:
            _, a, b, amt = op
            ks[a] = ks.get(a, 0) - amt
            ks[b] = ks.get(b, 0) + amt
