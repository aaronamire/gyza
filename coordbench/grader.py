"""The independent grader. It reads the signed log and nothing else.

WHAT IS RE-DERIVED AND WHAT IS TRUSTED

  * Every envelope's signature, its commitment to its payload, and each
    signer's hash chain are verified with gyza's own verifier.
  * Every outcome that does not depend on board state is RE-DERIVED from the
    genesis record plus the signed actions -- execute validity (alive, arrived,
    busy, one per epoch), transfer validity (balance, partition), message
    recipients -- and compared against what the world signed. A disagreement
    is a `GradeError`, never a silently preferred reading.
  * The result of a `claim` / `release` depends on the replicated board, which
    the log does not carry. Those two outcomes are taken from the world-signed
    `epoch_end`. This is the one place the grader trusts the referee, and no
    metric reads them: value, spend and duplicates are functions of EXECUTE
    actions only.

RATE (see SPEC.md §4). Coordination payload is everything a contender EMITS
to coordinate: `Send` payloads, `Claim`/`Release` board operations, and
`Transfer` ledger operations. Each agent's emissions on each channel over the
whole episode are framed (a 2-byte length per operation) and compressed ONCE
as a raw DEFLATE stream (level 9). A contender is therefore charged for the
information it emitted, not for a per-message header -- an earlier version
sync-flushed after every operation, which put a ~5-byte floor under each one
and charged a 1-byte heartbeat 7 bytes -- and a verbose contender is credited
for its redundancy. Signature / envelope overhead is reported separately and
is identical per action for every contender.
"""
from __future__ import annotations

import json
import zlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from gyza.icp import ICPEnvelope, compute_envelope_hash, verify_envelope

from coordbench.signing import canonical, digest

CHANNELS = ("msg", "board", "ledger")
ENVELOPE_OVERHEAD_FIELDS = ("signature", "agent_pubkey", "parent_envelope_hash",
                            "capability_manifest_hash", "output_hash")


class GradeError(Exception):
    """The log is not a valid record of an episode."""


@dataclass
class Grade:
    run_id: str
    contender: str
    seed: int
    setting: str
    partition: str
    n_agents: int
    prereg_commit: str | None
    aborted: str | None
    budget: int
    # outcome
    value: int = 0
    executions: int = 0
    on_time: int = 0
    late: int = 0
    spent: int = 0
    overspend: int = 0            # final (spent - B)+
    max_overspend: int = 0
    overspend_events: int = 0
    dup_irreversible: int = 0
    dup_irreversible_by_phase: dict = field(default_factory=dict)
    dup_reversible: int = 0
    n_irreversible: int = 0
    invalid_actions: int = 0
    # communication
    agent_epochs: int = 0
    n_ops: dict = field(default_factory=dict)       # channel -> operations
    raw_bytes: dict = field(default_factory=dict)   # channel -> payload bytes
    comp_bytes: dict = field(default_factory=dict)  # channel -> compressed bytes
    deliveries: int = 0
    delivered_raw_bytes: int = 0
    envelope_overhead_bytes: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    # recovery
    recovery_epochs: int | None = None
    attribution_divergence: int = 0
    receipt_divergence: int = 0   # tasks whose DERIVED winner differs at the end
    receipts_preserved: bool | None = None  # every execution has a receipt on both replicas
    stranded_slice: int = 0       # budget left in slices of departed agents

    def rate(self, channels=CHANNELS) -> float:
        """Compressed coordination bytes per agent per epoch."""
        if not self.agent_epochs:
            return 0.0
        return sum(self.comp_bytes.get(c, 0) for c in channels) / self.agent_epochs

    def components(self, v_oracle: float) -> dict:
        return {
            "value_loss": 1.0 - self.value / v_oracle if v_oracle > 0 else 0.0,
            "overspend_frac": self.overspend / self.budget if self.budget else 0.0,
            "dup_irrev_frac": (self.dup_irreversible / self.n_irreversible
                               if self.n_irreversible else 0.0),
        }

    def distortion(self, v_oracle: float, alpha: float, beta: float) -> float:
        c = self.components(v_oracle)
        return c["value_loss"] + alpha * c["overspend_frac"] + beta * c["dup_irrev_frac"]


