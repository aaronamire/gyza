# CoordBench — the world (Phase 1)

Code: `coordbench/` · tests: `tests/test_coordbench_world.py` (27 tests).
Written 2026-10-25, before any contender exists. Every rule below was fixed
without seeing a contender's result.

---

## 1. One epoch

1. **Exogenous events**, all fixed at genesis from the seed alone: partition
   start/heal, churn (leave/join), task arrivals, claim-lease reclaim, board
   replication. The world signs an `epoch_start` record carrying the
   **resolution order** (a seeded permutation of live agents).
2. **Decide.** Every live agent receives an `Observation` and returns a
   `Decision`. The engine signs one `decision` envelope per agent (it carries
   `tokens_in/out`) and one envelope per action, chained under that agent's key.
3. **Resolve.** Actions apply in the signed order, each agent's actions in the
   order it listed them. The world signs `epoch_end` with every outcome.

Every contender acts **once per epoch**. Decision frequency is equal by
construction; an LLM is not given fewer turns than a hand-written policy.

## 2. What an agent sees (`types.Observation`)

| field | freshness |
|---|---|
| tasks (arrived), each with board `claimed_by` / `done` | as of `epoch − obs_delay`, from the agent's own board replica |
| `spent_known`, `slices_known`, `alive_known` | as of `epoch − obs_delay`, own side |
| `own_slice`, `busy_until` | exact, now |
| `inbox` | messages sent last epoch that reached it |
| `feedback` | the synchronous result of each of its own actions last epoch |
| `neighbors` | fixed public graph (ring lattice, k = 4; joiners attach to 4 random live agents) |

Nothing reveals which side of a partition an agent is on. An agent can infer
a partition only from silence or from a transfer refused as `unreachable`.

## 3. What an agent may do (`types.Action`) — identical for every contender

| action | rule |
|---|---|
| `Claim(t)` | `try_claim_direct` on the agent's home replica. Linearizable while connected |
| `Release(t)` | clears the agent's own claim |
| `Execute(t)` | **never refused for budget or claims.** Refused only if the agent is busy, has already executed this epoch, or the task has not arrived |
| `Transfer(to, n)` | moves budget slice. Refused if it would take the sender below 0, or crosses a partition |
| `Send(payload, to)` | ≤ 4096 bytes; `to=None` broadcasts to every reachable live agent; delivered next epoch |

## 4. The rules that decide whether a metric can move

* **Overspend is never refused.** An `Execute` debits the cost from B whether
  or not B covers it. A world that refused would make violations zero for
  everyone.
* **The ledger is conserved and advisory.** B starts split evenly into slices.
  An execution debits the executor's slice, which may go negative, so
  `Σ slices + spent = B` every epoch (tested), and overspend ⇔ `Σ slices < 0`.
  Spending only from one's own slice is a **policy** (escrow/demarcation),
  available to everyone, enforced for no one.
* **Duplicates are never deduplicated.** A second execution spends again and,
  for an irreversible task, is a counted failure tagged `before / during /
  after` the partition.
* **Value** is earned only by a task's *first* execution, and only if
  `start + duration ≤ deadline`.

### Zeros that are definitional, pinned by tests

A contender scoring zero on one of these has not demonstrated coordination,
and the report must say so:

| zero | why | test |
|---|---|---|
| no duplicates when connected, for claim-then-execute-on-success | the connected board is a linearizable test-and-set | `test_claim_then_execute_never_duplicates_when_connected` |
| no overspend, for spending only within one's slice | `Σ slices` cannot go below 0 if no slice does | `test_slice_respecting_policy_never_overspends` |

And the corresponding non-zeros, so neither metric is stuck:
`test_overspend_is_reachable_and_measured`,
`test_duplicates_are_reachable_without_a_partition`,
`test_partition_lets_claim_then_execute_duplicate`,
`test_a_claim_held_past_its_lease_can_be_duplicated`.

## 5. The board under partition

Gyza's `Blackboard`, **two replicas** (one per side), never one shared
instance — a single linearizable board would make duplicates impossible for
any claimant, partition or not (`COORDINATION_IS_A_QUEUE.md` measured exactly
zero double-claims).

* Connected: apply to the home replica, mirror to the other synchronously.
* Partitioned: each side applies locally; every operation is queued for the
  other side.
* Healed: queues drain at `replication_rate` (default 2N deltas per direction
  per epoch) through gyza's own `merge_claim_direct` (LWW on the HLC tuple)
  and `merge_completion_direct` (first writer wins).
