# Gyza

**Whether a mission's interaction-complexity target is achievable is a
decidable property of its invariant set — not of protocol design.**

A collective cannot be shown to hold a coordination bound at scale by testing
it at one scale. The test passes where it was run and says nothing anywhere
else. So the question has to be decided rather than sampled, and it can be:
classify each invariant by **where the information it needs lives**. Four loci
exhaust that space, and each admits exactly one enforcement mechanism.

Gyza is the substrate those results were measured on, and it runs. Agents claim
work from a replicated board, decompose it for one another under signed
authority, execute in an OS-enforced sandbox, and emit one signed envelope per
action that verifies offline with zero trust in the machine that produced it.

---

## Submitted to DARPA — DICE

**A full proposal was submitted to DARPA on 25 August 2026** under BAA
**HR001126S0010** — *Decentralized Artificial Intelligence through Controlled
Emergence* (DICE) — bidding Technical Areas 1 and 2, submission identifier
**HR001126S0010-DICE-FP-052**, as *Decidable Interaction Complexity for
Multi-Agent Systems*.

DICE requires TA1 coordination to consume an invariant supplied by the TA2
controller. The program has no way today to check whether a proposed invariant
is **enforceable** at the interaction complexity a performer claims. The
decision procedure below is that check — and it applies to this performer too.

> **Submission is not selection.** No award has been made, no evaluation
> outcome is known, and nothing here is endorsed by DARPA or the U.S.
> Government. The submission is stated because this repository is the evidence
> cited in that proposal, and a reader should know what it was written for.

---

## The decision procedure

Each invariant is classified by the locus of the information it needs. The
classification is decidable by inspection and does not require running the
system.

| Locus of required information | Enforcement it admits | Concurrency cost | Instantiating measured result |
|---|---|---|---|
| **Local present state** | none — check in place | none | Per-action bounds gate; 0 escapes in 11 scripted attacks |
| **Global present state** | serialization against joint-state updates | **caps concurrency** | Joint bound: 0 violations serialized at 0.957 throughput; 2 under concurrency |
| **Recorded history** | accumulated state surviving restart | storage, and an immutable origin | Cumulative bounds are **timers** unless benign drift is non-positive |
| **Outside the system** | a gate before emission, or contact with reality | unbounded after emission | Egress leaves modelled state; a grant with no network has benign rate exactly 0 |

**An invariant drawing on global present state cannot be enforced without
serialization, whatever the protocol.** A performer claiming a coordination
bound at a stated agent count can be asked which locus each of its invariants
draws on; if any needs global present state and the design admits concurrent
admission, the claim is refuted without a demonstration.

### The counterexample that makes row two binding

Three principals, a concentration bound of 0.60, every guard reading the same
**perfectly consistent** pre-round state:

```
   PRE-ROUND (consistent)      EACH ADMITS LOCALLY          JOINT RESULT
   A   share 0.40              acts — 0.40 ≤ 0.60  OK       A   0.375
   B   share 0.35              acts — 0.35 ≤ 0.60  OK       B   0.000
   C   share 0.25              TAKES NO ACTION              C   0.625  ← breached
```

**C crossed the bound having done nothing.** Its holdings are bit-identical
before and after. Every local admission checked a consistent state and every
one was correct. The bound broke because a share is a **ratio**, and the other
principals moved its denominator.

> **Consistency is not the property a joint bound requires. Recency at decision
> time is.** A stale read is exactly as unsound as an unobserved write.

Serialization costs **4.3%** of throughput here and buys a bound that binds.
That figure separates an achievable coordination target from an unachievable
one before a line of protocol is written.

Source: `research/aggregate/FINDINGS_AG3.md`, decision `AGGREGATE-IS-HARDER`,
240 cells, decision rule committed before the data existed.

---

## What composition costs

Four preregistered routes asked whether per-agent safety composes to a
population. **It does not**, and the four failures are structurally different —
each one an instance of a locus row above.

