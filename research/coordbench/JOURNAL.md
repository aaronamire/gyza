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

## 2026-11-14

**Preregistered and launched.** Dev sweep finished (`runs/dev_n20`, 6,624
rows). One configuration per family frozen on dev means; `prereg/M1_M2_M6.md`
and `prereg/M3.md` committed as `6792672` at 14:59 local, before any held-out
seed or confirmatory model. Both runs started at 15:00–15:02 with that hash:

    python -m coordbench.run --names @names_m1.txt --n 50 --seeds 10000-10029 \
        --prereg 6792672… --workers 3 --out research/coordbench/runs/m1_heldout
    python run_m3.py ../runs/m3/confirm.jsonl 100-102 10000 3000 prereg 6792672… 1

**Two things that differ from the committed preregistration, both found on
re-reading and neither a change to what was run.**
* `prereg/M1_M2_M6.md` says "Frozen list (27)". The list it then enumerates
  has **25** names, and 25 is what was launched (the names file was built
  from the enumeration). The count was wrong; the list is the list. The full
  design is therefore 25 × 10 × 30 = 7,500 cells, not 8,100.
* `learned/run_m3.py` was edited two minutes **after** the prereg commit: a
  `"prereg"` grid was added that lists exactly the nine configurations of
  `prereg/M3.md` (the committed grids could only produce them together with
  others). No training or analysis code changed; the diff is eight lines of
  configuration. It is committed with the results, not back-dated.

**The machine went down mid-run.** Last write 16:46; boot record 19:30; no
process survived. State found at 21:50:
* M1: 3,676 of 7,500 rows, in run order (static and skew complete, churn/none
  partial), followed by a torn final write of 3,909 NUL bytes. All 3,676 rows
  parse, carry the prereg hash, have N = 50 and `aborted = null`; no
  duplicates. Three zero-length episode logs. All 148 cached oracle files
  parse.
* M3: 18 of 27 models (the six differentiable/discrete configurations × 3
  seeds). Missing: ES × 3 and the two heterogeneity-off configurations × 3.

**Resumed, not restarted, after checking that a resumed run is the same
run.** Episodes and training are deterministic functions of (config, seed),
so the question was whether that is true in practice:
* M1: 12 already-finished cells (4 contenders × skew/none, skew/split,
  churn/none at seed 10007) re-run into a scratch directory. All 12 identical
  to the stored rows in **every** field except wall time, including the
  BLAKE3 of the signed log.
* M3: `dial d=1 K=0`, seed 101 retrained from scratch. Weight hash
  `7650760403bd4a4c…` and `gap_closed` identical to the stored record. The
  resume script refuses to append if this check fails.
The NUL tail was truncated (the torn file is kept in the session scratchpad,
not in the tree), the empty logs deleted, and the original M1 command re-run
unchanged; `run.py` skips finished cells. M3's runner has no skip, so the
nine missing (config, seed) jobs were run in their original order through
the unmodified `run_m3.one()`.

**What I had seen of held-out data when the analysis code was fixed.** While
reconstructing state I printed the first 1,500 bytes of `rows.jsonl`: the
complete `idle` row and the start of the `reckless` row for static/none,
seed 10000 (D = 1.0 and 0.374 — both controls). For M3 I printed
configuration, seeds, step count, prereg hash and training time only. No
other held-out value was read before the run completed.

**Analysis code.** `analyze_m1.py` existed (written 15:00, after the prereg,
before any held-out row). It now refuses to score a run that is incomplete
or contains an aborted episode — it would previously have averaged whatever
was in the file, and a partial file is exactly what the crash left.
`analyze_m3.py` did not exist; it was written tonight from the thresholds in
`prereg/M3.md`, while the last nine models were still training, and
smoke-tested on throwaway 20-step models on dev seeds. It refuses a run that
is not exactly the 27 preregistered models at one commit, and re-runs the
planted control on the evaluation seed (the prereg voids the run if that
fails).

**Both runs complete; scored once.** M1: 7,500 rows, 0 aborted. M3: 27
models, planted control reproduces. Reports: `milestones/M1_M2_M6_report.md`,
`milestones/M3_report.md`. Verdicts by the rules as written:
* H1.2a holds 6/6. H1.2b holds 6/6 (my prediction that it would fail in the
  split cells was wrong). H1.3 holds 10/10. H2.1: 3 hold, churn unresolved,
  dynamic fails. H6.1 fails in one cell by 0.0011 (inside noise); H6.2 holds.