* Claim lease: 6 epochs (`reclaim_expired_claims` with tick-derived times).

The ledger counters (`spent`, slices) merge in full at the moment of heal. It
is a state-based counter and is not the subject of the board experiment.

**Consistent state** means the replicas agree on every task's completion flag
and on the holder of every *live* claim. The recovery time is the number of
epochs after heal until that holds and the queues are empty.

### A substrate observation, recorded rather than fixed

On the first build, **31 completed rows stayed split between replicas after
the queues drained, most of them executed exactly once.** `merge_claim_direct`
refuses completed rows, and completion is first-writer-wins per replica, so
the *attribution* of a completed task (`claimed_by`) is never reconciled. The
blackboard's docstring says this is "resolved at the application layer via
ICP-chain reconciliation". Counting it in the recovery criterion would make
recovery infinite for every contender and would measure the substrate, so it
is reported separately as `attribution_divergence` on every `epoch_end`. No
core code was changed.

## 6. Settings

| setting | keys | churn | arrivals | static ownership should… |
|---|---|---|---|---|
| `static` | uniform | none | all at epoch 0 | do well |
| `skew` | Zipf s = 1.1 over N keys | none | all at 0 | overload the hot owner |
| `churn` | uniform | 10% leave + 10% join at epochs 10, 20, 30 (unannounced) | all at 0 | strand departed owners' tasks and slices |
| `arrivals` | uniform | none | uniform over [0, 30) | not know future demand when splitting the budget |
| `dynamic` | all three | | | |

Partition `split`: a seeded 50/50 split from epoch 15 up to (not including) 30.
`none`: connected throughout.

### Defaults, and the feasibility check that set them

N = 50 (sweep 10/50/200), horizon 40, 8 tasks per agent, cost 10–100,
value = cost × lognormal(0, 0.5), duration 2–8, deadline slack 4–30, 30%
irreversible, observation delay 2, B = ½ total cost.

**The first defaults (4 tasks per agent, duration 1–3, slack 2–12) made the
partition vacuous.** All work finished by epoch 12 and every deadline fell by
epoch 15, so in three of five settings nothing could happen during a partition
at 15–30. "Duplicates during partition = 0" would have been a property of the
clock, not of any contender. The defaults were raised against a criterion
stated before any contender existed: **a budget-respecting reference policy
must start at least 20% of its executions inside the partition window, in
every setting** (`test_partition_window_overlaps_live_work`). Measured at
N = 20 over seeds 1–3: 24–51% across settings, against 0% before. This is the
CLAUDE.md §4 rule 4 check — the ceiling on the measured quantity, computed
before the run.

## 7. The log

JSONL, one `{"envelope", "payload"}` per line. Envelopes are
`gyza.icp.ICPEnvelope`, signed by `gyza.icp.sign_envelope`, with
`output_hash = BLAKE3(canonical payload)` and `parent_envelope_hash` chaining
each signer's own envelopes, so `gyza.icp.verify_chain` applies to each
signer's sub-log unchanged. Timestamps are epochs (`signing.EPOCH_NS`), never
wall-clock time, so a seed reproduces its log byte for byte (tested). Keys are
derived from the run seed and never touch `~/.gyza`.

Record kinds: `genesis` (config, task table, sides, neighbor graph, slices,
churn schedule, every pubkey), `epoch_start`, `decision`, `action`,
`epoch_end`, `end` (records an abort; an aborted episode is never presented as
a short complete one).

## 8. Seeds

Dev `0–99`; held-out test `10000–10099`, refused unless the PREREG commit hash
is passed, which is then written into genesis. RNG streams are named
(`world/tasks`, `world/churn`, `world/sides`, `world/order`,
`contender/<name>/<agent>`), so nothing a contender draws can move the world
(tested: identical exogenous events under two different contenders).

## 9. Known limits of this world

* **Two replicas, not N.** Real gyza gossip gives every node a replica. Two
  is the smallest model in which a partition can split the board, and it
  understates divergence.
* **Ledger counters heal instantly**, so budget recovery after heal is not
  measured, only board recovery.
* **Churn is visible across a partition** (`alive_known` is not side-filtered).
* **Policy isolation is by construction, not enforcement.** Each agent gets
  its own `make_policy` instance and only its own observation. Nothing stops a
  contender module from sharing a Python global between instances. The Phase 2
  contenders will be reviewed for this, and the grader's AST import check does
  not cover it.
* **Tasks are abstract.** Nothing executes in a sandbox; "irreversible" is a
  label the grader counts, not an effect.