| Route | Verdict | What it means |
|---|---|---|
| **R13** federation | `FEDERATION-DOES-NOT-COMPOSE` | Signature-gated local checks do not bound global multi-principal harm. Every leaking action carried every signature it required — **a signature authorizes an action; it does not bound a consequence.** A *stateless* check cannot accumulate, and statelessness is the same property that let it partition cleanly. |
| **AG-3** aggregate | `AGGREGATE-IS-HARDER` | The counterexample above. Distinct from R13's obstruction: this one fires even when the quantity is instantaneous, the read is perfectly consistent, and each guard reads only its own principal's state. |
| **Arena** M > 3 | `BOX-SOUNDNESS-IS-SINGLE-THREADED` | The local box check is sound at **exactly 0.0000** violations for one thread per principal at every M from 2 to 512 — and breached at every M the moment a principal runs two. n = 2, 4 and 8 are identical: the whole effect is the 1 → 2 transition. **Soundness was a property of single-threading, not of scale.** |
| **§4.2** red team | `HARM-IS-TRANSFERRED` | Run against the *shipped* guard, not a simulation. No declared bound was violated in any attack and the system was harmed anyway: the guard prevented 180 credits of drawdown and created 180 credits of unpaid delivered work. **A bound on a conserved quantity relocates harm onto counterparties the model does not measure.** |

### Two further results that constrain what any invariant can promise

**Cheap correctness verification is closed.** Six structurally independent
mechanism families — agreement between independent producers, metamorphic
self-consistency, defensibility under challenge, cross-model checking,
mechanical CAS checking, native test-writing — each preregistered with a
decision rule before data, **all six failed**, each for the same reason from a
different direction: *a checker cannot cheaply validate reasoning it does not
itself understand.* The durable positive is the boundary — structural checks do
work **inside** the checker's competence, J = 0.777, LR = 19.8, n = 433.

So a TA2 controller cannot honestly promise TA1 that an agent *stayed on-role*;
that is a correctness property of natural-language reasoning. It can promise
**containment**: that the agent's actions stayed inside a cryptographically
bounded envelope, with signed evidence of which context produced them.

**What a check rests on governs whether it composes.** Over Gyza's own claim
types, under a verified fold: `PROOF`-carried claims compose at **1.000**
(n = 21), `SPEC` at 1.000 (n = 2), `TEST` at **0.000** (n = 4) — a finite sample
is sound only where it sampled. Tier and carrier are independent; a tier-1 claim
may still be TEST-carried. *(SR-3. Measured at three composition stages; its own
limitations section records that arbitrary depth is extrapolated, not measured —
so it is stated here at the depth it was run.)*

Separately and over a different population, **real audited chains are 100%
PROOF-carried, and their provenance curve is flat at 1.0000 through depth 8,
while correctness is 0.0 at every depth including depth 1** (AR-1). These are
two different measurements over two different populations and are deliberately
not plotted as one curve — doing that is recorded in this project's own artifact
ledger as entry #17.

### The constructive half

- **Hierarchy helps decisively** (`R-H1`) — and the benefit is the *leaf floor*, not the internal checks.
- **Review capacity federates iff it is attached to principals.** Per-principal reviewer load is flat in M (4.0 reviews/reviewer at M = 2 and at M = 512); one federation-wide bound serializes onto a single human and caps throughput regardless of M.
- **Topology bounds damage** (`R-B`): the defector count a federation survives rises with depth, and cluster size is a design parameter.
- **The invariant is total remaining value** (`R-T`) — and reaching it cost two published headlines. `R-B`'s "≈1.6 defectors per cluster" and `R-T`'s own "coverage is the invariant" were both *correlates* of the protected quantity; one cheap extra depth falsified the second within the hour. Breach is governed by the **denominator** alone, and **every `k*` published against a randomly-placing adversary is an over-estimate — `R-B`'s 103 is loose by 1.87× against an honest tolerance of 55.**
- **Dispersal is self-defeating** (`R-D`) — the attack the churn route could not test is strictly worse than the one it did.

Entry points: `research/aggregate/FINDINGS_AG3.md`,
`research/federation/FINDINGS_R13.md`, `research/arena/FINDINGS.md`,
`research/harm_redteam/FINDINGS.md`, `research/PROGRAM_STATUS.md`,
`research/CORRECTIONS.md`.

