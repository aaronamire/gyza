# M0 — hygiene and freeze

2026-11-11. Goal: a trustworthy instrument. **Recommendation: continue**, with
one ask-human item (moving receipts into core) and one item not done (a
tagged release).

## What existed at the start

`coordbench/` held the Phase 1 world (27 tests) and nothing else: no grader,
no contender, no oracle, no preregistration. The program document speaks of
`static_shard`, `field`, `surprise_only`, `text_chat` and of measured facts
("100% duplicate execution under a 2-node partition") as if they were in the
tree. **They were not.** Everything below was built in this session; nothing
was carried over on trust.

## Delivered

| item | where | evidence |
|---|---|---|
| Independent grader, log only | `coordbench/grader.py` | re-derives every simulator metric on 4 contender×setting pairs; rejects an edited payload, a dropped action, a truncated log |
| Oracle LP/ILP with duals | `coordbench/oracle.py` | dual objective equals primal (certificate checked, not assumed); `dV*/dB ≈ λ` |
| Composable contenders | `coordbench/contenders.py` | 134 named configurations from 3 choices + 2 add-ons; equal selection grid per family |
| Runner | `coordbench/run.py` | resumable; rows come from the grader, never from the simulator |
| Receipt-preserving merge | `coordbench/receipts.py` | additive; `gyza/blackboard.py` untouched |
| TLA+ for receipts | `research/coordbench/tla/Receipts.tla` | below |
| Frozen spec | `coordbench/SPEC.md` | — |
| Held-out seeds | `coordbench/seeds.py` (pre-existing) | refused without a prereg hash |
| Tests | `tests/test_coordbench_instrument.py` | 25 pass; with the 27 world tests, 52 |

## The attribution defect, and the two designs

After a partition in which both sides execute a task, each board replica
keeps its own completion and drops the other's
(`merge_completion_direct` is first-writer-wins per replica;
`merge_claim_direct` refuses completed rows). The replicas disagree about
who did the work, permanently, and neither holds evidence that it was done
twice.

**Design A — grow-only receipt set, winner derived (chosen).** A receipt is
`(HLC, envelope hash, task, executor)`. Merge is set union. The canonical
winner is the least `(HLC, envelope hash)` in the set; duplicates are
`|set| − 1`. Nothing derived is stored.

**Design B — min-register plus per-replica execution counter.** Winner in a
register merged by `min`; executions in a G-Counter. Bounded state; converges;
counts duplicates correctly.

**Why A.** B's count cannot be traced to the envelopes that justify it — the
loser's receipt is gone — and the only reason to reconcile attribution is to
have evidence. A is the append-only / derived-not-stored shape of
`research/ARCHITECTURAL_PRINCIPLE.md`, so the guard and the quantity are the
same fold. **Its price, stated plainly: state grows by one receipt per
execution and is never freed.** B is the right choice if receipts must be
garbage-collected; that is a different requirement from the one M0 was given.

**Measured.** On three seeded partitions with a reckless contender the legacy
board ends with split attribution while the receipt sets on both replicas are
identical, hold one receipt per execution, and derive the same winner for
every task (`test_receipts_keep_both_executions_where_the_board_keeps_one`;
the test fails if the legacy divergence does not appear, so it cannot pass
vacuously).

**Model-checked** (`Receipts.tla`, 2 tasks, ≤5 executions, every interleaving
of execution and delivery — a partition is the scheduler withholding
delivery):

| model | result |
|---|---|
| G-Set (`Legacy = FALSE`) | 12,193 distinct states, no error: `Preservation`, `WinnerAgreement`, `WinnerIsFirst`, `DupCount`, `NeverDropped` |
| legacy first-writer-wins (`Legacy = TRUE`) | `Preservation` **violated** (108 states) |
| legacy, `WinnerAgreement` only | **violated** (157 states) |

The two legacy runs are the negative control: the property can fail, and it
fails on the model of the code that has the defect.

## ASK HUMAN — receipts in core

`coordbench/receipts.py` runs beside the benchmark's board replicas. Making
gyza's own board receipt-preserving means a new table (or a new gossip delta)
in `gyza/blackboard.py` and its Go and Rust counterparts — a schema and
wire-format change. **Not done; not to be done without a decision.** The
blackboard docstring already assigns this to "the application layer via
ICP-chain reconciliation"; the receipt set is that reconciliation, and could
equally stay there.

## A structural finding about the benchmark itself

**CoordBench v1 is budget-bound and never capacity-bound.** In the oracle LP
every agent-epoch has shadow price 0 at `N = 10, 50, 200` in both `static`
and `dynamic`; only the budget constraint binds (`λ* ≈ 0.95–1.1`). The
full-information problem is a fractional knapsack with an integrality gap
below 0.1%. Two consequences:

1. The oracle's "assignment duals" (program M2) are degenerate here: with
   capacity slack, the task dual is just `(v_j − λ c_j)⁺`. There is no
   independent exclusivity price to log. Exclusivity matters for
   *contenders* (duplicates), not for the *optimum*.
2. Serial capacity binds for **owners**, not for the system. A shard owner
   with eight tasks cannot run them all before their deadlines even though
   idle agents exist. That is the whole of static sharding's loss in the
   `static` setting, and it is why the first shard contender lost 49% there.

Pinned by `test_the_world_is_budget_bound_not_capacity_bound`, so a future
change of defaults that makes capacity bind cannot pass silently.

## Defects found in my own work this session (kept, not deleted)

* **The first correlated-demand control for the partition theorem could not
  fail** (perfectly correlated demands, where a cap is optimal). It reported
  gap 0 and proved nothing. Replaced with a three-point dependent law where
  the gap is 0.167.
* **`central` overspent under partition** (up to 17% of `B`) in its first two
  versions: it computed each side's cap from a 2-epoch-old ledger view. A
  "floor" that violates the invariant it is the floor *for* is not a
  reference. It now keeps exact accounts of its own spending and splits the
  remainder by headcount at the split
  (`test_safe_central_keeps_both_invariants_under_partition`).
* **The first static shard used a global price with a private slice**, which
  strands budget in agents with little worthwhile work. A shard with no
  rebalancing should price against its own slice (`theta="local"`).
* **A patch script aborted halfway and I ran the next command anyway**; the
  result table I read was from the unpatched code. Caught by the KeyError on
  the next line; nothing was recorded from it.
* **Snapshot optimization.** `ReplicatedBoard.snapshot` now reads two columns
  through gyza's connection instead of rebuilding `WorkItem`s. Verified
  byte-identical: four episodes produce the same log BLAKE3 under the old and
  new paths.
* **An exact coincidence, diagnosed and not explained away.** At `N = 50`,
  seed 3, a reference policy earned value 10293 in both `static` and
  `dynamic`. The two runs differ in executions (220 vs 210), spend, budget
  and run id, and seed 4 does not repeat it. Recorded as a coincidence on
  that evidence; not chased further.

## Not done

* **No tagged release.** A tag is a release decision about signed bytes
  (CLAUDE.md §10) and is the owner's.
* **Rust/Python parity** was not touched by this work (no core file changed)
  and is confirmed by the standing suites, recorded in `JOURNAL.md`.
* **`text_chat`** is specified and not run: it needs API spend.
