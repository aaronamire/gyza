# The commit hurdle for irreversible work

Status: **derived and checked by exact dynamic programming
(`hurdle_dp.py`, `hurdle_dp.json`). No learned policy has been compared to
it** — H5.1 and H5.2 of the program are not tested. 2026-11-11.

Prior art: this is optimal stopping under uncertainty with the option to wait
(Arrow & Fisher 1974; Henry 1974; Dixit & Pindyck 1994 — cited from standard
knowledge, not re-read). Nothing here is new; it is the form the program's
conjecture I1 needs before it can be tested.

## The model

An agent may execute an irreversible task of value `v` and cost `c`. If
another agent has already executed it, the agent's execution earns nothing
and incurs a duplicate penalty `w` on top of the wasted `c`.

* Its last evidence that the task was open is `a` epochs old; others execute
  the task with hazard `h` per epoch, so its belief is `π = (1 − h)^a`.
* Each epoch it may **commit** or **wait**. While it waits the task stays
  exposed to the same hazard, and with probability `g` fresh information
  arrives (the view catches up; the partition heals), after which it commits
  only if the task is open.
* It has `d` epochs before the deadline.

    W(π, d) = max( πv − c − (1−π)w ,  g·π(1−h)·(v−c)⁺ + (1−g)·W(π(1−h), d−1) )
    W(π, 0) = max( πv − c − (1−π)w , 0 )

## Results

**1. With no time left, the hurdle is static:**

    commit  ⇔  v ≥ (c + (1 − π) w) / π

It rises with the age of the evidence and with the penalty, and equals `c`
when the evidence is fresh. DP and formula agree to `3·10⁻¹⁶`.

**2. If waiting is free, the hurdle is infinite.** With no hazard while
waiting and any chance of information before the deadline, committing early
on a stale belief is never optimal: waiting keeps the option to commit at
the deadline and adds the chance of learning the truth first. The premium is
`G·(1 − π)(c + w) > 0` for every `v`.

> **A closed form written before the DP was run claimed a finite hurdle
> here** — `(v − c)/(c + w) ≥ (1 − π)/(π(1 − G_d))`. It compared "commit
> now" against "wait and lose the task if no information comes", forgetting
> that the agent can still commit at the deadline. The DP returned `inf`
> where the formula returned a number. The formula was wrong and is deleted;
> the mistake is kept here because the DP is what caught it.

**3. The option premium is priced by the cost of waiting, not by the
uncertainty alone.** With a hazard while waiting (`h = 0.05`, `g = 0.1`,
`c = w = 1`):

| evidence age `a` (d = 10) | 0 | 2 | 4 | 8 | 15 |
|---|---|---|---|---|---|
| hurdle `v/c` | 1.00 | 1.45 | 1.95 | 3.11 | 5.81 |

| epochs to deadline `d` (a = 4) | 0 | 1 | 5 | 10 | 15 |
|---|---|---|---|---|---|
| hurdle | 1.455 | 1.503 | 1.707 | 1.946 | 2.118 |

| information rate `g` (a = 4, d = 10) | 0 | 0.05 | 0.1 | 0.2 | 0.4 | 0.8 |
|---|---|---|---|---|---|---|
| hurdle | 1.455 | 1.663 | 1.946 | 2.757 | 4.866 | 8.379 |

| duplicate penalty `w` (a = 4, d = 10) | 0 | 0.5 | 1 | 2 | 5 |
|---|---|---|---|---|---|
| hurdle | 1.473 | 1.709 | 1.946 | 2.419 | 3.837 |

So the hurdle **rises** with observation age, with the chance that
information is about to arrive, and with the penalty, and **falls** as the
deadline approaches (the option expires). At `g = 0` it collapses to the
static hurdle: an agent that expects never to learn more should not wait.

## What this says about the "native signal" for irreversibility

* It is a **threshold on value that depends on the age of evidence**, not a
  price: it multiplies the bar an action must clear rather than adding a
  cost per unit of a resource. That part of conjecture I1 is right.
* The two inputs it needs are **staleness** (`a`, which sets `π`) and the
  **information arrival rate** (`g`). A "confidence" field is `π`; a
  "staleness" field is `a`. Conjecture S1 — "the dual of a staleness
  constraint is an age-weighted confidence discount" — is, in this model,
  the statement `π = (1 − h)^a`, and the discount is exactly geometric in
  age. That is a definition, not a discovery.
* The sign on `g` is the non-obvious one, and it is the testable prediction:
  **a signal that says "fresh information is coming" should make agents
  more reluctant to commit irreversible work, and a signal that says "you
  are cut off for good" should make them less reluctant.** A partition
  detector therefore has two opposite uses depending on what the agent
  believes about the heal.

## How this meets CoordBench

`contenders.py` has a hard version of the rule as the **ownership guard**:
heartbeats give each agent the age of its evidence about every other agent;
an irreversible task whose hash-owner has gone silent is left to the owner's
side. That is the limit `w → ∞` of the hurdle for non-owners together with
Proposition 4 of `partition_bound.md` (a pre-agreed owner makes exclusivity
free). The soft hurdle — a value bar that scales with silence — is not
implemented.

## Not done

H5.1 (learned commit thresholds match the hurdle) and H5.2 (a learned
staleness signal is monotone in age and causally discounts stale claims)
need a multi-agent game with an irreversible action and a delayed channel.
A single agent trained on this stopping problem would reproduce the DP if
training works at all, which would show that RL can solve a three-variable
stopping problem and nothing about signals. The experiment worth running is
the two-agent one; it has not been built.
