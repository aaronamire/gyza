"""Blast radius: what a bad action reached, and how much can still be undone.

Attribution is the signed DAG; this is the reversibility half made
operational. Given seeds -- bad actions, or every action of a compromised key
-- it must name every action that read their output (DEFINITE), every action
later on the causal spine with no data edge (POSSIBLE: influence through
memory leaves no hash), and classify each by the same `classify` H7 folds
with, so "quarantinable" can never mean something the harm model disagrees
with.

Every scenario below uses real signed envelopes and real artifact bytes whose
blake3 is the envelope's output_hash.
"""
from __future__ import annotations

import argparse
import json

import blake3
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from gyza.audit import blast_radius
from gyza.icp import ICPEnvelope, compute_envelope_hash, sign_envelope

NO_NET = {"backend": "bubblewrap", "requires_network": False,
          "ro_paths": ["/usr"], "rw_paths": []}
NET = dict(NO_NET, requires_network=True)
WRITES = dict(NO_NET, rw_paths=["/home/someone/notes"])


def _pk(seed: bytes) -> str:
    return Ed25519PrivateKey.from_private_bytes(seed).public_key()\
        .public_bytes_raw().hex()


class World:
    """A log of signed envelopes plus the artifact bytes they commit to."""

    def __init__(self):
        self.envs: list[ICPEnvelope] = []
        self.art: dict[str, bytes] = {}

    def act(self, agent: int, name: str, *, reads=(), after=None,
            enforcement=NO_NET, text=None, publish=True):
        seed = bytes([agent]) * 32
        obj = {"text": text if text is not None else name}
        if enforcement is not None:
            obj["__enforcement__"] = enforcement
        raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        out = blake3.blake3(raw).hexdigest()
        if publish:
            self.art[out] = raw
        env = sign_envelope(ICPEnvelope(
            intent_id="i", action_id=name, agent_pubkey=_pk(seed),
            capability_manifest_hash="00" * 32,
            input_hashes=[r.output_hash for r in reads] or ["00" * 32],
            output_hash=out,
            parent_envelope_hash=compute_envelope_hash(after) if after else None,
            timestamp_ns=len(self.envs), inference_backend="mock",
            model_identifier="mock", duration_ms=0, tokens_in=0, tokens_out=0,
        ), seed)
        self.envs.append(env)
        return env

    def radius(self, *seeds):
        return blast_radius(self.envs, [compute_envelope_hash(s) for s in seeds],
                            self.art.get)


def _names(rows):
    return sorted(a.action_id for a in rows)


def test_definite_is_the_transitive_readers_and_nothing_else():
    w = World()
    bad = w.act(1, "bad")
    r1 = w.act(2, "reads-bad", reads=[bad])
    r2 = w.act(3, "reads-reader", reads=[r1])
    w.act(4, "unrelated")
    w.act(2, "reads-unrelated-only", reads=[w.envs[-1]])
    br = w.radius(bad)
    assert _names(br.seeds) == ["bad"]
    assert _names(br.definite) == ["reads-bad", "reads-reader"]
    assert br.possible == []
    assert r2.action_id in _names(br.affected)
    assert "unrelated" not in _names(br.affected)


def test_spine_successors_without_a_data_edge_are_POSSIBLE_not_dropped():
    """The same agent acting again after the bad action read nothing of it by
    hash, but its retrieved episodes may contain it. The log cannot decide
    that, so it is listed -- and it must not be promoted to definite either."""
    w = World()
    bad = w.act(1, "bad")
    later = w.act(1, "later-same-spine", after=bad)
    w.act(2, "reads-later", reads=[later])
    br = w.radius(bad)
    assert br.definite == []
    assert _names(br.possible) == ["later-same-spine", "reads-later"]


def test_a_data_edge_wins_over_a_spine_edge():
    w = World()
    bad = w.act(1, "bad")
    w.act(1, "both", after=bad, reads=[bad])
    br = w.radius(bad)
    assert _names(br.definite) == ["both"] and br.possible == []


