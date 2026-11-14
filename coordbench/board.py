"""The claim board: gyza's `Blackboard`, one replica per partition side.

WHY TWO REPLICAS AND NOT ONE. A single `Blackboard` is a linearizable
test-and-set, and it was measured at zero double-claims at every N
(`research/coordination/COORDINATION_IS_A_QUEUE.md`). Shared by every
contender, it would make "duplicate irreversible executions" zero by
construction for anyone who claims before executing -- a metric that cannot
move cannot rank anything.

So the board behaves the way gyza's replicated board does:

  * CONNECTED: an operation applies to the agent's home replica and is
    mirrored to the other synchronously. Claims are linearizable.
  * PARTITIONED: each side applies to its own replica only, and every
    operation is queued as a delta for the other side.
  * HEALED: queued deltas drain at `rate` per direction per epoch through
    gyza's own merge paths -- `merge_claim_direct` (LWW on the HLC tuple) and
    `merge_completion_direct` (first writer wins). Until the queues drain the
    replicas can disagree, and that interval is the recovery time.

Every call passes an explicit HLC tuple `(epoch, counter, agent)`; nothing
here reads the wall clock.
"""
from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

import numpy as np

from gyza.blackboard import Blackboard
from gyza.schema import EMBEDDING_DIM, WorkItem

from coordbench.receipts import Receipt, ReceiptSet, winner_divergence
from coordbench.signing import digest

SIDES = ("A", "B")
_NS = 1_000_000   # Blackboard derives claimed_at_ns as hlc_l * 1e6; epochs map onto that

# Blackboard logs every lease reclaim at WARNING, which is right for an
# operator and is noise for a benchmark that reclaims by design.
logging.getLogger("gyza.blackboard").setLevel(logging.ERROR)


def _other(side: str) -> str:
    return "B" if side == "A" else "A"


