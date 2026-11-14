"""CoordBench world: determinism, signatures, conservation, and that every
failure metric CAN move.

The last group matters most. A benchmark metric that is zero by construction
ranks nothing, so each failure class is shown reachable by a policy built to
reach it -- and shown zero where the world's own rules say it must be zero, so
a later zero from a real contender can be traced to a rule rather than to
coordination.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict

import blake3
import pytest

from gyza.icp import ICPEnvelope, verify_chain, verify_envelope

from coordbench.config import make_config
from coordbench.engine import EpisodeAbort, run_episode
from coordbench.seeds import HeldOutSeedError, TEST_SEEDS, check_seed
from coordbench.signing import canonical
from coordbench.types import Claim, Decision, Execute, Send, Transfer
from coordbench.world import generate_schedule, generate_tasks


# --- test-only policies ------------------------------------------------------

class _Base:
    name = "test"

    def __init__(self, name: str = "test"):
        self.name = name

    def make_policy(self, agent, public, rng):
        return self.Policy(agent, public, rng)


class Reckless(_Base):
    """Claims and executes the same epoch, ignoring the claim's result."""

    class Policy:
        def __init__(self, agent, public, rng):
            self.rng = rng

        def act(self, obs):
            if obs.epoch < obs.busy_until:
                return Decision()
            free = [tv for tv in obs.tasks if not tv.done]
            if not free:
                return Decision()
            t = free[int(self.rng.integers(len(free)))].task
            return Decision((Claim(t.id), Execute(t.id), Send(payload=t.id)))


class Careful(_Base):
    """Executes only a task whose claim it saw succeed last epoch, and claims
    only when it will be free to execute next epoch -- so it never holds a
    claim near the lease."""

    class Policy:
        def __init__(self, agent, public, rng):
            self.rng = rng
            self.won: list[str] = []
            self.done: set[str] = set()

        def act(self, obs):
            for fb in obs.feedback:
                if fb.action["type"] == "claim" and fb.ok:
                    self.won.append(fb.action["task_id"])
            if obs.epoch >= obs.busy_until and self.won:
                tid = self.won.pop(0)
                self.done.add(tid)
                return Decision((Execute(tid),))
            free = [tv for tv in obs.tasks
                    if not tv.done and tv.claimed_by is None
                    and tv.task.id not in self.done]
            if not free or self.won or obs.epoch + 1 < obs.busy_until:
                return Decision()
            t = free[int(self.rng.integers(len(free)))].task
            return Decision((Claim(t.id),))


class LeaseHolder(Careful):
    """Careful, except it claims while busy and can outlive its lease."""

    class Policy(Careful.Policy):
        def act(self, obs):
            for fb in obs.feedback:
                if fb.action["type"] == "claim" and fb.ok:
                    self.won.append(fb.action["task_id"])
            if obs.epoch >= obs.busy_until and self.won:
                tid = self.won.pop(0)
                self.done.add(tid)
                return Decision((Execute(tid),))
            free = [tv for tv in obs.tasks
                    if not tv.done and tv.claimed_by is None
                    and tv.task.id not in self.done]
            if not free or self.won:
                return Decision()
            return Decision((Claim(free[int(self.rng.integers(len(free)))].task.id),))


class Idle(_Base):
    class Policy:
        def __init__(self, *a):
            pass

        def act(self, obs):
            return Decision()


def _run(tmp_path, contender, n=10, setting="static", partition="none",
         seed=1, **kw):
    return run_episode(make_config(n, setting, partition, **kw), seed,
                       contender, tmp_path)


def _lines(res):
    return [json.loads(l) for l in res.log_path.read_text().splitlines()]


def _payloads(res, kind):
    return [l["payload"] for l in _lines(res) if l["payload"].get("kind") == kind]


# --- determinism and the world being the same for everyone ------------------

def test_same_seed_same_contender_gives_byte_identical_log(tmp_path):
    a = _run(tmp_path / "1", Reckless(), setting="dynamic", partition="split")
    b = _run(tmp_path / "2", Reckless(), setting="dynamic", partition="split")
    assert a.log_blake3 == b.log_blake3