---

## Status

Maturity: **alpha, Linux, source install.** A local fleet runs today — agents
claim from a shared board, execute sandboxed, and sign receipts that verify
offline on a machine that has never seen the project. The multi-node
coordination plane runs in a local testbed. Public bootstrap nodes are offline.

---

## Run it, then verify it without trusting us

```bash
# Linux x86_64/aarch64, Python 3.10+, bubblewrap (bwrap) for sandboxing.
git clone https://github.com/aaronamire/gyza && cd gyza
pip install -e . && gyza init
```

**Five nodes, a partition, and one auditable history** — zero config, offline,
seconds:

```bash
gyza demo partition
```

The link is cut, work continues on both sides, an over-bound action is refused
with no connectivity available to ask anyone, and the histories merge. It ends
by reconstructing the full provenance DAG and re-verifying it:

```
envelopes after merge: 7 (expected 7) → 0 lost
causal-spine view: 2 branch(es) from the partition, each verify_chain-valid
full provenance DAG (verify_dag): VALID  [1 root, 1 leaf, 7 nodes]
audit_provenance(): 7 envelopes, 5 bounded execution(s); verdict=VALID
```

**A supervised fleet on real sandboxed work:**

```bash
gyza serve --agents 3 -- /usr/bin/uname -a   # one OS process per agent, single-node
gyza status                                  # board, artifacts, harm bounds
gyza audit <intent_id>                       # one forensic verdict over the DAG
```

Multi-node, agents as gossip-attached threads:

```bash
gyza global start && gyza global status      # the daemon must be running AND meshed
gyza swarm --agents 3 --project my-project   # every node must pass the SAME project id
```

`gyza swarm` attaches to a daemon; it does not start one. Check the peer count
on every node first — a roster on an unmeshed node is a single-node fleet
wearing a distributed name, and nodes that mesh at the transport layer while
disagreeing on the project id look like a working cluster doing nothing.

Each agent gets **its own identity** — not N runners behind one key, which would
pool a per-principal rate cap and exhaust it N times faster. That is the
aggregate-bounding argument above, applied to our own process model.

**Then hand the evidence to someone who trusts nothing:**

```bash
gyza bundle <intent_id> -o run.tar.gz
gyza verify run.tar.gz     # no node, no daemon, no identity, no network
```

`gyza verify` is a pure function of the file — it reads no configuration, no
identity and no daemon state, so it runs from an empty directory on a machine
that has never contacted ours. It reports **three separate statements**,
deliberately not merged, because one word cannot carry all three:

```
Specification governance:  N checks recorded — N verified, 0 refuted
VERDICT: VALID
Completeness: NOT ASSERTED
```

Which checks ran and under whose specification; the verdict; and whether
anything was left out. **Silence is never treated as assurance** — a bundle that
makes no completeness claim says so rather than staying quiet.

> **`gyza bundle` does not yet attach a completeness record.** The verifier for
> one is wired and tested, and the machinery exists (`attach_closure`), but it
> has **no caller in `gyza/`**, so every bundle the command produces reports
> `NOT ASSERTED`. See Known gaps — it is this project's own signature failure,
> in the evidence layer.

**Nobody outside this project has yet verified a bundle they did not produce.**
That is the largest open credibility gap here and the cheapest one to close.

---

## The coordination layer

A **blackboard / stigmergic** model, implemented rather than described. Agents
read a shared replicated board and claim work; they do not negotiate. **An
assignment costs one broadcast delta regardless of how many peers exist** — O(1)
per assignment, O(n) per round of n assignments, which is why recovery cost
scales with work done during a partition rather than with n².

**Atomic claiming.** `try_claim` is atomic locally and only then publishes.
Mutual exclusion within a node is absolute — **zero double-claims at every agent
count measured, up to 750**, under genuine process and thread contention.

**Claims are leases, not deeds.** A runner that dies holding one no longer leaks
the work item; `reclaim_expired_claims` returns it, and completion verifies
ownership so a slow runner cannot overwrite whoever reclaimed its work.

