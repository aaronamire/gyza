"""A -- actions per human decision -- measured from the logs that exist.

research/planetary/ found A to be the binding term of N <= H*A/[(1-p)(1-c)]
and nothing measured it. These pin the edge that matters most: with no human
decision A is UNDEFINED, never infinite, because an infinite A would read as
perfect amortization when no human was involved at all.
"""
from __future__ import annotations

from gyza.containment.review import HALT, RESUME, ReviewQueue, amortization


def _queue(tmp_path):
    return ReviewQueue(str(tmp_path / "review.db"))


def _decide(q, decision, at_ns, monkeypatch):
    import gyza.containment.review as review
    e = q.escalate("H6_unsupervised_actions", 10, 10, "cadence")
    monkeypatch.setattr(review.time, "time_ns", lambda: at_ns)
    q.resolve(e.record_id, "a reviewer", decision, "looked at it")
    monkeypatch.undo()


def test_no_decision_means_UNDEFINED_and_everything_uncovered(tmp_path):
    a = amortization(_queue(tmp_path), [1, 2, 3])
    assert a.actions_per_decision is None
    assert (a.decisions, a.covered, a.uncovered) == (0, 0, 3)


def test_covered_is_up_to_the_LATEST_decision(tmp_path, monkeypatch):
    q = _queue(tmp_path)
    _decide(q, RESUME, 100, monkeypatch)
    _decide(q, HALT, 300, monkeypatch)       # a HALT is a human decision too
    a = amortization(q, [50, 100, 200, 300, 301, 400])
    assert (a.decisions, a.covered, a.uncovered) == (2, 4, 2)
    assert a.actions_per_decision == 2.0


def test_no_actions(tmp_path, monkeypatch):
    q = _queue(tmp_path)
    _decide(q, RESUME, 5, monkeypatch)
    a = amortization(q, [])
    assert (a.actions, a.covered, a.actions_per_decision) == (0, 0, 0.0)