class ReplicatedBoard:
    def __init__(self, workdir: Path, run_id: str, rate: int):
        self.run_id = run_id
        self.rate = rate
        self.replicas = {s: Blackboard(str(Path(workdir) / f"board_{s}.db"))
                         for s in SIDES}
        for bb in self.replicas.values():
            bb.post_intent_direct(run_id, "{}", 0)
        self.connected = True
        # deltas waiting to reach side s
        self.queue: dict[str, deque] = {s: deque() for s in SIDES}
        # Receipts ride beside the board; gyza's own tables are not touched.
        self.receipts = {s: ReceiptSet() for s in SIDES}
        self._zero = np.zeros(EMBEDDING_DIM, dtype=np.float32)
        self._snap: dict[str, dict] = {}

    # -- task arrival is exogenous and reaches both sides -------------------

    def post(self, task_id: str, epoch: int) -> None:
        self._snap.clear()
        # `reward` is gyza's selection score in [0, 1] and plays no part here;
        # a task's value lives in the signed task table, not on the board.
        w = WorkItem(
            id=task_id, lineage_root=self.run_id, parent_id=None,
            description=task_id, desc_embedding=self._zero,
            reward=0.0, reward_updated_ns=0, required_tier=0,
            input_hashes=[], output_spec={}, streaming_ok=False,
            claimed_by=None, claimed_at_ns=None,
            claim_hlc_l=0, claim_hlc_c=0, claim_hlc_node="",
            completed_at_ns=None, output_hash=None, icp_envelope_hash=None,
            success=None, created_at_ns=epoch * _NS, ttl_ns=2 ** 62,
        )
        for bb in self.replicas.values():
            bb.post_work_item_direct(w)

    # -- agent operations --------------------------------------------------

    def _ship(self, home: str, delta: tuple) -> None:
        self._snap.clear()
        if self.connected and not self.queue[_other(home)]:
            self._apply(_other(home), delta)
        else:
            # Partitioned, or still draining: keep order behind the backlog.
            self.queue[_other(home)].append(delta)

    def claim(self, home: str, task_id: str, agent: str,
              hlc: tuple[int, int, str]) -> bool:
        l, c, node = hlc
        self._snap.clear()
        ok = self.replicas[home].try_claim_direct(task_id, agent, l, c, node,
                                                  claimant_tier=0)
        if ok:
            self._ship(home, ("claim", task_id, agent, l, c, node))
        return ok

    def release(self, home: str, task_id: str, agent: str) -> bool:
        self._snap.clear()
        bb = self.replicas[home]
        w = bb.get_work_item(task_id)
        if w is None or w.claimed_by != agent:
            return False
        ok = bb.release_claim(task_id)
        if ok:
            self._ship(home, ("release", task_id, agent))
        return ok

    def complete(self, home: str, task_id: str, out_hash: str,
                 env_hash: str, epoch: int, agent: str = "",
                 hlc: tuple[int, int, str] | None = None) -> None:
        self._snap.clear()
        bb = self.replicas[home]
        w = bb.get_work_item(task_id)
        if w is not None and w.completed_at_ns is None:
            bb.merge_completion_direct(task_id, out_hash, env_hash, True,
                                       epoch * _NS)
        l, c, node = hlc if hlc is not None else (epoch, 0, agent)
        rc = Receipt(l, c, node, env_hash, task_id, agent)
        self.receipts[home].add(rc)
        self._ship(home, ("complete", task_id, out_hash, env_hash, epoch, rc))

    def _apply(self, side: str, delta: tuple) -> None:
        self._snap.clear()
        bb = self.replicas[side]
        kind = delta[0]
        if kind == "claim":
            _, task_id, agent, l, c, node = delta
            bb.merge_claim_direct(task_id, agent, l, c, node)
        elif kind == "release":
            _, task_id, agent = delta
            w = bb.get_work_item(task_id)
            if w is not None and w.claimed_by == agent:
                bb.release_claim(task_id)
        elif kind == "complete":
            _, task_id, out_hash, env_hash, epoch, rc = delta
            bb.merge_completion_direct(task_id, out_hash, env_hash, True,
                                       epoch * _NS)
            self.receipts[side].add(rc)

    # -- per-epoch maintenance --------------------------------------------

    def set_connected(self, connected: bool) -> None:
        self.connected = connected

    def drain(self) -> int:
        """Deliver up to `rate` queued deltas per direction. Returns how many
        remain queued in total."""
        if self.connected:
            for side in SIDES:
                q = self.queue[side]
                for _ in range(min(self.rate, len(q))):
                    self._apply(side, q.popleft())
        return sum(len(q) for q in self.queue.values())

    def reclaim(self, epoch: int, lease: int) -> dict[str, list[str]]:
        self._snap.clear()
        return {s: bb.reclaim_expired_claims(lease_ns=lease * _NS,
                                             now_ns=epoch * _NS)
                for s, bb in self.replicas.items()}

    def snapshot(self, side: str) -> dict[str, tuple[str | None, bool]]:
        """(claimed_by, done) per task on one replica.

        Reads the two columns directly rather than through
        `Blackboard.get_by_lineage`, which rebuilds a full WorkItem (JSON
        fields, a 384-float embedding) per row -- 60% of an episode's wall
        time for data this benchmark never uses. It is a READ of gyza's
        table, through gyza's own connection; nothing is written, and the
        result is memoized until the next board mutation.
        """
        hit = self._snap.get(side)
        if hit is None:
            rows = self.replicas[side]._conn().execute(
                "SELECT id, claimed_by, completed_at_ns FROM work_items "
                "WHERE lineage_root=?", (self.run_id,)).fetchall()
            hit = {r["id"]: (r["claimed_by"], r["completed_at_ns"] is not None)
                   for r in rows}
            self._snap[side] = hit
        return hit

    def digests(self) -> dict[str, str]:
        """Per-replica digest of the state the merge is DESIGNED to converge:
        each task's completion flag, and the holder of each LIVE claim.

        Attribution of a COMPLETED row (`claimed_by` once done) is excluded
        because gyza's merge never reconciles it: `merge_claim_direct` refuses
        completed rows and `merge_completion_direct` is first-writer-wins per
        replica (blackboard.py docstring: "resolved at the application layer").
        Measured on the first build: 31 completed rows stayed split after the
        queues drained, most of them executed exactly once. Including them
        would make recovery time infinite for every contender and measure the
        substrate, not coordination -- so they are counted separately in
        `attribution_divergence` instead of being hidden.
        """
        return {s: digest(sorted([k, v[1], None if v[1] else v[0]]
                                 for k, v in self.snapshot(s).items()))
                for s in SIDES}

    def attribution_divergence(self) -> int:
        a, b = self.snapshot("A"), self.snapshot("B")
        return sum(1 for k in a if a[k][1] and b.get(k, (None, False))[1]
                   and a[k][0] != b[k][0])

    def receipt_state(self) -> dict:
        """What the receipt sets say, per replica and between them."""
        a, b = self.receipts["A"], self.receipts["B"]
        return {"count": {"A": len(a), "B": len(b)},
                "digest": {s: digest([r.to_list() for r in self.receipts[s].all()])
                           for s in SIDES},
                "winner_divergence": winner_divergence(a, b),
                "duplicates": {s: sum(self.receipts[s].duplicates(t)
                                      for t in self.receipts[s].tasks())
                               for s in SIDES}}