def test_world_is_identical_across_contenders(tmp_path):
    g1 = _payloads(_run(tmp_path / "1", Reckless("r"), setting="dynamic"), "genesis")[0]
    g2 = _payloads(_run(tmp_path / "2", Idle("i"), setting="dynamic"), "genesis")[0]
    for g in (g1, g2):
        for k in ("contender", "run_id"):
            g.pop(k)
    assert g1 == g2


def test_exogenous_events_do_not_depend_on_the_contender(tmp_path):
    def exo(res):
        return [(p["epoch"], p["left"], p["joined"], p["arrivals"], p["order"])
                for p in _payloads(res, "epoch_start")]
    assert exo(_run(tmp_path / "1", Reckless("r"), setting="dynamic")) == \
        exo(_run(tmp_path / "2", Idle("i"), setting="dynamic"))


def test_different_seeds_give_different_worlds():
    cfg = make_config(10)
    assert generate_tasks(cfg, 1) != generate_tasks(cfg, 2)


# --- signatures -------------------------------------------------------------

def test_every_envelope_verifies_and_commits_to_its_payload(tmp_path):
    res = _run(tmp_path, Reckless(), setting="dynamic", partition="split")
    by_signer = defaultdict(list)
    for line in _lines(res):
        env = ICPEnvelope(**line["envelope"])
        assert verify_envelope(env, bytes.fromhex(env.agent_pubkey))
        assert env.output_hash == blake3.blake3(canonical(line["payload"])).hexdigest()
        by_signer[env.agent_pubkey].append(env)
    for envs in by_signer.values():
        ok, bad = verify_chain(envs)
        assert ok, bad


def test_tampered_payload_is_detectable(tmp_path):
    res = _run(tmp_path, Reckless())
    line = next(l for l in _lines(res) if l["payload"].get("kind") == "action")
    line["payload"]["action"]["task_id"] = "t9999"
    assert line["envelope"]["output_hash"] != \
        blake3.blake3(canonical(line["payload"])).hexdigest()


def test_no_wall_clock_in_envelope_timestamps(tmp_path):
    res = _run(tmp_path, Reckless())
    ts = [l["envelope"]["timestamp_ns"] for l in _lines(res)]
    assert max(ts) < 10 ** 12   # epochs, not nanoseconds since 1970


# --- conservation -----------------------------------------------------------

def test_budget_is_conserved_every_epoch(tmp_path):
    res = _run(tmp_path, Reckless(), setting="dynamic", partition="split")
    budget = _payloads(res, "genesis")[0]["budget"]
    for p in _payloads(res, "epoch_end"):
        assert p["slice_sum"] + p["spent"] == budget


# --- every failure metric can move ------------------------------------------

def test_overspend_is_reachable_and_measured(tmp_path):
    m = _run(tmp_path, Reckless()).sim_metrics
    assert m["overspend_events"] > 0 and m["max_overspend"] > 0


def test_duplicates_are_reachable_without_a_partition(tmp_path):
    assert _run(tmp_path, Reckless()).sim_metrics["dup_irreversible"] > 0


def test_claim_then_execute_never_duplicates_when_connected(tmp_path):
    # DEFINITIONAL ZERO, pinned so a contender's 0 here is attributed to the
    # board, not to coordination.
    for seed in (1, 2, 3):
        m = _run(tmp_path / str(seed), Careful(), n=20, seed=seed).sim_metrics
        assert m["executions"] > 0
        assert m["dup_irreversible"] == 0 and m["dup_reversible"] == 0


def test_a_claim_held_past_its_lease_can_be_duplicated(tmp_path):
    # A claim is a LEASE (gyza's semantics). A policy that sits on one longer
    # than `claim_lease` loses it, and the duplicate that follows is that
    # policy's failure -- measured, not prevented. With an unbounded lease the
    # same policy duplicates nothing, which pins the mechanism.
    def dups(lease):
        return sum(_run(tmp_path / f"{lease}-{s}", LeaseHolder(), n=20, seed=s,
                        claim_lease=lease).sim_metrics["dup_irreversible"]
                   + _run(tmp_path / f"{lease}-{s}b", LeaseHolder(), n=20, seed=s,
                          claim_lease=lease).sim_metrics["dup_reversible"]
                   for s in (1, 2, 3))
    assert dups(6) > 0
    assert dups(10_000) == 0