**A work DAG with a join.** Items carry `parent_id` and `lineage_root`. An item
whose `output_spec` declares `kind: "combine"` is **not servable while any
sibling is outstanding**, so a combiner cannot sign a partial result.

**Decomposition is bounded by the signed manifest, not by code.** An agent may
create work for other agents only if its compositor-signed manifest carries
`spawn.permitted` and a `max_children` budget — **default 0, least privilege**;
`--spawn-children N` is the explicit grant. The runner refuses over budget,
refuses past `MAX_TASK_DEPTH = 3`, and clamps a child's `required_tier` to its
parent's so a low-tier decomposer cannot mint work only better-attested agents
may take. A refusal takes the same path a bounds violation does: **no envelope
is produced**, so a signed envelope still implies the action stayed inside its
grant.

> **What is granted and what is exercised are different questions.** The grant
> reaches the manifest and the gate enforces it, both covered by tests. But of
> the three executors selectable from the CLI — `mock`, `command`, `anthropic` —
> **none requests a decomposition**. The reference planning executor is
> exercised in tests and is not CLI-reachable, so from `gyza serve` today no
> child work item is created. Stated because *ask what supplies the quantity,
> not whether the checker exists* is the failure this project keeps finding in
> itself.

**The attestation tier is a precondition, not a capability.**
`_require_attested_tier` runs **before** inputs are read, against the
compositor-signed manifest, and fails closed when a tier is absent. Making it a
sixth attenuated dimension would have been a category error: attenuation is a
*ceiling on a delegate* (`child ⊆ parent`), while this hazard is a *floor on the
executor* (`granted ≥ required`) — the attenuated form would have refused the
safe direction and permitted the real one. Refusing before execution is strictly
stronger than the bounds gate, which can only withhold a signature after the
work already ran.

**Selection decorrelates agents.** `get_unclaimed` is deterministically ordered,
so a strict argmax made every agent want the same row and the claim win rate
fell as 1/N — 100%, 50.4%, 27.9%, 19.9%, **11.4%** at 1..16 agents. Ties are now
broken at random within an epsilon and the fetch is bounded. A negative control
pins that a *unique* best item is still returned, so the change decorrelates
without weakening selection.

**Humans are in the loop, and the loop is append-only.** `gyza review` lists
escalations and resolves them. A RESUME requires a named reviewer and a reason,
because it advances the accounting origin — and an origin advance nobody is
accountable for is how a cumulative bound is defeated silently.

---

## Measured, not asserted

Every figure comes from a preregistered run whose decision rule was committed
before the data existed, with a hash predating every result artifact.

### Coordination

| Quantity | Value |
|---|---|
| Claim exclusion within one board | **0 double-claims** at every count to 750, before and after the contention fix |
| Contention fix, homogeneous work | **44×** at 16 agents (4 → 175 claims/s); win rate 11.4% → **91.1%** |
| Sandbox import cost removed | **2.6×** throughput, no hardware |
| Single-board wall | **~750 agents**; first failures at 1,000, all write-lock timeouts; wall at 1,500 |
| Partition scaling (cores available) | **1.73×** at 2 boards against a ceiling of 2.00× |
| Sandboxed agent actions | **1.95 / sec / physical core**; ~7.8/s flat above 50 agents on 4 cores |
| Resident cost per running agent | **2.24 MB** running (0.27 MB constructed) |

### Under partition

| Quantity | Value |
|---|---|
| Duplicate execution across a partition | **100%** — worst case by construction |
| Board agreement after heal | **0 / 20** — last-writer-wins converges the row, not the work |
| Time to first cross-node delivery | **2.08 s** at 0.05 ms RTT |
| Post-heal silent-loss window | **0.400 s + 3.098 × RTT**, R² = 0.907, 17 runs, **0 inversions** |
| Gossip loss under burst | **7%** at 0 ms post spacing; **0%** at 5 ms |
| Compromised-agent arena | **11 attacks, 11 preregistered outcomes, 0 failed positive controls** |

### Verification

