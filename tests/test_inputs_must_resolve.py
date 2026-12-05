"""Every declared input must resolve before an action runs -- and retry if not.

Found 2026-12-05: `_gather_inputs` silently skipped an input hash that did not
resolve, while `_complete` still signed it into the envelope's `input_hashes`.
The signed record could say an action read bytes its executor never saw.

The fix refuses BEFORE the executor runs. Failing closed alone would have
traded that for a liveness bug: the runner skipped any refused item until
restart, so a single-agent node would never retry an item whose input
arrived late by gossip. So refusals of this kind -- nothing spent, nothing
signed, usually transient -- retry with capped exponential backoff, and
executor failures keep their old until-restart rule, because retrying a
poisoned item costs a real inference call each time.
"""
from __future__ import annotations

import time

import pytest

from gyza.blackboard import Blackboard
from gyza.runner import InputsUnavailable
from gyza.schema import Artifact
from tests.test_attestation_tier_precondition import _agent, _item, _runner


def _setup(tmp_path, inputs):
    bb = Blackboard(str(tmp_path / "bb.db"))
    r = _runner(tmp_path, _agent(tmp_path, 0), bb)
    ran = []
    r._executor = lambda p, c: (ran.append(len(c["inputs"])), {"text": "ok"})[1]
    item = _item(bb, 0)
    item.input_hashes = list(inputs)
    return bb, r, item, ran


def _put(bb, h):
    bb.store_artifact(Artifact(hash=h, data=b"payload", signature="",
                               signer_pubkey="", parent_hashes=[],
                               timestamp_ns=1))


def test_a_missing_input_is_refused_BEFORE_the_executor_runs(tmp_path):
    bb, r, item, ran = _setup(tmp_path, ["ab" * 32])
    with pytest.raises(InputsUnavailable, match="do not resolve"):
        r._execute(item)
    assert ran == []


def test_a_present_input_runs_and_is_HANDED_to_the_executor(tmp_path):
    bb, r, item, ran = _setup(tmp_path, ["ab" * 32])
    _put(bb, "ab" * 32)
    assert r._execute(item)["output"] == "ok"
    assert ran == [1]


def test_the_read_nothing_sentinel_is_not_an_input(tmp_path):
    """`gyza serve` posts every mock item with input_hashes=["00"*32]
    (cli.py). Treating it as a missing input would defer the whole fleet
    forever."""
    bb, r, item, ran = _setup(tmp_path, ["00" * 32])
    assert r._execute(item)["output"] == "ok"
    assert ran == [0]


def test_backoff_doubles_and_is_capped(monkeypatch):
    import gyza.runner as runner
    from gyza.runner import AgentRunner

    r = AgentRunner.__new__(AgentRunner)
    r._not_ready = {}
    clock = [1000.0]
    monkeypatch.setattr(runner.time, "monotonic", lambda: clock[0])
    delays = []
    for _ in range(12):
        r._defer("x")
        delays.append(r._not_ready["x"][1] - clock[0])
    assert delays[:4] == [2.0, 4.0, 8.0, 16.0]
    assert max(delays) == runner.RETRY_CAP_S


def test_the_LOOP_completes_an_item_whose_input_arrives_late(
        tmp_path, monkeypatch):
    """The liveness half. One runner, one item, input not there yet: it must
    defer, NOT fail -- no failure episode -- and complete once the input
    arrives. Before the backoff, a refused item was skipped until restart."""
    import gyza.runner as runner
    monkeypatch.setattr(runner, "RETRY_BASE_S", 0.05)
    monkeypatch.setattr(runner, "RETRY_CAP_S", 0.2)

    bb = Blackboard(str(tmp_path / "bb.db"))
    r = _runner(tmp_path, _agent(tmp_path, 0), bb)
    r._poll_s = 0.02
    item = _item(bb, 0)
    with bb._conn() as c:
        c.execute("UPDATE work_items SET input_hashes=? WHERE id=?",
                  ('["' + "cd" * 32 + '"]', item.id))
    failures = []
    real_release = r._release
    r._release = lambda it, error: (failures.append(error),
                                    real_release(it, error))[1]
    r.start()
    try:
        deadline = time.monotonic() + 10
        while not r._not_ready and time.monotonic() < deadline:
            time.sleep(0.02)
        assert r._not_ready, "the runner never tried the item"
        assert bb.get_work_item(item.id).completed_at_ns is None
        _put(bb, "cd" * 32)
        while (bb.get_work_item(item.id).completed_at_ns is None
               and time.monotonic() < deadline):
            time.sleep(0.02)
    finally:
        r.stop()
    assert bb.get_work_item(item.id).completed_at_ns is not None, (
        "the input arrived and the item still never ran")
    assert failures == [], "waiting for an input was recorded as a failure"
    assert item.id not in r._not_ready