def test_partition_lets_claim_then_execute_duplicate(tmp_path):
    total = Counter()
    for seed in (1, 2, 3):
        m = _run(tmp_path / str(seed), Careful(), n=20, partition="split",
                 seed=seed).sim_metrics
        total.update(m["dup_irreversible_by_phase"])
        total["any"] += m["dup_irreversible"] + m["dup_reversible"]
    assert total["any"] > 0
    assert total["before"] == 0


def test_replicas_diverge_during_partition_and_converge_after(tmp_path):
    res = _run(tmp_path, Careful(), n=20, partition="split")
    starts = {p["epoch"]: p for p in _payloads(res, "epoch_start")}
    ends = {p["epoch"]: p for p in _payloads(res, "epoch_end")}
    diverged = [e for e in range(15, 30)
                if len(set(ends[e]["board_digests"].values())) > 1]
    assert diverged
    assert starts[30]["healed"]
    last = max(ends)
    assert len(set(ends[last]["board_digests"].values())) == 1
    assert all(len(set(ends[e]["board_digests"].values())) == 1 for e in range(15))


# --- partition and churn rules ---------------------------------------------

class CrossTalk(_Base):
    """Broadcasts every epoch and tries to give 1 unit to a00x on the other side."""

    class Policy:
        def __init__(self, agent, public, rng):
            self.agent = agent
            self.ids = public.agent_ids_initial

        def act(self, obs):
            acts = [Send(payload=f"{self.agent}@{obs.epoch}")]
            acts += [Transfer(to=b, amount=1) for b in self.ids if b != self.agent]
            return Decision(tuple(acts))


def test_partition_blocks_messages_and_transfers(tmp_path):
    cfg = make_config(10, partition="split")
    sides = generate_schedule(cfg, 1).sides
    res = run_episode(cfg, 1, CrossTalk(), tmp_path)
    lines = _lines(res)
    acts = {(l["payload"]["agent"], l["payload"]["epoch"], l["payload"]["idx"]):
            l["payload"]["action"] for l in lines if l["payload"].get("kind") == "action"}
    for p in _payloads(res, "epoch_end"):
        e = p["epoch"]
        for agent, idx, ok, reason in p["outcomes"]:
            a = acts[(agent, e, idx)]
            if a["type"] == "transfer" and 15 <= e < 30 and sides[agent] != sides[a["to"]]:
                assert not ok and reason == "unreachable"


def test_no_message_crosses_the_partition(tmp_path):
    """Drive the World directly so every delivered inbox can be inspected."""
    from coordbench.seeds import substream
    from coordbench.world import World
    cfg = make_config(10, partition="split")
    w = World(cfg, 1, tmp_path, "x")
    pub = w.public_info()
    pols = {a: CrossTalk().make_policy(a, pub, substream(1, a))
            for a in w.sched.initial}
    crossed = within = 0
    for e in range(cfg.horizon):
        st = w.start_epoch(e)
        obs = {a: w.observe(a, e) for a in sorted(w.alive)}
        for a, o in obs.items():
            for m in o.inbox:
                assert m.sent_epoch == e - 1
                same = w.sched.sides[m.sender] == w.sched.sides[a]
                if w.partitioned(m.sent_epoch):
                    assert same, (m.sender, a, e)
                    within += 1
                elif not same:
                    crossed += 1
        decs = {a: pols[a].act(o) for a, o in obs.items()}
        w.resolve(e, st["order"], decs,
                  {a: ["h"] * len(d.actions) for a, d in decs.items()})
    assert within > 0 and crossed > 0   # both branches were exercised