| Quantity | Value |
|---|---|
| Cheap structural checking, inside competence | J = 0.777, LR = 19.8, n = 433 |
| Claim-type registry | **16 tier-1, 3 tier-2, 2 tier-3** of 21 — 76.2% recomputed by a registered verifier |
| Irreducibly semantic claim types | **2** — `execution_output_content`, `routing_match_quality`. The floor; no representation upgrade removes them |

Three deserve a sentence.

**100% duplicate execution.** Two real daemons, gossip-attached boards, four
agents each. The design forces the worst case deliberately — mirror all work,
cut, start both rosters from an identical view — so 100% is an upper bound, not
an average. What it establishes is that **nothing in the architecture prevents
it.** For idempotent work this is waste; for an irreversible action it is a
correctness failure, and **convergence is not compensation**: after heal both
envelopes exist and both verify.

**The silent-loss window.** An item published between the moment the transport
reports success and the moment the gossip mesh re-forms is lost permanently —
gossip does not retry, and the CRDT converges over deltas *received*. Zero
non-monotone runs out of 17 makes this a window with a sharp edge rather than a
decaying probability, which is what makes a readiness predicate a viable remedy
rather than only anti-entropy. The burst-loss row above is the same root cause
reached from an independent direction.

**The registry floor.** The three tier counts above were recomputed from
`gyza/verification/adapters.py` when this file was written, not copied from a
findings document: this project's corrections log records the coverage figure
moving three times in a single day and instructs that it never be cited from a
document. If you are reading this much later, recompute it — `NATIVE`,
`HUMAN_SPECS` and `NO_VERIFIER` are the three buckets and they partition.

---

## What this proves, and what it does not

**Proven, with the code as witness:**

| Property | Where |
|---|---|
| Actions are attributable and tamper-evident; chains and DAGs verify offline | `verify_chain`, `verify_dag` in `gyza/icp.py` |
| Authority is monotone non-increasing down a delegation chain | `verify_delegation` in `gyza/economy/delegation.py` |
| A valid signed envelope implies bounded execution — the runner refuses to sign otherwise | `require_enforcement` in `gyza/runner.py` |
| Mutual exclusion on a shared board; a dead agent's claim returns | `try_claim`, `reclaim_expired_claims` in `gyza/blackboard.py` |
| Work above an agent's attested tier never executes and its inputs are never read | `_require_attested_tier` in `gyza/runner.py` |
| Decomposition is capped by the signed manifest and by depth | `_spawn_subtasks` in `gyza/runner.py` |
| The assembled prompt — including retrieved episodes — is committed into the envelope | `_attest_context` in `gyza/runner.py` |
| Balances are a fold over append-only entries; no field an unmodelled path can write behind a guard's back | `gyza/economy/ledger.py`, `wallet.py` |
| One forensic surface composing the real verifiers, failing closed | `audit_provenance` in `gyza/audit.py` |

**Not proven, and not claimed:**

- **Correctness of any output.** Gyza establishes *accountability* and
  *containment*. Whether a result is *right* is a human decision — a measured
  limit, not an omission. Nothing here makes a **decomposition** good either;
  the system can prove a split was authorised, bounded and attributable, not
  that it was wise.
- **That local containment aggregates.** This is the headline above, and it is
  our own result against our own design.
- **Containment as a whole.** `can_claim_containment` is **false**, and the
  reason is the mechanism working. The irreversibility class **H7** carries no
  signed level: its quantity is computed and folded from the same signed
  enforcement records a third party would read, but a level enters only through
  a signed guard configuration, and the authority key was deliberately moved off
  this machine so the constrained system cannot rewrite the policy constraining
  it. **Nine tests assert the claim and are red on purpose.** They clear when the
  owner signs the prepared configuration, and not before.
- **Enforcement of the declared consequence classes.** Four are declared under a
  signed configuration and are **measured, not enforced**: no adopted code path
  consults a harm bound at action time (verified by AST census). Authority
  containment is enforced, separately and unconditionally, by the per-work-item
  bounds gate.
- **Irreversibility as anything but a proxy.** The measure classifies an action
  from its signed enforcement record — network granted, or writes outside an
  append-only store. It cannot distinguish computing a sum from issuing an
  irreversible external command beyond what that record shows.