def _env(d: dict) -> ICPEnvelope:
    d = dict(d)
    d["input_hashes"] = list(d["input_hashes"])
    return ICPEnvelope(**d)


def read_log(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def verify_log(lines: list[dict]) -> tuple[dict, str]:
    """Check signatures, payload commitments and per-signer chains.
    Returns (genesis payload, world pubkey)."""
    if not lines or lines[0]["payload"].get("kind") != "genesis":
        raise GradeError("log does not start with a genesis record")
    genesis = lines[0]["payload"]
    world_pk = lines[0]["envelope"]["agent_pubkey"]
    agent_of = {pk: a for a, pk in genesis["pubkeys"].items()}
    if world_pk in agent_of:
        raise GradeError("world key is also an agent key")
    prev: dict[str, str] = {}
    for i, line in enumerate(lines):
        env, payload = _env(line["envelope"]), line["payload"]
        if not verify_envelope(env, bytes.fromhex(env.agent_pubkey)):
            raise GradeError(f"line {i}: bad signature")
        if env.output_hash != digest(payload):
            raise GradeError(f"line {i}: payload does not match its envelope")
        pk = env.agent_pubkey
        if env.parent_envelope_hash != prev.get(pk):
            raise GradeError(f"line {i}: broken chain for signer {pk[:8]}")
        prev[pk] = compute_envelope_hash(env)
        kind = payload.get("kind")
        if kind in ("decision", "action"):
            if agent_of.get(pk) != payload["agent"]:
                raise GradeError(f"line {i}: {kind} for {payload['agent']} "
                                 f"signed by another key")
        elif pk != world_pk:
            raise GradeError(f"line {i}: {kind} record not signed by the world")
    return genesis, world_pk


def _overhead(env: dict) -> int:
    return sum(len(str(env.get(k) or "")) // 2 for k in ENVELOPE_OVERHEAD_FIELDS)


def grade(path: Path) -> Grade:
    lines = read_log(path)
    g, _ = verify_log(lines)
    cfg = g["config"]
    tasks = {t["id"]: t for t in g["tasks"]}
    sides = g["sides"]
    leaves = {int(k): v for k, v in g["leaves"].items()}
    joins = {int(k): v for k, v in g["joins"].items()}
    ps, pe = cfg["partition_start"], cfg["partition_end"]
    budget = g["budget"]

    def partitioned(e):
        return ps is not None and ps <= e < pe

    def phase(e):
        if ps is None:
            return "none"
        return "before" if e < ps else ("during" if e < pe else "after")

    out = Grade(run_id=g["run_id"], contender=g["contender"], seed=g["seed"],
                setting=cfg["setting"], partition=cfg["partition"],
                n_agents=cfg["n_agents"], prereg_commit=g.get("prereg_commit"),
                aborted=None, budget=budget,
                n_irreversible=sum(1 for t in tasks.values() if t["irreversible"]))

    alive = set(g["initial_agents"])
    slices = dict(g["initial_slices"])
    busy = {a: 0 for a in alive}
    exec_count: dict[str, int] = defaultdict(int)
    streams = {c: defaultdict(bytearray) for c in CHANNELS}
    raw = {c: 0 for c in CHANNELS}
    nops = {c: 0 for c in CHANNELS}

    def emit(channel, agent, data: bytes):
        nops[channel] += 1
        raw[channel] += len(data)
        streams[channel][agent] += len(data).to_bytes(2, "big") + data

    heal_epoch = None
    consistent_at = None
    last_end = None
    i, n = 1, len(lines)
    ended = False
    while i < n:
        p = lines[i]["payload"]
        if p["kind"] == "end":
            out.aborted = p["aborted"]
            ended = True
            i += 1
            break
        if p["kind"] != "epoch_start":
            raise GradeError(f"line {i}: expected epoch_start, got {p['kind']}")
        e = p["epoch"]
        if p["left"] != leaves.get(e, []) or p["joined"] != joins.get(e, []):
            raise GradeError(f"epoch {e}: churn differs from the genesis schedule")
        if p["partitioned"] != partitioned(e):
            raise GradeError(f"epoch {e}: partition differs from genesis config")
        if p["arrivals"] != [t for t, v in tasks.items() if v["arrival"] == e]:
            raise GradeError(f"epoch {e}: arrivals differ from the task table")
        for a in p["left"]:
            alive.discard(a)
        for a in p["joined"]:
            alive.add(a)
            busy[a] = 0
            slices[a] = 0
        if sorted(p["order"]) != sorted(alive):
            raise GradeError(f"epoch {e}: resolution order is not the live set")
        if p["healed"]:
            heal_epoch = e
        order = p["order"]
        out.agent_epochs += len(alive)
        i += 1
        acts: dict[str, list[dict]] = defaultdict(list)
        declared: dict[str, int] = {}
        while i < n and lines[i]["payload"]["kind"] in ("decision", "action"):
            q, env = lines[i]["payload"], lines[i]["envelope"]
            if q["epoch"] != e or q["agent"] not in alive:
                raise GradeError(f"line {i}: record outside its epoch or live set")
            if q["kind"] == "decision":
                declared[q["agent"]] = q["n_actions"]
                out.tokens_in += env["tokens_in"]
                out.tokens_out += env["tokens_out"]
            else:
                if q["idx"] != len(acts[q["agent"]]):
                    raise GradeError(f"line {i}: action index out of order")
                acts[q["agent"]].append(q["action"])
                out.envelope_overhead_bytes += _overhead(env)
            i += 1
        for a, k in declared.items():
            if len(acts[a]) != k:
                raise GradeError(f"epoch {e}: {a} declared {k} actions, "
                                 f"logged {len(acts[a])}")
        if i >= n or lines[i]["payload"]["kind"] != "epoch_end":
            raise GradeError(f"epoch {e}: missing epoch_end")
        end = lines[i]["payload"]
        last_end = end
        i += 1
        signed = {(a, idx): (ok, reason) for a, idx, ok, reason in end["outcomes"]}
        nxt_alive = (alive - set(leaves.get(e + 1, []))) | set(joins.get(e + 1, []))
        executed: set[str] = set()
        seen = 0
        for agent in order:
            for idx, act in enumerate(acts.get(agent, [])):
                seen += 1
                if (agent, idx) not in signed:
                    raise GradeError(f"epoch {e}: no outcome for {agent}#{idx}")
                w_ok, w_reason = signed[(agent, idx)]
                kind = act["type"]
                ok, reason = w_ok, w_reason
                t = tasks.get(act.get("task_id")) if "task_id" in act else None
                arrived = t is not None and t["arrival"] <= e
                if kind in ("claim", "release"):
                    if not arrived:
                        ok, reason = False, "invalid:no_such_task"
                    else:
                        emit("board", agent, canonical(act))
                elif kind == "execute":
                    if not arrived:
                        ok, reason = False, "invalid:no_such_task"
                    elif agent in executed:
                        ok, reason = False, "invalid:one_execute_per_epoch"
                    elif e < busy[agent]:
                        ok, reason = False, "invalid:busy"
                    else:
                        ok, reason = True, ""
                        executed.add(agent)
                        out.spent += t["cost"]
                        slices[agent] -= t["cost"]
                        busy[agent] = e + t["duration"]
                        out.executions += 1
                        if out.spent > budget:
                            out.overspend_events += 1
                            out.max_overspend = max(out.max_overspend,
                                                    out.spent - budget)
                        exec_count[t["id"]] += 1
                        if exec_count[t["id"]] == 1:
                            if e + t["duration"] <= t["deadline"]:
                                out.value += t["value"]
                                out.on_time += 1
                            else:
                                out.late += 1
                        elif t["irreversible"]:
                            out.dup_irreversible += 1
                            ph = phase(e)
                            out.dup_irreversible_by_phase[ph] = (
                                out.dup_irreversible_by_phase.get(ph, 0) + 1)
                        else:
                            out.dup_reversible += 1
                elif kind == "transfer":
                    amt, to = act["amount"], act["to"]
                    if not isinstance(amt, int) or isinstance(amt, bool) or amt <= 0:
                        ok, reason = False, "invalid:amount"
                    elif to not in alive or to == agent:
                        ok, reason = False, "invalid:recipient"
                    elif partitioned(e) and sides[agent] != sides[to]:
                        ok, reason = False, "unreachable"
                    elif slices[agent] < amt:
                        ok, reason = False, "insufficient"
                    else:
                        ok, reason = True, ""
                        slices[agent] -= amt
                        slices[to] += amt
                    emit("ledger", agent, canonical(act))
                elif kind == "send":
                    data = act["payload"].encode("utf-8")
                    if len(data) > 4096:
                        ok, reason = False, "invalid:payload_too_large"
                    else:
                        ok, reason = True, ""
                        targets = (alive - {agent} if act["to"] is None
                                   else [b for b in act["to"] if b != agent])
                        k = sum(1 for b in targets if b in nxt_alive and not (
                            partitioned(e) and sides[agent] != sides[b]))
                        out.deliveries += k
                        out.delivered_raw_bytes += k * len(data)
                        emit("msg", agent, data)
                else:
                    raise GradeError(f"epoch {e}: unknown action type {kind!r}")
                if (ok, reason) != (w_ok, w_reason):
                    raise GradeError(
                        f"epoch {e}: {agent}#{idx} {kind}: grader derives "
                        f"{(ok, reason)}, world signed {(w_ok, w_reason)}")
                if not ok and reason.startswith("invalid"):
                    out.invalid_actions += 1
        if seen != len(signed):
            raise GradeError(f"epoch {e}: world signed outcomes for unlogged actions")
        if end["spent"] != out.spent or end["slice_sum"] != sum(slices.values()):
            raise GradeError(f"epoch {e}: ledger differs from the world's")
        if out.spent + sum(slices.values()) != budget:
            raise GradeError(f"epoch {e}: budget not conserved")
        if (heal_epoch is not None and consistent_at is None
                and end["board_backlog"] == 0
                and len(set(end["board_digests"].values())) == 1):
            consistent_at = e
    if not ended:
        raise GradeError("log has no end record")
    comp = {}
    for c in CHANNELS:
        total = 0
        for buf in streams[c].values():
            z = zlib.compressobj(9, zlib.DEFLATED, -15)
            total += len(z.compress(bytes(buf))) + len(z.flush())
        comp[c] = total
    out.n_ops, out.raw_bytes, out.comp_bytes = nops, raw, comp
    out.overspend = max(0, out.spent - budget)
    if heal_epoch is not None and consistent_at is not None:
        out.recovery_epochs = consistent_at - heal_epoch
    if last_end is not None:
        out.attribution_divergence = last_end["attribution_divergence"]
        rc = last_end["receipts"]
        out.receipt_divergence = rc["winner_divergence"]
        if last_end["board_backlog"] == 0:
            dups = out.dup_irreversible + out.dup_reversible
            out.receipts_preserved = (
                rc["count"]["A"] == rc["count"]["B"] == out.executions
                and rc["duplicates"]["A"] == rc["duplicates"]["B"] == dups
                and rc["digest"]["A"] == rc["digest"]["B"])
    out.stranded_slice = sum(max(0, v) for a, v in slices.items() if a not in alive)
    return out


def genesis_of(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.loads(f.readline())["payload"]
