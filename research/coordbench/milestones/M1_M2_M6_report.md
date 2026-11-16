# M1 / M2 / M6 — held-out frontier, price-only, in-world partition check

Confirmatory. Preregistration: `../prereg/M1_M2_M6.md`, commit `6792672`,
written into every genesis record and read back by the grader (one distinct
value over all rows). Data: `../runs/m1_heldout/rows.jsonl`; scoring:
`../analyze_m1.py` → `analysis.json`, `frontier.png`.

**Design as run.** 25 contenders × 10 cells × 30 held-out seeds (10000–10029)
at N = 50 = **7,500 episodes, 0 aborted, 0 excluded.** D = value loss +
overspend/B + duplicate irreversible share (α = β = 1). Intervals are 95%
bootstrap over seeds, differences paired by seed.

## Things to know before reading any number

1. **The prereg header says "Frozen list (27)"; the list it enumerates has 25
   names and 25 were run.** The count was wrong, not the list.
2. **The run was interrupted by a machine crash at 3,676 rows and resumed.**
   Twelve finished cells were re-run before resuming and matched the stored
   rows in every field including the BLAKE3 of the signed log. Detail in
   `../JOURNAL.md`, 2026-11-14.
3. **H1.1 (LLM chat is dominated) was not tested.** No API spend.
4. **One N, one partition length.** N = 50 only; partitions are 15 epochs.
5. In H1.2 the "best emitter" is chosen on the same seeds it is compared on.
   Each test is therefore also reported against the single emitter that was
   best on dev (`board+view/auto0.9`), which involves no such selection.

## Controls

| control | expected | measured |
|---|---|---|
| `idle` | D = 1 exactly | 1.000 in all 300 episodes (definitional) |
| `clairvoyant` | D ≈ 0 | 0.000 in 8 cells; 0.002 in churn (14 of 60 episodes > 0.001, max 0.024 — an offline plan cannot react to departures) |
| `central/f1` | small D, overspend 0, duplicates 0 | D 0.014–0.024, max overspend 0, max duplicates 0 over 300 episodes |
| `reckless` | overspends | spends 1.54 × B on average |
| grader conservation | budget conserved every epoch | no `GradeError` in 7,500 episodes |

## Decision rules

| id | rule | result | predicted |
|---|---|---|---|
| **H1.2a** | dev-best static shard loses to the best emitter by > 0.05 in the six skew/churn/dynamic cells | **HOLDS, 6 of 6.** Differences 0.289–0.648; lowest interval bound 0.279. Against the dev-best emitter: 0.251–0.510, 6 of 6 | holds in all six — correct |
| **H1.2b** | same, for the best zero-emission contender (`shard/credit1e+09/auto0`) | **HOLDS, 6 of 6** against the best emitter (0.070–0.446). Against the dev-best emitter it holds in 5 of 6; **churn/split fails** (0.032, CI [0.015, 0.050]) | "holds in skew/none and dynamic/none only" — **wrong**; it also holds in the split cells |
| **H1.3** | no field/surprise configuration beats `shard_rehash+view` by > 0.05, any cell | **HOLDS, 10 of 10.** Largest advantage of any messager: 0.007 (static/split). In 8 cells the view-only contender is *better* | holds — correct |
| **H2.1** | price-only D ≤ 1.10 × field D, five unpartitioned cells | **3 hold** (static, skew, arrivals), **churn unresolved** (margin −0.003, inside the ±0.02 band), **dynamic fails** (0.467 vs 0.402; margin +0.024, CI [0.012, 0.037]) | "4 of 5, churn uncertain" — churn as predicted, dynamic not |
| **H6.1** | across the credit sweep in split cells, overspend non-decreasing and value loss non-increasing; planner has 0 overspend and 0 duplicates | Overspend monotone 5 of 5. Value loss monotone **4 of 5**: in static/split it rises 0.0403 → 0.0415 at the last step (paired difference 0.0011, CI [−0.005, 0.008] — not distinguishable from flat). Planner: 0 and 0 in all 150 split episodes. **By the rule as written: fails in one cell** | holds — wrong in one cell, by an amount inside noise |
| **H6.2** | guard halves irreversible duplicates in split cells; costs < 0.03 connected | **HOLDS, 5 of 5.** Duplicate share 0.038–0.102 → 0.006–0.014 (a 5- to 9-fold reduction). Connected cost −0.005 to +0.005, every interval spans 0 | holds — correct |

## What the frontier looks like

Mean D by cell (n = none, s = split), selected rows; full table in
`analysis.json`.