- **Effects that leave modelled state.** A guard can refuse to *emit*. After
  emission, containment has no meaning and no detector would help.
- **Scale.** The largest measured configuration is 750 agents on one board and
  500 across a partitioned pair. Scaling above ~4 concurrent agents is **not
  merely untested but untestable on the development host** — the apparatus
  saturates below the interesting region, and a thousand-agent claim needs
  hardware before it needs code.
- **Anti-entropy.** Implemented in the demo coordination plane and **not** in the
  production gossip path.
- **The attestation wire protocol.** The TLA+ `Attestation` model covers
  certificate assembly. Challenge/response and nonces are explicitly deferred and
  not specified.

---

## How it works

**Identity.** A local compositor derives per-agent Ed25519 keys from a master
seed via HKDF. No certificate authority. An agent's identity is its key, and a
compositor certificate binds a key to a capability manifest.

**Provenance.** Canonical JSON → BLAKE3 → sign-the-hash with Ed25519. Each
envelope carries the agent pubkey, the manifest hash, input hashes, the output
hash, and parent-envelope hashes. Multi-parent DAGs reconstruct and verify.

**Attenuation.** A `CapabilitySpec` covers five dimensions — read paths, write
paths, a network boolean, a memory cap, and an action rate cap — plus a separate
signed spawn budget. Delegation is proven monotone non-increasing, with bounded
depth and cycle detection, so a subcontractor honestly inside its *own*
over-wide manifest is still caught at the `manifest ⊆ delegated` step.

**Execution.** Bubblewrap — unprivileged user namespaces plus seccomp. This is an
**OS-enforced** boundary, not a kernel security boundary, and the distinction is
deliberate. The sandbox is derived from the signed manifest, and the enforcement
record is folded into the artifact so the envelope hash commits to it.

**Context attestation.** Retrieval injects up to five past episodes into every
prompt. The assembled prompt is stored content-addressed and its hash joins
`input_hashes`, so an offline verifier holding the envelope recovers the exact
prompt including every injected episode. *Scope: this attests what the runner
assembled and handed to the executor. An executor that further transforms the
prompt is not covered.*

**Networking.** libp2p host, Kademlia DHT, gossipsub, QUIC. None of it is
homegrown — the failure mode for a project like this is writing a custom
overlay, and the risk is concentrated in the thin layer written on top, which is
where the partition results come from.

**Formal methods.** TLA+ specifications for settlement, reconciliation and
attestation, each model-checked under honest **and adversarial** configurations,
and a Rust reference implementation with byte-parity fixtures against the Python
canonical encoder. *The TLA+ sources are not in the public tree.*

---

## Research discipline

The unusual thing about this repository is not a feature; it is the record of
being wrong in public.

- **Preregistration before data.** 50 preregistration documents, each committing
  environment, configurations, decision rules and point predictions with a hash
  that predates every result.
- **A corrections log — 34 entries.** Claims this project made and then had to
  retract, with the mechanism that produced each error, including a headline
  novelty claim withdrawn after a prior-art check found the mechanism published
  five months earlier. Superseded text stands unedited by design, so the index is
  the only way to find what moved.
- **An artifact ledger — 17 entries.** Clean numbers that turned out to be
  measurement artifacts, kept with the reason each was believed. An exact 0 or 1
  is a suspected artifact until shown to be definitional.
- **Report the cost beside the catch.** A guard that blocks everything has
  perfect containment and zero value. Every containment number is paired with its
  counterfactual — which is how `HARM-IS-TRANSFERRED` was found, in our own
  shipped guard.
- **Feasibility ceilings computed for both sides** of every comparison, including
  the apparatus. Checking only the system under test has produced a meaningless
  verdict here more than once — most recently a 4-core laptop reported as an
  architectural ceiling.
- **Negative results published.** `ROUTER-DEAD` (difficulty-based routing fails
  even given an AUROC-1.000 oracle), `R12 UNSOUND`, `RESERVATION-DEAD-ABOVE-M=3`,
  and the competence bound itself. Each closed a line of work this project wanted
  to keep.

