# CoordBench v1 — specification

Frozen 2026-11-11. This file is the contract; `research/coordbench/WORLD.md`
is the rationale for each rule and is not repeated here. A change to anything
in §§1–5 is a new version, not an edit.

## 1. The world

One episode: `N` agents, `8N` tasks, 40 epochs, one conserved budget
`B = ½ Σ cost`, split evenly into per-agent slices at genesis.

| quantity | value |
|---|---|
| task cost | integer, uniform 10–100 |
| task value | `round(cost × lognormal(0, 0.5))`, at least 1 |
| duration | uniform 2–8 epochs; the executor is busy for it |
| deadline | `arrival + duration + slack`, slack uniform 4–30 |
| irreversible | 30% of tasks |
| observation delay | 2 epochs for the shared view; own slice and own feedback are exact |
| neighbour graph | ring lattice, degree 4 |
| claim lease | 6 epochs |
| board | two gyza `Blackboard` replicas, one per partition side |

**Settings.** `static` (uniform keys, all tasks at epoch 0, no churn);
`skew` (Zipf 1.1 keys); `churn` (10% leave and 10% join at epochs 10, 20,
30, unannounced; a joiner's slice is 0; a leaver's slice stays with it);
`arrivals` (uniform over epochs 0–29); `dynamic` (all three).

**Partition.** `none`, or `split`: a seeded 50/50 split during epochs
15–29. Messages and transfers do not cross; each side's board replica and
ledger view diverge; the ledger merges at heal and the board drains at `2N`
deltas per direction per epoch.

**Sizes.** `N ∈ {10, 50, 200}`.

**What is never refused.** Spending (overspend is measured, with its
magnitude) and re-execution (a duplicate spends again and is counted).

## 2. The interface

A contender supplies one `Policy` per agent. Each epoch every live agent
receives an `Observation` and returns a `Decision` — a tuple of `Claim`,
`Release`, `Execute`, `Transfer`, `Send` (`coordbench/types.py`). Every
contender acts once per epoch and sees exactly the same fields.

## 3. The log and the grader

One JSONL line per signed record: `genesis`, then per epoch `epoch_start`,
each agent's `decision` and `action` records, `epoch_end`; finally `end`.
Every record is a `gyza.icp.ICPEnvelope` signed with a key derived from the
run seed, chained per signer, committing to its payload by BLAKE3. A seed
reproduces its log byte for byte.

`coordbench/grader.py` reads **only the log**. It verifies every signature,
payload commitment and chain; re-derives every outcome that does not depend
on board state and raises if the world signed something else; and takes
claim/release results — which no metric reads — from the world's signed
`epoch_end`.

## 4. Metrics

**Reference value `V*`.** The optimum of the time-indexed LP built from the
genesis record (`coordbench/oracle.py`): tasks started on time, at most one
start per task, total cost at most `B`, at most `cap(t)` tasks running at
`t`. It is an upper bound on what any protocol can earn without overspending.
The integer optimum is within 0.1% of it at every size tested, and the
`clairvoyant` control attains it.

**Distortion.**

    D = (1 − V/V*)  +  α · overspend/B  +  β · dup_irrev/n_irrev          α = β = 1

`overspend = (spent − B)⁺` at the end of the episode; `dup_irrev` counts
second and later executions of irreversible tasks. The three components are
always reported beside `D`. `V/V*` can exceed 1 only by overspending.

**Rate.** `R` = compressed coordination bytes per agent per epoch.
Coordination payload is everything a contender **emits to coordinate**, on
three channels reported separately and summed:

| channel | what | bytes counted |
|---|---|---|
| `msg` | `Send` payloads | the UTF-8 payload |
| `board` | `Claim`, `Release` | canonical JSON of the action |
| `ledger` | `Transfer` | canonical JSON of the action |

Each agent's emissions on each channel over the whole episode are framed (a
2-byte length per operation) and compressed once as a raw DEFLATE stream
(level 9), so a contender pays for the information it emitted rather than a
per-message header, and a verbose contender is credited for its redundancy. `R` counts
bytes at the source; `deliveries` and `delivered_raw_bytes` report fan-out.
**`R` measures payload information, not channel uses.** A message whose
content never changes (a heartbeat) compresses to almost nothing, although
its *arrival* is what the receiver learns from. `n_ops` per agent-epoch is
reported beside `R` for that reason and must be read with it.
Envelope and signature overhead is reported separately
(`envelope_overhead_bytes`) and is the same per action for every contender.

**What `R` does not count, stated because it decides how to read the
frontier.** The world hands every agent a free, 2-epoch-old view of the whole
board, the whole ledger and the live roster. A contender that coordinates
*through that view* emits nothing and has `R = 0`. `R` is therefore the cost
of coordination **beyond a shared delayed view**, not the cost of
coordination. `obs_delay` is the knob that prices the view.

**Recovery.** `recovery_epochs`: epochs after heal until both replicas agree
on every completion flag and every live claim and the queues are empty.
`receipt_divergence` and `receipts_preserved` report the receipt sets
(`coordbench/receipts.py`); `attribution_divergence` reports the legacy
board's unreconciled attribution.

## 5. Seeds

Development `0–99`. Held-out `10000–10099`, refused by `run_episode` without
a preregistration commit hash, which is then written into genesis and read
back by the grader into every result row.

## 6. Controls every run of the benchmark must pass

| control | expected | test |
|---|---|---|
| `clairvoyant` (executes the integer plan), static, no partition | `D < 0.01` | `test_clairvoyant_reaches_zero_distortion_when_static` |
| `idle` | `D = 1` exactly | `test_idle_has_distortion_one` |
| `reckless` | overspend > 0 | `test_reckless_overspends_…` |
| any slice-respecting contender | overspend = 0 — **definitional, never a result** | `test_slice_discipline_never_overspends` |
| fixed-ownership shard | duplicates = 0, partitioned or not — **definitional** | `test_static_shard_never_duplicates_even_partitioned` |
| budget dual | `dV*/dB ≈ λ` | `test_oracle_budget_dual_predicts_…` |
| grader vs simulator | equal on every metric | `test_grader_rederives_the_simulators_metrics` |
| edited / dropped / truncated log | `GradeError` | three tests |

## 7. Contender classes

`coordbench/contenders.py`. A contender is a choice of **exclusivity**
(`shard` | `board`), **conservation** (`slice` | `credit` | `free`),
**selection** (a fixed price | the view price | a gossiped price) and an
optional **rebalancer** (`view` | `field`). Every family is tuned over the
same selection grid. `central` and `clairvoyant` are oracle-class and are
never ranked against decentralized contenders.

`text_chat` (LLM agents exchanging natural language) is specified by the
interface and has **not been run**: it requires API spend, which is a
stop-and-ask item in the program.

## 8. Known limits

Two board replicas, not `N`. Ledger counters heal instantly. Churn is visible
across a partition. Policy isolation is by construction and review, not
enforcement. Tasks are abstract: "irreversible" is a label the grader counts.
At these defaults the oracle is **budget-bound and never capacity-bound**
(every agent-epoch has price 0 — `test_the_world_is_budget_bound_…`), so
CoordBench v1 measures coordination of one conserved quantity plus
exclusivity; it does not exercise scheduling under scarcity.