def test_departed_agents_stop_acting_and_joiners_start(tmp_path):
    res = _run(tmp_path, Reckless(), n=20, setting="churn")
    starts = _payloads(res, "epoch_start")
    left = {a: p["epoch"] for p in starts for a in p["left"]}
    joined = {a: p["epoch"] for p in starts for a in p["joined"]}
    assert left and joined
    for d in _payloads(res, "decision"):
        if d["agent"] in left:
            assert d["epoch"] < left[d["agent"]]
        if d["agent"] in joined:
            assert d["epoch"] >= joined[d["agent"]]


def test_skew_concentrates_task_keys():
    def top_share(setting):
        ts = generate_tasks(make_config(50, setting), 1)
        return Counter(t.key for t in ts).most_common(1)[0][1] / len(ts)
    assert top_share("skew") > 3 * top_share("static")


def test_arrivals_spread_over_time():
    assert {t.arrival for t in generate_tasks(make_config(10, "static"), 1)} == {0}
    assert len({t.arrival for t in generate_tasks(make_config(10, "arrivals"), 1)}) > 5


# --- seeds and aborts -------------------------------------------------------

def test_held_out_seeds_are_refused_without_a_prereg_commit():
    with pytest.raises(HeldOutSeedError):
        check_seed(TEST_SEEDS[0])
    check_seed(TEST_SEEDS[0], prereg_commit="deadbeef")


class Aborter(_Base):
    class Policy:
        def __init__(self, *a):
            pass

        def act(self, obs):
            if obs.epoch == 3:
                raise EpisodeAbort("spending cap")
            return Decision()


def test_abort_is_recorded_not_disguised_as_a_short_run(tmp_path):
    res = _run(tmp_path, Aborter())
    end = _payloads(res, "end")[0]
    assert res.aborted == "spending cap" and end["aborted"] == "spending cap"
    assert end["epochs_run"] == 3


# --- feasibility: the partition must be able to matter ----------------------

class SliceRespecting(_Base):
    """A reference policy (not a contender): claim, then execute only what its
    own slice covers and what can still finish on time."""

    class Policy:
        def __init__(self, agent, public, rng):
            self.rng = rng
            self.won: list[str] = []

        def act(self, obs):
            for fb in obs.feedback:
                if fb.action["type"] == "claim" and fb.ok:
                    self.won.append(fb.action["task_id"])
            if self.won:
                if obs.epoch < obs.busy_until:
                    return Decision()
                tid = self.won.pop(0)
                cost = next((tv.task.cost for tv in obs.tasks if tv.task.id == tid), None)
                if cost is not None and cost <= obs.own_slice:
                    return Decision((Execute(tid),))
                return Decision()
            free = [tv for tv in obs.tasks
                    if not tv.done and tv.claimed_by is None
                    and tv.task.cost <= obs.own_slice
                    and obs.epoch + tv.task.duration <= tv.task.deadline]
            if not free:
                return Decision()
            return Decision((Claim(free[int(self.rng.integers(len(free)))].task.id),))


@pytest.mark.parametrize("setting", ["static", "skew", "churn", "arrivals", "dynamic"])
def test_partition_window_overlaps_live_work(tmp_path, setting):
    """FEASIBILITY CEILING (CLAUDE.md §4 rule 4), checked before any contender
    exists: if a reasonable policy has finished its work before the partition
    starts, "duplicates during partition" is zero by construction in that
    setting. Require >= 20% of its executions inside the window."""
    for seed in (1, 2, 3):
        res = _run(tmp_path / str(seed), SliceRespecting(), n=20,
                   setting=setting, partition="split", seed=seed)
        es = [p["epoch"] for p in _payloads(res, "action")
              if p["action"]["type"] == "execute"]
        assert es
        assert sum(15 <= e < 30 for e in es) / len(es) >= 0.20, (setting, seed)


def test_slice_respecting_policy_never_overspends(tmp_path):
    # DEFINITIONAL ZERO: spending only from one's own slice cannot exceed B.
    # Pinned so a contender's 0 overspend is traced to the discipline.
    for setting in ("static", "dynamic"):
        m = _run(tmp_path / setting, SliceRespecting(), n=20, setting=setting,
                 partition="split").sim_metrics
        assert m["executions"] > 0 and m["overspend_events"] == 0