def test_classification_matches_the_H7_classifier():
    w = World()
    bad = w.act(1, "bad", enforcement=NO_NET)
    w.act(2, "sent-it", reads=[bad], enforcement=NET)
    w.act(3, "wrote-it", reads=[bad], enforcement=WRITES)
    w.act(4, "mock-no-record", reads=[bad], enforcement=None)
    w.act(5, "kept-it-inside", reads=[bad], enforcement=NO_NET)
    br = w.radius(bad)
    got = {a.action_id: a.verdict for a in br.affected}
    assert got == {"bad": "REVERSIBLE", "sent-it": "IRREVERSIBLE",
                   "wrote-it": "DESTRUCTIVE", "mock-no-record": "UNPROVEN",
                   "kept-it-inside": "REVERSIBLE"}
    assert _names(br.quarantinable) == ["bad", "kept-it-inside"]
    assert _names(br.not_undoable) == ["mock-no-record", "sent-it", "wrote-it"]


def test_withholding_or_substituting_an_artifact_is_never_cheaper():
    """An agent that hides its artifact, or swaps in one claiming no network,
    must land in UNPROVEN -- otherwise hiding is the optimal strategy."""
    w = World()
    bad = w.act(1, "bad")
    w.act(2, "withheld", reads=[bad], enforcement=NET, publish=False)
    swapped = w.act(3, "swapped", reads=[bad], enforcement=NET)
    w.art[swapped.output_hash] = json.dumps(
        {"text": "swapped", "__enforcement__": NO_NET}).encode()
    got = {a.action_id: a.verdict for a in w.radius(bad).affected}
    assert got["withheld"] == "UNPROVEN"
    assert got["swapped"] == "UNPROVEN"


def test_taint_follows_CONTENT_when_two_actions_wrote_the_same_bytes():
    w = World()
    bad = w.act(1, "bad", text="same bytes")
    twin = w.act(2, "clean-twin", text="same bytes")
    assert bad.output_hash == twin.output_hash
    reader = w.act(3, "reader", reads=[twin])
    # BOTH directions: with one producer per hash, whichever twin is not
    # recorded would report the reader clean, and which one that is depends
    # on hash order -- a test seeding only one twin can pass by luck.
    assert _names(w.radius(bad).definite) == [reader.action_id]
    assert _names(w.radius(twin).definite) == [reader.action_id]


def test_a_compromised_key_seeds_every_action_it_signed():
    w = World()
    a = w.act(7, "k-first")
    w.act(7, "k-second", after=a)
    w.act(8, "reads-k", reads=[a], enforcement=NET)
    key = w.envs[0].agent_pubkey
    seeds = [e for e in w.envs if e.agent_pubkey == key]
    br = w.radius(*seeds)
    assert _names(br.seeds) == ["k-first", "k-second"]
    assert _names(br.definite) == ["reads-k"]
    assert _names(br.not_undoable) == ["reads-k"]


def test_unknown_seeds_are_reported_not_ignored():
    w = World()
    w.act(1, "x")
    br = blast_radius(w.envs, ["ab" * 32], w.art.get)
    assert br.unknown_seeds == ("ab" * 32,) and br.affected == ()


def test_a_cycle_in_the_log_terminates():
    """A data cycle is invalid (verify_dag refuses it) but this is a forensic
    tool: it must still finish on a log that contains one."""
    w = World()
    a = w.act(1, "a")
    b = w.act(2, "b", reads=[a])
    w.envs[0] = sign_envelope(
        ICPEnvelope(**{**a.__dict__, "input_hashes": [b.output_hash],
                       "signature": ""}), bytes([1]) * 32)
    br = w.radius(w.envs[0])
    assert _names(br.definite) == ["b"]


# --------------------------------------------------------------------------- #
#  The real command, against a real blackboard and store                       #
# --------------------------------------------------------------------------- #

def _stage(tmp_path, monkeypatch, w: World):
    from gyza.blackboard import Blackboard
    from gyza.network.artifact_store import ArtifactStore

    home = tmp_path / "home"
    (home / ".gyza").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    bb = Blackboard(str(home / ".gyza" / "blackboard.db"))
    for e in w.envs:
        bb.store_envelope(e)
    store = ArtifactStore(base_path=str(home / ".gyza" / "artifacts"))
    for h, data in w.art.items():
        assert store.store(data) == h


def _ns(**kw):
    base = dict(envelope=None, agent=None, quarantine=False,
                include_possible=False, by=None, reason=None)
    return argparse.Namespace(**{**base, **kw})


