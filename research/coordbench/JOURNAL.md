# GYZA-NC journal

Dated entries: what was tried, what happened, the decision taken. Newest
last. Program: `NATIVE_COORDINATION_PROGRAM.pdf` (this directory).

The program asks for `research/JOURNAL.md`, `research/prereg/`,
`research/milestones/`, `research/prior_art/`, `research/ledger.md`. They are
under `research/coordbench/` instead, because `research/` already holds a
closed program with its own status files and a second journal at its root
would be read as belonging to that one.

---

## 2026-11-11

**Start.** The program PDF was moved from Downloads into this directory and
read in full. State of the tree: `coordbench/` world + 27 tests + three
research notes, all untracked on `main`; no grader, no contender, no oracle,
no preregistration. The PDF describes contenders and measurements that are
not in the tree. Decision: build the instrument first and carry nothing over
on trust. Work is on branch `coordbench-nc`.

**Instrument.** Wrote `grader.py` (log only), `oracle.py` (time-indexed
LP/ILP with duals), `contenders.py`, `run.py`. First grader run failed on a
wrong `verify_envelope` signature; fixed. Grader then matched the simulator
on every metric for four contender × setting pairs.

**Finding: the world is a knapsack.** Every capacity dual is 0 at N = 10,
50, 200. Only the budget binds, `λ* ≈ 1`, integrality gap < 0.1%. So M2's
"assignment duals" are degenerate in CoordBench v1 and the exclusivity
boundary (M4) cannot be studied in this world; it needs its own instance
family. Recorded in `M0_report.md` and pinned by a test.

**Smoke test, 13 contenders.** Clairvoyant `D = 0.000` in static/none
(positive control passes). Two things were wrong:
* `central` overspent under partition (stale side cap). Rewritten twice;
  now keeps exact accounts and splits the remainder by headcount.
* static shard lost 49% in the *easy* setting. Cause: a global price with a
  private slice strands budget, and a serial owner misses deadlines.
  Decision: give shard a real local planner (best-density insertion,
  EDF-feasible) and a `local` price; add **rotating ownership** so the
  zero-emission baseline is a family rather than a single weak point. This
  is the red-team item "is static_shard tuned as hard as the favoured
  contender" taken seriously before any result exists.

**A patch aborted halfway and I read a table from unpatched code.** Nothing
was recorded from it. Patches are now applied with assertions on every
replacement and the tree is re-run before a number is read.

**M0 receipts.** Two designs written up; G-Set chosen (`receipts.py`),
wired beside the benchmark board only. TLA+ `Receipts.tla`: G-Set passes five
properties over 12,193 states; the legacy first-writer-wins model violates
`Preservation` and `WinnerAgreement`. Moving it into core is an ask-human
item.

**Snapshot path.** 60% of episode time was `Blackboard.get_by_lineage`
rebuilding `WorkItem`s. Replaced with a two-column read, memoized. Logs
byte-identical under both paths (four episodes, same BLAKE3). Episodes ~3×
faster.

**M6 theory.** The program's theorem target is wrong as written: lost value
under escrow is the pooling term `min(short, slack)`, not per-side stock-out.
Proved that under independent demands every best response is a cap, so the
frontier is overbooked escrow (Theorem 1); zero overspend forces escrow and
the split equalizes stock-out probability (Theorem 2); the price is
`0.2337·σ√T` (Theorem 3). Brute force over all 14,400 policy pairs on 12
instances: gap 0. **My first "hypothesis fails" control could not fail**
(perfect correlation, where a cap is optimal); replaced with a dependent law
where the gap is 0.167. `Escrow.tla`: escrow holds `spent ≤ B` over every
interleaving; the pool variant violates it.

**Prior art.** Two targeted searches recorded under `prior_art/`. Verdict
for the partition bound: recombination of textbook inventory theory, not a
discovery. Verdict for learned-signals-as-duals: gap stands on two searches,
not established.

**M3 pre-analysis.** H3.1 as handed down is partly ill-posed (a first-round
message cannot contain `λ*`) and partly a tautology (any sufficient state
decodes to `λ*`). Price codes and quantity codes are linearly equivalent to
first order. The non-tautological tests are the law of one price, linearity,
causal use, and information beyond private facts. Derived a prediction
before training anything: one round needs two numbers per agent, not one,
when demand slopes differ (`M3_PREANALYSIS.md`).

**M3 instrument.** `learned/budget_game.py`, `analysis.py`. Planted control:
probe `R² = 1.000`, dispersion 0, causal slope 1.01, shuffled ≈ 0. A first
planted control (mean of autarky prices) was itself bad — the mean of
autarky prices is far from `λ*` at this heterogeneity — and was replaced by
one that broadcasts the true price.

**M5 theory.** Wrote a closed-form hurdle, then the DP. **The DP refuted the
closed form** (it returned `inf` where the formula gave a number: with free
waiting, committing early is never optimal). Formula deleted, mistake kept
in `theory/commit_hurdle.md`. Added a heartbeat ownership guard to the board
contenders (the hard limit of the hurdle).

**Rate accounting changed before any reported number.** Sync-flushing zlib
after every operation put a ~5-byte floor under each one (a 1-byte heartbeat
cost 7). Now one raw DEFLATE stream per agent per channel per episode.
Consequence: dev rows written before this change carry the old `R`; `D` is
unaffected (non-guard contenders verified byte-identical before and after
the guard and rate changes). Dev rows are used for selection on `D` only.

**Dev sweep cut from 6 seeds to 4 per cell** at N = 20 to fit the session.
Stated here because it is a choice made after seeing how long the sweep
took, not after seeing any result.

**Standing suites.** Rust workspace 111 passed / 0 failed. CoordBench world
27 passed, instrument 25 passed. No tracked file is modified
(`git status` shows only untracked paths), so no core semantics changed.

**M4 instrument (exploratory, nothing preregistered).**
`learned/assign_game.py`: exact ILP by enumeration, configuration-LP item
prices, a planted price-taker. Designed-signal boundary on 400 dev instances
per row: price-taking has regret 0.000 where the LP is integral (1:1 and
additive) and 0.25-1.00 on instances with an integrality gap; within-family
corr(gap, regret) 0.59-0.98. Three of my own controls were wrong first:
midpoint prices sit on a facet (15% loss in plain 1:1), random favoured
pairs give a gap in only ~10% of instances (an odd cycle is needed), and a
served agent with zero surplus tied with "take nothing". No learned bidder
has been trained.

**SESSION STOPPED HERE (usage limit).** State at stop:
* Running in the background, unattended: the N=20 dev tuning sweep
  (`runs/dev_n20/rows.jsonl`, resumable with the same command) and the M3
  exploratory training (`runs/m3/explore.jsonl`).
* NOT DONE: no preregistration written or committed, so no held-out seed has
  been touched and NO result here is confirmatory. Nothing is committed;
  everything is untracked on branch `coordbench-nc`.
* Next, in order: select one config per family from the dev sweep -> write
  and commit `prereg/M1.md` and `prereg/M3.md` -> held-out runs -> M1/M2/M3/M6
  reports. M4 learned run, M5 learned test, M7, M8 and `text_chat` (needs
  approval to spend) are not started.
* The guard configs (`board+view+guard*`) are in the registry but not in the
  sweep's name list.
