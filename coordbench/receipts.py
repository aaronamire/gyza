"""Completion receipts: a grow-only set, with the winner DERIVED from it.

THE DEFECT THIS ANSWERS (WORLD.md §5). gyza's board reconciles a completed
task per replica: `merge_completion_direct` is first-writer-wins and
`merge_claim_direct` refuses completed rows. After a partition in which both
sides executed a task, each replica keeps ITS execution and silently drops
the other. The replicas then disagree about who did the work, forever, and
neither holds the evidence that the work was done twice.

TWO DESIGNS WERE CONSIDERED (research/coordbench/milestones/M0_report.md).

  A. (this module) A G-Set of receipts. Merge is set union. The canonical
     winner of a task is a pure function of the set -- the receipt with the
     least (HLC, envelope hash) -- and the duplicate count is |set| - 1.
     Nothing derived is stored, so nothing derived can disagree with the set.

  B. A min-register for the winner plus a per-replica G-Counter of
     executions. Bounded state, converges, counts duplicates correctly -- and
     discards the loser's receipt, so the count cannot be traced to the
     envelopes that justify it. A count is not a ledger.

A is chosen: it is the append-only / partitioned / derived-not-stored shape
(research/ARCHITECTURAL_PRINCIPLE.md), its price is that state grows with
every execution and is never freed, and it keeps both executions as evidence,
which is the only reason to reconcile attribution at all.

THIS IS NOT IN CORE. It runs beside the benchmark's board replicas and
changes no gyza object, wire format or schema. Moving it into
`gyza/blackboard.py` is a decision for the owner.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Receipt:
    # Field order IS the canonical order: HLC first, then the envelope hash
    # as a total tie-break that every replica computes identically.
    hlc_l: int
    hlc_c: int
    hlc_node: str
    envelope_hash: str
    task_id: str
    executor: str

    def to_list(self) -> list:
        return [self.hlc_l, self.hlc_c, self.hlc_node, self.envelope_hash,
                self.task_id, self.executor]


class ReceiptSet:
    """One replica's receipts. The only mutation is `add`; there is no
    remove and no overwrite."""

    def __init__(self) -> None:
        self._by_task: dict[str, set[Receipt]] = {}

    def add(self, r: Receipt) -> bool:
        s = self._by_task.setdefault(r.task_id, set())
        if r in s:
            return False
        s.add(r)
        return True

    def merge(self, other: "ReceiptSet") -> None:
        for s in other._by_task.values():
            for r in s:
                self.add(r)

    def receipts(self, task_id: str) -> list[Receipt]:
        return sorted(self._by_task.get(task_id, ()))

    def winner(self, task_id: str) -> Receipt | None:
        s = self._by_task.get(task_id)
        return min(s) if s else None

    def duplicates(self, task_id: str) -> int:
        return max(0, len(self._by_task.get(task_id, ())) - 1)

    def tasks(self) -> list[str]:
        return sorted(self._by_task)

    def __len__(self) -> int:
        return sum(len(s) for s in self._by_task.values())

    def all(self) -> list[Receipt]:
        return sorted(r for s in self._by_task.values() for r in s)


def winner_divergence(a: ReceiptSet, b: ReceiptSet) -> int:
    """Tasks whose derived winner differs between two replicas."""
    return sum(1 for t in set(a.tasks()) | set(b.tasks())
               if a.winner(t) != b.winner(t))