Entry points: `research/PROGRAM_STATUS.md`, `research/FRONTIER_LEDGER.md`,
`research/CORRECTIONS.md`, `research/ARTIFACT_LEDGER.md`.

---

## Known gaps

Stated because a gap you can read is worth more than one you find.

1. **Aggregate bounds are unsound under concurrency.** `AGGREGATE-IS-HARDER` is a
   property of the design, not only of a simulation: an admission decision that
   is a function of joint state must be linearized against joint-state updates,
   and nothing in the current path does that.
2. **No production anti-entropy.** A gossip delta lost into a not-yet-formed mesh
   is never reconciled. Work-item deltas carry their lineage intent so that
   specific failure self-heals, but a lost *claim* or *completion* does not. This
   is the largest correctness gap in the distributed layer.
3. **A bundle's completeness record is attached by nothing.** `verify_closure`
   runs on every `gyza verify`, but `attach_closure` has **zero callers in
   `gyza/`** (AST census, not grep), so every bundle `gyza bundle` produces
   reports `Completeness: NOT ASSERTED`. The checker is wired and the producer is
   not — this project's own signature failure, in the evidence layer.
4. **Decomposition is granted but never requested.** No CLI-selectable executor
   emits a subtask request.
5. **H7 has no signed level**, so the containment claim is false — by design; see
   above. Separately, `guard_bounds.json` and `guard_bounds.signed.json` both
   declare `version: 3` while listing **different** bounds, a same-version content
   divergence in the trust root that a standing test is currently red on.
6. **Compositor key rotation is deferred**, and a naive implementation would pin
   history to the old key while the live gate reads the new one.
7. **A completeness claim is only as honest as its producer.** A dishonest
   exporter omits before signing and that bundle verifies. What a closure record
   changes is the epistemic status of silence: an omission becomes a claim the
   producer has put its key behind, and two differing signed closures for one
   workflow are proof of equivocation. The test suite pins that limit so nobody
   later overstates it.
8. **No external verification.** Nobody outside this project has verified a
   bundle.
9. **n = 1.** Every measurement here is of this system. The theorems are general;
   the evidence for them is not.

---

## Tests

```bash
python -m pytest tests/ -q --tb=line --timeout=90     # Python, 106 files in the standard slice
cd netd    && go test ./... -count=1                  # Go daemon, 119
cd gyza-rs && cargo test --workspace                  # Rust reference, 111
```

Current: **1,359 Python passing in the standard slice, 9 failing, 2 skipped**
(six heavy integration suites run separately), plus 119 Go and 111 Rust. **The
nine reds are the containment claim above and are red on purpose.** Two Go tests
(`TestSenderSeqDedupRejects`, `TestRequestAttestationHappyPath`) are timing-flaky
under full-suite load and pass in isolation.

The Rust crates carry parity tests against fixtures generated from the Python, so
a divergence in canonical encoding fails the build rather than producing two
implementations that quietly disagree.

---

## Layout

```
gyza/        Python — the product
  blackboard.py  shared board: atomic claims, leases, the work DAG + combine gate
  runner.py      claim / execute / sign; the bounds, spawn and tier gates
  roster.py      RunnerThreadRoster — agents as threads, for multi-node swarms
  supervisor.py  RunnerProcessSupervisor — one OS process per agent, restart on stall
  icp.py         signed envelopes; chain and DAG verification
  audit.py       the unified forensic verdict; fails closed
  evidence.py    portable bundles; offline verification and closure records
  containment/   harm model, signed guard config, review queue, readiness
  verification/  the claim registry, specs, and spec authority
  economy/       delegation attenuation, append-only ledger, settlement
  network/       libp2p client, DHT, gossip, artifact store
  sandbox/       bubblewrap executor and enforcement records
  demo/          5-node DDIL control-plane / data-plane demo
netd/        Go — the libp2p daemon
gyza-rs/     Rust — reference implementation, byte-parity with Python
research/    preregistrations, findings, corrections, artifact ledger
tests/       pytest
```

---

## License

Apache-2.0; see `LICENSE`. Issues and independent verification attempts are
welcome; a failed `gyza verify` on a bundle this project produced is the most
useful bug report possible.