* H3.1a, H3.1b, NEG hold. H3.1c holds on a margin of 0.005. H3.2 fails
  (predicted to hold). P-DIM fails, opposite in sign to the pre-analysis.
  H3.3 fails on ES, which did not train.

**Three things found by diagnosing rather than by the rules.**
* The price-only contender never overspends in 300 episodes with unlimited
  credit, because it never reaches the budget (59–93% of B spent). Its loss
  is assignment rigidity, which has no dual in the oracle LP. H2.1 therefore
  compares two contenders limited by something that is not the price, and
  the M2 claim is narrower than the hypothesis that motivated it.
* H3.2's checkpoint grid put 10 of 11 points after the probe saturates. A
  rule-4 failure in the prereg: I checked the probe's ceiling and not
  whether the sampling could see it rise.
* Dispersion ratio is ~0 at initialisation: a model that ignores its inputs
  passes the dispersion test. Found because the smoke test's untrained
  models "passed" H3.3. H3.1a is protected by its R² clause; H3.3's wording
  is not, though no verdict turns on it here.

**Not done.** Nothing after the prereg commit is committed (`run_m3.py`
grid, both analysis scripts, `runs/`, the two reports, this entry). The
"delay versus non-convexity" diagnosis for H2.1's dynamic failure. The
invalid actions from view-rebalancing contenders. M4 learned run, M5 learned
test, M7, M8, `text_chat`. Standing suites were not re-run tonight; no file
under `coordbench/`, `gyza/` or `tests/` changed.

## 2026-12-05 — NEXT_ROUTE Step 1 scored (exploratory, dev seeds 20-29, N=50)

**State found.** `runs/s1_dev_n50` had stopped on 2026-11-16 at 534/1,000 rows
with a torn tail (2,172 NUL bytes) and two empty logs; on resume, one oracle
cache file (`84747720b72f325c8b20.json`) was also torn. All three were copied to
the session scratchpad, removed, and the original command re-run unchanged
(`run.py` skips finished cells). 1,000 rows, 0 aborted.

**Check that could have failed: passed.** No `shard`/`shard+view` row earns
more than `V_owned`, and no slice-bound row more than `V_sliced`
(`BOUND VIOLATIONS: none`), so the restricted LP describes the world.

**Gate outcome: the SECOND row of the Step 1 table — price-only is far below
`V_owned`.** `shard/credit1e+09/auto0`, unpartitioned, coordination loss given
ownership: static +0.104, skew +0.147, churn +0.161, arrivals +0.131, dynamic
+0.176 (threshold for "ownership explains it" was ~0.03).

| unpartitioned | ownership term (V_free−V_owned)/V_free | λ owned (λ free ≈ 1.0) |
|---|---|---|
| static | 0.045 | 0.741 |
| skew | 0.268 | **0.000** |
| churn | 0.063 | 0.614 |
| arrivals | 0.020 | 0.863 |
| dynamic | 0.308 | **0.000** |

**Reading.**
* Ownership is a large cost to a PLANNER only in skew and dynamic (~0.27-0.31);
  in static/churn/arrivals it costs 2-6%. So the M1 report's explanation
  ("the shard loss is assignment rigidity") is right for skew/dynamic and WRONG
  for the other three cells, where 0.10-0.16 of the price-only loss happens
  with ownership already accounted for.
* Under ownership the budget dual is EXACTLY 0 in skew and dynamic: once
  owners are fixed, owner capacity binds and the budget is slack. An exact 0
  is a suspected artifact until shown otherwise (rule 2); the likely mechanism
  is that the owned LP cannot reach B when hot owners saturate, but that is NOT
  yet checked (compare V_owned's spend to B per instance). If it holds, it is
  the one part of the reframing the data directly support — the price of the budget carries no information precisely
  where ownership binds.
* The remaining loss is something else. NEXT_ROUTE's named candidates are
  observation delay and the serial local planner; neither is tested yet.

**Consequence per NEXT_ROUTE's decision gates:** Step 2 (M4) is NOT yet
justified; diagnose first. The M1 report's third section stands only for
skew/dynamic until the residual is explained.