| contender | R | stat/n | stat/s | skew/n | skew/s | churn/n | churn/s | arr/n | arr/s | dyn/n | dyn/s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `central/f1` (oracle-class) | 0 | .014 | .014 | .018 | .019 | .014 | .014 | .022 | .022 | .022 | .024 |
| `board/credit1e+09/auto1` | 1.9–3.1 | **.039** | .325 | .043 | .326 | **.041** | .324 | .023 | .423 | **.021** | .432 |
| `board/credit0.25/auto1` | 1.7–2.8 | .066 | .149 | .068 | .159 | .093 | .158 | .050 | .306 | .119 | .323 |
| `board+view+guard1/auto0.9` | 3.4–4.3 | .052 | **.123** | .056 | **.130** | .101 | **.153** | .062 | .212 | .179 | **.282** |
| `shard_rehash+view/auto0` | 1.4–2.4 | .192 | .202 | .411 | .412 | .200 | .221 | .188 | .205 | .392 | .405 |
| `field/p1/b8/f0` | 4.9–6.3 | .193 | .195 | .418 | .419 | .206 | .218 | .204 | .232 | .402 | .415 |
| `shard/credit1e+09/auto0` (R = 0) | 0 | .164 | .162 | .402 | .402 | .223 | .223 | .164 | **.156** | .467 | .466 |
| `shard/th0.8` (R = 0) | 0 | .417 | .417 | .570 | .570 | .442 | .442 | .506 | .506 | .669 | .669 |

Three readings, in decreasing order of how much the data supports them.

**1. The step that matters is from fixed ownership to claimable work, not
from silence to messages.** Every contender that keeps static shard
ownership — with a free view, with a field, with surprise-triggered
messages, at 0 to 6 bytes per agent-epoch — sits at D ≈ 0.16–0.68. Every
board contender sits at 0.02–0.19 unpartitioned, for 2 to 4 bytes. Spending
5 bytes on a field buys nothing over the free view (H1.3). The communication
that pays is the claim.

**2. Partition reverses the ranking inside the board family, and the reason
is the escrow trade-off of `theory/partition_bound.md`.** Optimistic credit
is best connected (0.02–0.04) and worst split (0.32–0.43): it overspends
16–18% of B and duplicates 10–14% of irreversible work. Low credit and the
guard are the frontier under partition. No single configuration is on the
frontier in both columns.

**3. arrivals/split is the one cell where nothing that emits beats
silence.** The frontier there is the single point `shard/credit1e+09/auto0`
(0.156); the best board contender is at 0.212. Not predicted, not explained
here.

## What the M2 result does and does not say

H2.1 asked whether a price-only contender matches a messaging field. It
mostly does. **That is weak evidence about prices**, for a reason found
while diagnosing an exact zero (rule 2):

* `shard/credit1e+09/auto0` has **maximum overspend 0 in all 300 episodes**
  although its credit is unlimited. It is not respecting a slice; it simply
  never reaches the budget. It spends 59% of B in skew, 61% in dynamic, 84%
  in static, 93% in arrivals.
* So for this contender the budget constraint — the only constraint with a
  non-zero dual in this world (M0) — does not bind. Its loss is work it
  owns and cannot get to, and work it could do and does not own. A price
  cannot fix either.
* The field contender has the same ownership and the same ceiling (73% of B
  spent). H2.1 compares two contenders limited by the same thing that is not
  the price.

The oracle LP says capacity duals are zero, and for a central planner they
are. Under static decentralized ownership the binding constraint is the
assignment, and it has no price in the LP because the LP is free to
reassign. **The claim "the right signal is the budget's shadow price" is not
supported by this run; the claim "price-only is not worse than a field under
fixed ownership" is.** The preregistered diagnosis for the dynamic failure
(delay versus non-convexity) has not been done and neither word would be the
right one: on this evidence it is assignment rigidity.

## Other measurements worth keeping

* **Legacy board attribution diverges after every partition**: all eight
  board contenders, 150 of 150 split episodes each, end with
  `attribution_divergence > 0`. Receipt (G-Set) winner divergence is 0 in all
  7,500 episodes and receipts are preserved wherever the backlog drained.
  This is M0's TLA+ result seen in the world.
* **View-rebalancing contenders emit invalid actions** in 14–120 of 300
  episodes (a handful each; e.g. 5 in one churn episode). They are refused
  by the world and counted, not scored as value. Not diagnosed.
* `central/f1/unsafe` under partition: overspend 8–22% of B, duplicates
  5–18%. The planner's safety in H6.1 comes from demarcation, not from
  planning.

## Not established

Anything about N ≠ 50, partition lengths other than 15, α, β ≠ 1, or LLM
chat. The √T law. Any statement that a contender is "optimal": the frontier
is a lower envelope over 20 hand-built configurations chosen on dev seeds.
