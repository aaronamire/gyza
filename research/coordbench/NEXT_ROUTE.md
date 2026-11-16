# GYZA-NC — next route

Written 2026-11-15, after the held-out M1/M2/M6 and M3 results
(`milestones/M1_M2_M6_report.md`, `milestones/M3_report.md`). This is a plan,
not a preregistration: every confirmatory step below needs its own prereg
committed before its data.

## Recommendation in one paragraph

**Change the spine from "learned signals are the budget's shadow price" to
"the signal that pays is the dual of the constraint that binds under
decentralization — and in this world that is the assignment, not the
budget."** Do it in two moves. First, a one-day, zero-cost check that turns
my untested explanation of the M1 result into a number: re-solve the oracle
with ownership fixed and split every contender's loss into *ownership* and
*coordination*. Second, if that check comes out as expected, run M4 — the
exclusivity boundary with a learned bidder — as the confirmatory centrepiece,
with a prereg that carries the three design lessons M3 paid for. Everything
else waits behind those two.

## Why this route and not the others

What the held-out data established (large effects, tight intervals):

1. Contenders with fixed task ownership sit at D ≈ 0.16–0.68 whatever they
   emit; contenders that let anyone claim work sit at 0.02–0.19.
2. A messaging field buys nothing over the free delayed view.
3. Under partition the board family's ranking reverses along the credit
   axis; the ownership guard removes most duplicate irreversible work for
   free.

What it did not establish: that prices are the right signal. The price-only
contender never reaches the budget, so the one constraint with a non-zero
dual in the oracle is slack for it.

The reason is visible in `coordbench/oracle.py`: the reference LP treats
agents as *interchangeable machines*. Capacity is one pooled row per epoch
and ownership does not appear. That is the right upper bound and the wrong
object to look for duals in — a planner can reassign for free, so the LP
cannot price what the decentralized system is actually short of.

| option | verdict |
|---|---|
| **A. Rebuild the world so several constraints bind, keep the price hypothesis** | No. It invalidates the frozen benchmark and every held-out number, to rescue a hypothesis whose static form is already known (Kelly, Segal) and whose learned form came out half-supported. |
| **B. Write up ownership/partition as they stand** | Not yet. The results are solid but the explanation is my inference, at one N and one partition length. Publishable only after Steps 1 and 4. |
| **C. More M3 on the budget game** | No. The answer is in: one price emerges, the aggregate carries it and about as much again, decodability does not track performance. More seeds would tighten a claim that is already the size it is going to be. |
| **D. M4 learned bidder** | **Yes, second.** It is where the data points (the constraint that binds is exclusivity), it has a sharp boundary that can fail (integral LP ⇒ item prices exist; integrality gap ⇒ they need not), the instrument and designed-signal baseline already exist (`learned/assign_game.py`), and it is CPU-only. |
| **E. LLM chat on the frontier** | Later, and only as a user decision. It is the fundable hook, but at an $8 cap it is a small-N pilot, and it adds a point to a frontier whose explanation should be settled first. |

## Step 0 — close out what exists (half a day, no decisions of substance)

* Commit, on `coordbench-nc`: the `run_m3.py` prereg grid, `analyze_m1.py`,
  `analyze_m3.py`, both reports, the journal, `analysis.json`,
  `analysis_m3.json`, `frontier.png`, `confirm.jsonl`, `explore.jsonl`.
* **User decision:** whether the two `rows.jsonl` files (about 17 MB
  together) are tracked. They are reproducible from the commit and seeds
  (verified byte-identical on resume), so the default is to track hashes and
  leave the rows out.
* Re-run the standing suites (CoordBench world and instrument tests, fast
  slice, Rust). They were not run on 14 November.
* Diagnose the invalid actions that view-rebalancing contenders emit (14–120
  of 300 episodes each). Small, but it is an unexplained count in a
  confirmatory table.

## Step 1 — the ownership decomposition (one day, CPU, exploratory)

**Question.** Is the fixed-ownership contenders' loss really ownership?

**Method.** Add a second reference to the oracle: the same LP with the
static shard assignment imposed (task j may only be started by its hash
owner; one capacity row per agent per epoch instead of one pooled row).
Owners are a pure function of the genesis record, so the grader can compute
it from a log exactly as it computes the free LP. Then for every contender

    D  =  (V_free − V_owned) / V_free      ownership loss
        + (V_owned − V_achieved) / V_free   coordination loss
        + overspend and duplicate terms, unchanged.

Run on **dev seeds first** (the held-out rows are spent; a second look at
them is exploratory and will be labelled so).

**What each outcome means.**

| outcome | reading | next |
|---|---|---|
| Price-only is within ~0.03 of `V_owned` in the unpartitioned cells | Given ownership, a price already coordinates almost perfectly; the whole gap to the board is the assignment. Confirms the route. | Step 2 |
| Price-only is far below `V_owned` | My explanation is wrong or incomplete: something else (delay, the serial local planner) is losing value. | Diagnose before anything else; Step 2 is not justified yet |
| `V_owned` ≈ `V_free` | Ownership costs a planner nothing; the loss is entirely how shard contenders act. | Same as above |

**Also read off:** the restricted LP's per-agent capacity duals. If they are
non-zero in skew and dynamic, "the world is a knapsack" (M0) was true of the
planner's problem only, and the benchmark already contains a second family
of prices without being rebuilt.

