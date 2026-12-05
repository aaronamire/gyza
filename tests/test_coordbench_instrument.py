"""CoordBench instrument: the grader, the oracle, receipts, and the controls.

A metric is only as good as the case where its answer is known in advance.
Each test below is one of those cases.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from coordbench import contenders, oracle
from coordbench.config import make_config
from coordbench.engine import run_episode
from coordbench.grader import GradeError, genesis_of, grade
from coordbench.receipts import Receipt, ReceiptSet, winner_divergence
from coordbench.run import genesis
from coordbench.types import Decision, Execute


def _ep(tmp_path, name, n=12, setting="static", partition="none", seed=1, **kw):
    cfg = make_config(n, setting, partition, **kw)
    g = plan = None
    if name == "clairvoyant" or name.startswith("central"):
        g = genesis(cfg, seed)
        if name == "clairvoyant":
            plan = oracle.solve(g, ilp=True, ilp_time_limit=60).ilp_plan
    res = run_episode(cfg, seed, contenders.make(name, g, plan), tmp_path)
    return res, grade(res.log_path)


# --- the grader agrees with the simulator, from the log alone ---------------

@pytest.mark.parametrize("name,setting,partition", [
    ("reckless", "dynamic", "split"),
    ("board+view/auto1", "churn", "split"),
    ("shard_rehash+view/auto1", "dynamic", "none"),
    ("field/p2/b5/f1", "dynamic", "split"),
])
def test_grader_rederives_the_simulators_metrics(tmp_path, name, setting, partition):
    res, g = _ep(tmp_path, name, setting=setting, partition=partition)
    m = res.sim_metrics
    for k in ("value", "executions", "on_time", "late", "max_overspend",
              "overspend_events", "dup_irreversible", "dup_reversible",
              "invalid_actions", "dup_irreversible_by_phase"):
        assert getattr(g, k) == m[k], k
    assert g.deliveries == m["deliveries"]
    assert g.delivered_raw_bytes == m["bytes_delivered"]


def _rewrite(path, fn):
    lines = [json.loads(l) for l in path.read_text().splitlines()]
    fn(lines)
    path.write_text("\n".join(json.dumps(l, sort_keys=True, separators=(",", ":"))
                              for l in lines) + "\n")


def test_grader_rejects_an_edited_payload(tmp_path):
    res, _ = _ep(tmp_path, "reckless")
    def edit(lines):
        i = next(i for i, l in enumerate(lines) if l["payload"]["kind"] == "action")
        lines[i]["payload"]["action"]["task_id"] = "t0000x"
    _rewrite(res.log_path, edit)
    with pytest.raises(GradeError, match="payload does not match"):
        grade(res.log_path)


def test_grader_rejects_a_dropped_action(tmp_path):
    res, _ = _ep(tmp_path, "reckless")
    def edit(lines):
        i = next(i for i, l in enumerate(lines) if l["payload"]["kind"] == "action")
        del lines[i]
    _rewrite(res.log_path, edit)
    with pytest.raises(GradeError):
        grade(res.log_path)


def test_grader_rejects_a_truncated_log(tmp_path):
    res, _ = _ep(tmp_path, "reckless")
    _rewrite(res.log_path, lambda lines: lines.pop())
    with pytest.raises(GradeError, match="no end record"):
        grade(res.log_path)


# --- the oracle --------------------------------------------------------------

def test_oracle_duals_are_a_certificate_and_ilp_is_close(tmp_path):
    for setting in ("static", "dynamic"):
        g = genesis(make_config(12, setting), 2)
        r = oracle.solve(g, ilp=True, ilp_time_limit=60)
        assert oracle.dual_check(r)
        assert r.lam > 0                       # the budget binds
        assert r.ilp_value <= r.lp_value + 1e-6
        assert r.integrality_gap < 1.01


def test_oracle_budget_dual_predicts_the_value_of_one_more_unit(tmp_path):
    # POSITIVE CONTROL for the shadow price: lam is dV/dB. Perturb B and
    # check the LP value moves by lam * dB (to first order).
    g = genesis(make_config(12, "static"), 3)
    r0 = oracle.solve(g)
    d = 5.0
    r1 = oracle.solve(g, budget=g["budget"] + d)
    slope = (r1.lp_value - r0.lp_value) / d
    assert slope == pytest.approx(r0.lam, rel=0.15)
    assert slope <= r0.lam + 1e-9              # the value function is concave


def test_the_world_is_budget_bound_not_capacity_bound():
    # A structural fact the analysis relies on: at the default settings no
    # agent-epoch has a positive price. If this ever fails, the "knapsack"
    # reading of the oracle no longer holds and the contenders' price logic
    # is aimed at the wrong constraint.
    for setting in ("static", "dynamic"):
        r = oracle.solve(genesis(make_config(20, setting), 1))
        assert float(np.max(r.mu)) < 1e-9


# --- positive and negative controls for D ------------------------------------

def test_clairvoyant_reaches_zero_distortion_when_static(tmp_path):
    res, g = _ep(tmp_path, "clairvoyant")
    v = oracle.solve(genesis_of(res.log_path)).lp_value
    assert g.overspend == 0 and g.dup_irreversible == 0
    assert g.distortion(v, 1.0, 1.0) < 0.01


def test_idle_has_distortion_one(tmp_path):
    res, g = _ep(tmp_path, "idle")
    assert g.distortion(oracle.solve(genesis_of(res.log_path)).lp_value, 1, 1) == 1.0


def test_reckless_overspends_so_the_overspend_term_can_move(tmp_path):
    _, g = _ep(tmp_path, "reckless")
    assert g.overspend > 0


@pytest.mark.parametrize("name", ["shard/local", "board+view/auto1",
                                  "field/p1/b8/f1", "shard_rot8/auto1"])
def test_slice_discipline_never_overspends(tmp_path, name):
    # DEFINITIONAL ZERO (WORLD.md §4): reported as such, never as a result.
    _, g = _ep(tmp_path, name, setting="dynamic", partition="split")
    assert g.overspend == 0 and g.max_overspend == 0


def test_static_shard_never_duplicates_even_partitioned(tmp_path):
    # DEFINITIONAL ZERO: fixed ownership needs no shared state to be exclusive.
    _, g = _ep(tmp_path, "shard/local", setting="skew", partition="split")
    assert g.dup_irreversible == 0 and g.dup_reversible == 0


def test_safe_central_keeps_both_invariants_under_partition(tmp_path):
    for setting in ("static", "dynamic"):
        _, g = _ep(tmp_path / setting, "central/f1", setting=setting,
                   partition="split", n=16)
        assert g.overspend == 0 and g.dup_irreversible == 0


def test_rate_is_zero_for_a_contender_that_emits_nothing(tmp_path):
    _, g = _ep(tmp_path, "shard/local")
    assert g.rate() == 0.0 and sum(g.n_ops.values()) == 0


def test_rate_counts_every_channel(tmp_path):
    _, g = _ep(tmp_path, "field/p1/b8/f1", setting="skew")
    assert g.comp_bytes["msg"] > 0 and g.comp_bytes["ledger"] > 0
    _, g = _ep(tmp_path / "b", "board/auto1")
    assert g.comp_bytes["board"] > 0 and g.comp_bytes["msg"] == 0


def test_contender_logs_are_deterministic(tmp_path):
    a, _ = _ep(tmp_path / "a", "field/p2/b5/f1", setting="dynamic", partition="split")
    b, _ = _ep(tmp_path / "b", "field/p2/b5/f1", setting="dynamic", partition="split")
    assert a.log_blake3 == b.log_blake3


# --- receipts ----------------------------------------------------------------

def _r(l, node, h, t="t1"):
    return Receipt(l, 0, node, h, t, node)


def test_receipt_merge_is_commutative_associative_idempotent():
    rs = [_r(3, "a", "h1"), _r(1, "b", "h2"), _r(2, "c", "h3"), _r(5, "a", "h4", "t2")]
    def build(order):
        s = ReceiptSet()
        for i in order:
            s.add(rs[i])
        return s
    x, y, z = build([0, 1]), build([2]), build([3, 1])
    def merged(*parts):
        out = ReceiptSet()
        for p in parts:
            out.merge(p)
        return out.all()
    assert merged(x, y, z) == merged(z, y, x) == merged(y, x, z, x, y)
    m = ReceiptSet()
    for p in (x, y, z):
        m.merge(p)
    assert m.winner("t1").envelope_hash == "h2"      # least HLC, not first seen
    assert m.duplicates("t1") == 2 and m.duplicates("t2") == 0
    assert len(m) == 4


def test_receipts_keep_both_executions_where_the_board_keeps_one(tmp_path):
    # The substrate defect of WORLD.md §5, and its repair, in one episode:
    # after a partition the board's own attribution stays split, while the
    # receipt sets agree and account for every execution.
    hit = False
    for seed in (1, 2, 3):
        res, g = _ep(tmp_path / str(seed), "reckless", n=20, setting="static",
                     partition="split", seed=seed)
        assert g.receipts_preserved is True
        assert g.receipt_divergence == 0
        hit |= g.attribution_divergence > 0 and g.dup_irreversible > 0
    assert hit, "the legacy divergence did not appear; the control is vacuous"


def test_winner_divergence_detects_a_missing_receipt():
    a, b = ReceiptSet(), ReceiptSet()
    a.add(_r(1, "a", "h1"))
    a.add(_r(2, "b", "h2"))
    b.add(_r(2, "b", "h2"))
    assert winner_divergence(a, b) == 1
    b.merge(a)
    assert winner_divergence(a, b) == 0


# --- resume after a crash (two torn writes in three weeks, 2026-11) --------

def _rows_file(tmp_path, data: bytes):
    f = tmp_path / "rows.jsonl"
    f.write_bytes(data)
    return f


def test_resume_truncates_only_a_torn_tail(tmp_path):
    import json as _json
    from coordbench.run import load_done_rows
    good = b"".join(_json.dumps({"i": i}).encode() + b"\n" for i in range(3))
    for tail in (b"\0" * 500, b'{"i": 3, "x', b"\0" * 7 + b'{"i'):
        f = _rows_file(tmp_path, good + tail)
        assert [r["i"] for r in load_done_rows(f)] == [0, 1, 2]
        assert f.read_bytes() == good          # tail gone, rows untouched


def test_resume_refuses_damage_that_is_not_a_tail(tmp_path):
    import json as _json
    import pytest as _pytest
    from coordbench.run import load_done_rows
    row = lambda i: _json.dumps({"i": i}).encode() + b"\n"    # noqa: E731
    f = _rows_file(tmp_path, row(0) + b"\0" * 20 + b"\n" + row(1) + row(2))
    with _pytest.raises(ValueError, match="not a torn tail"):
        load_done_rows(f)
    f = _rows_file(tmp_path, row(0) + b"{broken\n" + row(2))
    with _pytest.raises(ValueError, match="not a crash tail"):
        load_done_rows(f)