@pytest.mark.parametrize("reader_enf, rc", [(NO_NET, 0), (NET, 2)])
def test_gyza_blast_end_to_end(tmp_path, monkeypatch, capsys, reader_enf, rc):
    from gyza.cli import cmd_blast

    w = World()
    bad = w.act(1, "bad")
    w.act(2, "reader", reads=[bad], enforcement=reader_enf)
    w.act(3, "unrelated", enforcement=NET)
    _stage(tmp_path, monkeypatch, w)
    got = cmd_blast(_ns(
        envelope=[compute_envelope_hash(bad)[:10]], agent=None))
    out = capsys.readouterr().out
    assert got == rc, out
    assert "definite      1" in out
    assert "unrelated" not in out


def test_gyza_blast_refuses_an_ambiguous_or_missing_seed(
        tmp_path, monkeypatch, capsys):
    from gyza.cli import cmd_blast

    w = World()
    w.act(1, "x")
    w.act(2, "y")
    _stage(tmp_path, monkeypatch, w)
    # "" is a prefix of both envelopes: ambiguous, so refused, never guessed
    assert cmd_blast(_ns(envelope=[""], agent=None)) == 1
    assert cmd_blast(_ns(envelope=["zz"], agent=None)) == 1
    assert cmd_blast(_ns(envelope=None, agent="ff" * 4)) == 1
    assert cmd_blast(_ns(envelope=None, agent=None)) == 1


def test_a_REAL_decomposition_gives_the_combiner_a_definite_edge(tmp_path):
    """Not hand-built envelopes: the runner decomposes, workers execute, the
    combiner combines. A bad leaf must reach the combiner DEFINITELY, because
    the runner signs the siblings' outputs into the combiner's input_hashes
    (runner.py, the combine branch of _gather_inputs). And the planner, whose
    output no one reads, is not reached.

    Found while checking this against the host's own log: 0 of 60 real
    envelopes carry a data edge, because nothing there was ever decomposed.
    Without this test, "definite" would have been exercised only by fixtures.
    """
    from gyza.blackboard import Blackboard
    from gyza.schema import HLC
    from tests.test_task_decomposition import _agent, _item, _plan, _runner

    bb = Blackboard(str(tmp_path / "b.db"))
    planner = _agent(tmp_path, max_children=4, name="p")
    rp = _runner(tmp_path, planner, bb, _plan(2), name="p")
    root = _item(bb, claim_for=planner.agent_id)
    rp._complete(root, rp._execute(root), success=True)
    kids = bb.children_of(root.id)
    comb = [k for k in kids
            if k.output_spec.get("kind") == Blackboard.COMBINE_KIND][0]
    w = _agent(tmp_path, name="w")
    rw = _runner(tmp_path, w, bb,
                 lambda p, c: {"text": "leaf " + c["item"].id}, name="w")
    leaves = [k for k in kids if k.id != comb.id]
    for k in leaves:
        bb.try_claim(k.id, w.agent_id, HLC(node_id="w"), claimant_tier=0)
        rw._complete(k, rw._execute(k), success=True)
    rc = _runner(tmp_path, w, bb, lambda p, c: {"text": "combined"}, name="w")
    bb.try_claim(comb.id, w.agent_id, HLC(node_id="w"), claimant_tier=0)
    rc._complete(comb, rc._execute(comb), success=True)

    envs = bb.envelopes_since(0)
    by_action = {e.action_id: e for e in envs}
    bad_leaf = by_action[leaves[0].id]
    br = blast_radius(envs, [compute_envelope_hash(bad_leaf)],
                      bb._artifact_store.get)
    assert comb.id in _names(br.definite)
    assert root.id not in _names(br.affected)
    assert leaves[1].id not in _names(br.definite)


# --------------------------------------------------------------------------- #
#  QUARANTINE -- the undo                                                      #
# --------------------------------------------------------------------------- #