**Feasibility, both sides.** `V_owned ≤ V_free` by construction, so the
ownership term is in [0, 1]. Under churn the pooled capacity row is a
relaxation and the per-agent one must be defined for departed owners; if
that cannot be made a valid upper bound, churn cells are reported with the
bound's slack stated, not silently dropped.

## Step 2 — M4, confirmatory: the exclusivity boundary with a learned bidder

**Hypothesis.** Bidders trained on task reward alone, with a free message
channel, converge to signals that carry the *item prices* of the
configuration LP where those prices exist (1:1 assignment; additive
valuations), and fail to where they do not (complementarities with an
integrality gap) — and the failure tracks the gap.

**Already in hand (exploratory, 11 Nov).** For a *designed* price-taker:
regret 0.000 where the LP is integral, 0.25–1.00 on instances with a gap,
within-family correlation of gap and regret 0.59–0.98. No learned model has
been trained.

**Prereg requirements, each bought by a specific M3 failure.**

1. **Dense early checkpoints.** M3's decodability-versus-performance test
   put 10 of 11 samples after the probe saturated. Checkpoint on a log grid
   and state, in the feasibility section, at which step the pilot's probe
   reaches 90% of its final value.
2. **A degenerate-model control for every index.** An untrained model had
   near-zero price dispersion. Every pass condition must be shown to fail on
   (a) an untrained model and (b) a model with the channel cut.
3. **Margins that can be lost.** M3's causal test passed by 0.005 with one
   seed of three on the wrong side. Use at least five seeds and judge on a
   stated count of seeds, not a median of three.
4. **No evolution strategies** unless a pilot shows they train at the
   budget; otherwise the method comparison is two approaches and says so.
5. **The planted control first**, as in M3: a bidder that broadcasts the true
   LP prices must score R² ≈ 1 and regret ≈ 0 on integral instances, or the
   run is void.
6. **Prior art before the claim.** The assignment/auction duality is
   Bertsekas (1988) and the existence boundary is Kelso–Crawford and
   Gul–Stacchetti. What could be new is only the *learned* part. Record a
   targeted search under `prior_art/` before the prereg is committed.

**The result is worth having either way.** Boundary found: learned
coordination signals are prices exactly where prices exist. Boundary not
found: learned signalers do something that is not a price even where one
would do, which is a sharper negative than M3's.

**Cost.** CPU only. M3's 27 models took about 2.5 hours of one core; M4 at
five seeds across three instance families is of the same order.

## Step 3 — tie M4 back to the benchmark (two to three days, CPU)

Only if Step 2 finds the boundary. Add one contender to CoordBench: a board
whose claims carry a bid, resolved by price instead of first-writer. Test,
preregistered, whether it beats the plain board where Step 1 says assignment
binds hardest (skew, dynamic) and is no better where it does not (static).
This is the step that turns two separate findings into one argument.

## Step 4 — robustness of the three solid results (one to two days, CPU)

Before any write-up: about eight contenders (the frontier points and the
baselines), at N = 20 and N = 100, and partition lengths 5, 15 and 45.
Fresh held-out seeds, own prereg. The claim to test is ordinal — the ranking
and the reversal under partition survive — not the D values. N = 200 is
left out unless a timing pilot shows it fits; one N = 50 episode takes about
5 seconds and cost grows faster than linearly.

## Step 5 — LLM chat pilot (user decision; needs spend)

Not before Steps 1–2. Before asking for approval, compute and report the
ceiling: tokens per agent-epoch × agents × epochs × episodes at the cheapest
adequate model, against the $8 cap. My expectation is that this permits
N = 10 and a handful of seeds, which makes it a **pilot that places one
point on the frontier with wide error bars**, not a test of "chat is
dominated". If the ceiling does not allow even that, say so instead of
running something too small to read.

## Parked, with the reason

* **M5 (irreversibility hurdle, learned), M7, M8.** Sound, but they hang off
  whichever spine survives Steps 1–2.
* **The √T partition law in-world.** Needs variable partition length; folded
  into Step 4 as a by-product if the data allow, not a goal.
* **A CoordBench v2.** Only if Step 1 shows the restricted LP has no usable
  duals either.

## Decision gates

| after | if | then |
|---|---|---|
| Step 1 | decomposition confirms ownership is the loss | Step 2 |
| Step 1 | it does not | stop and diagnose; the M1 report's third section is withdrawn until it is understood |
| Step 2 | boundary found | Steps 3 and 4, then a write-up centred on assignment duals |
| Step 2 | not found | Step 4, then a write-up centred on the frontier and the partition trade-off, with M3 and M4 as measured negatives |

## What only the user can decide

1. Whether the spine changes as recommended. This reframes the program's
   headline; it is not mine to change silently.
2. Tracking of `rows.jsonl`.
3. Any API spend (Step 5).
4. Whether moving the G-Set receipts into core, pending since M0, is taken
   up now that the held-out run has shown the legacy board diverging in
   every partitioned episode.

## What would make this plan wrong

* If Step 1 shows price-only far below the ownership-restricted optimum, the
  premise of the reframing is gone.
* If the assignment game is too small (4 agents, 4 items) for a learned
  bidder to show anything but memorisation, M4 needs a larger instance
  family before it is worth preregistering. A pilot on dev instances settles
  this in an hour.
* The reframed claim may itself be known. "Decentralized systems should
  price the binding constraint" is close to textbook; what is defensible is
  the measurement and the learned boundary, and the prior-art search in
  Step 2 is there to find out before the claim is written, not after.