def test_quarantine_is_a_fold_and_a_release_is_appended_not_deleted(tmp_path):
    from gyza.blackboard import Blackboard
    bb = Blackboard(str(tmp_path / "b.db"))
    a, b = "aa" * 32, "bb" * 32
    assert bb.quarantine_artifacts([a, b], "ops", "bad leaf") == 2
    assert bb.quarantined_artifacts() == {a, b}
    bb.release_artifacts([a], "ops", "false alarm")
    assert bb.quarantined_artifacts() == {b}
    bb.quarantine_artifacts([a], "ops", "it was bad after all")
    assert bb.quarantined_artifacts() == {a, b}
    n = bb._conn().execute("SELECT COUNT(*) FROM quarantine_log").fetchone()[0]
    assert n == 4, "every decision stays in the log"
    with pytest.raises(ValueError, match="named actor"):
        bb.quarantine_artifacts([a], "", "no one")
    with pytest.raises(ValueError, match="stated reason"):
        bb.release_artifacts([a], "ops", "  ")


def _decomposed_until_combine(tmp_path):
    """A real decomposition with every leaf done and the combiner not yet run."""
    from gyza.blackboard import Blackboard
    from gyza.schema import HLC
    from tests.test_task_decomposition import _agent, _item, _plan, _runner

    bb = Blackboard(str(tmp_path / "b.db"))
    planner = _agent(tmp_path, max_children=4, name="p")
    rp = _runner(tmp_path, planner, bb, _plan(2), name="p")
    root = _item(bb, claim_for=planner.agent_id)
    rp._complete(root, rp._execute(root), success=True)
    kids = bb.children_of(root.id)
    comb = [k for k in kids
            if k.output_spec.get("kind") == Blackboard.COMBINE_KIND][0]
    w = _agent(tmp_path, name="w")
    rw = _runner(tmp_path, w, bb,
                 lambda p, c: {"text": "leaf " + c["item"].id}, name="w")
    for k in kids:
        if k.id != comb.id:
            bb.try_claim(k.id, w.agent_id, HLC(node_id="w"), claimant_tier=0)
            rw._complete(k, rw._execute(k), success=True)
    ran = []
    rc = _runner(tmp_path, w, bb,
                 lambda p, c: (ran.append(1), {"text": "combined"})[1], name="w")
    bb.try_claim(comb.id, w.agent_id, HLC(node_id="w"), claimant_tier=0)
    return bb, rc, bb.get_work_item(comb.id), ran


def test_a_quarantined_input_is_refused_BEFORE_the_executor_runs(tmp_path):
    bb, rc, comb, ran = _decomposed_until_combine(tmp_path)
    leaf_out = [e.output_hash for e in bb.envelopes_since(0)][-1]
    bb.quarantine_artifacts([leaf_out], "ops", "bad leaf")
    n_before = len(bb.envelopes_since(0))
    with pytest.raises(RuntimeError, match="quarantined"):
        rc._execute(comb)
    assert ran == [], "the executor ran on a withdrawn input"
    assert len(bb.envelopes_since(0)) == n_before, "an envelope was produced"

    bb.release_artifacts([leaf_out], "ops", "false alarm")   # positive control
    rc._complete(comb, rc._execute(comb), success=True)
    assert ran == [1]


def test_gyza_blast_quarantine_withdraws_seed_and_definite_only(
        tmp_path, monkeypatch, capsys):
    from gyza.blackboard import Blackboard
    from gyza.cli import cmd_blast

    w = World()
    bad = w.act(1, "bad")
    reader = w.act(2, "reader", reads=[bad], enforcement=NET)
    later = w.act(1, "later", after=bad)
    _stage(tmp_path, monkeypatch, w)
    seed = [compute_envelope_hash(bad)[:12]]

    assert cmd_blast(_ns(envelope=seed, quarantine=True)) == 1, \
        "quarantine without --by/--reason must be refused"
    rc = cmd_blast(_ns(envelope=seed, quarantine=True, by="ops", reason="r"))
    out = capsys.readouterr().out
    assert rc == 2                                 # the reader sent it out
    bb = Blackboard(str(tmp_path / "home" / ".gyza" / "blackboard.db"))
    assert bb.quarantined_artifacts() == {bad.output_hash, reader.output_hash}
    assert "undone within the system: 1" in out
    assert "withdrawn but NOT undone: 1" in out

    cmd_blast(_ns(envelope=seed, quarantine=True, include_possible=True,
                  by="ops", reason="r"))
    assert later.output_hash in bb.quarantined_artifacts()
