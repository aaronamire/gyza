# CoordBench — prior art

One paragraph per item. "Verified" means read from the arXiv/ACL abstract page
or search result on 2026-10-25, or from this repo's own close reading in
`research/prior_art/FINDINGS_PRIOR_ART.md`. Anything not checked is marked
**unverified**. No claim here says CoordBench is the first of anything; each
paragraph states what is measured differently.

**ALEM** — Tessera, Szecsenyi, Barker, Rutherford, Paglieri, Scannell, Gouk,
Crowley, Rocktäschel, Storkey, *Benchmarking Open-Ended Multi-Agent
Coordination in Language Agents*, arXiv 2606.08340 (v1, 6 June 2026).
Verified from the abstract: a JAX benchmark on Craftax-like survival dynamics
(exploration, crafting, trading, combat), procedurally generated coordination
tasks, adjustable difficulty; 13 LLMs evaluated zero-shot in homogeneous teams
average ~6% normalised return; communication is reported as the largest
contributor to coordination in ablations; scored by base-task return and a
separate coordination reward. Team size and the format of the communication
channel are **unverified** (not in the abstract). Difference: ALEM scores
open-ended task return in a rich world; CoordBench scores safety-style
invariant violations (overspend of one conserved budget, duplicate
irreversible executions) in a deliberately minimal world, adds scheduled
network partitions, and compares LLM chat against hand-written non-LLM
policies over a structured medium, with every action signed and graded from a
log alone.

**SILO-BENCH** — Zhang et al. (11 authors), *SILO-BENCH: A Scalable
Environment for Evaluating Distributed Coordination in Multi-Agent LLM
Systems*, ACL 2026 long paper (2026.acl-long.1354), arXiv 2603.01045.
Verified from the ACL page/search result: role-free, 30 algorithmic tasks with
exact answers in three levels (aggregation, mesh, global shuffle); 1,620
experiments over 54 configurations varying protocol, agent count and three
frontier LLMs; reports a "Communication-Reasoning Gap" and zero Level-III
success beyond 50 agents. Difference: SILO-BENCH measures whether LLM agents
compute a correct answer from siloed information; CoordBench measures whether
agents *avoid violating shared constraints while acting* (budget, at-most-once
irreversible work) under deadlines and partitions, and includes non-LLM
contenders, so it can separate the medium from the reasoner (see the plan's
confound controls).

**LatentMAS** — Zou, Qiu, Li, Yang, Tieu, Lu, Shen, Tong, Choi, He, Zou, Wang,
Yang, *Latent Collaboration in Multi-Agent Systems*, arXiv 2511.20639 (v1 25
Nov 2025, v4 3 Aug 2026). Verified from the abstract: training-free; agents
exchange last-layer hidden states through a shared latent working memory
instead of text; nine reasoning/code benchmarks (names **unverified**);
reports up to +14.6% accuracy, 70.8–83.7% fewer output tokens, 4–4.3× faster
inference. Difference: LatentMAS changes the medium *between copies of an
LLM* and scores answer accuracy on reasoning tasks; CoordBench's structured
medium is a small hand-designed signal vector exchanged by non-LLM policies,
and it scores constraint violations and duplicated irreversible actions, not
answer accuracy. CoordBench does not test latent-space communication.

**Interlat** — Du, Wang, Bai, Cao, Zhu, Cheng, Zheng, Chen, Ying, *Enabling
Agents to Communicate Entirely in Latent Space*, arXiv 2511.09149 (v1 12 Nov
2025, v5 13 July 2026). Verified from the abstract: agents exchange
continuous last hidden states, with a learned compression step; outperforms
fine-tuned CoT and single-agent baselines, works across heterogeneous models,
up to 24× faster with compression. Tasks and exact metrics **unverified**.
Difference: same as LatentMAS — Interlat learns a latent channel between LLMs
and measures task performance; CoordBench measures invariant safety and
communication bytes for a fixed, interpretable signal schema with no training.

**MAST** — Cemri et al., *Why Do Multi-Agent LLM Systems Fail?*, arXiv
2503.13657, NeurIPS 2025 Datasets & Benchmarks. Verified: 14 failure modes in
three categories (v3: system design issues, inter-agent misalignment, task
verification; v2 called the first "specification issues"), from 7 frameworks,
200+ tasks, 6 annotators; MAST-Data of 1600+ annotated traces; an LLM-as-judge
annotator. Difference: MAST is a post-hoc taxonomy of failures in traces;
CoordBench defines two failure classes mechanically (overspend magnitude,
duplicate irreversible execution) and counts them from a signed log with no
judge. CoordBench's `text_chat` transcripts could be MAST-annotated later;
that is not in scope.

**MultiAgentBench (MARBLE)** — Zhu et al. (11 authors), *MultiAgentBench:
Evaluating the Collaboration and Competition of LLM agents*, arXiv 2503.01935,
ACL 2025 long (pp. 8580–8622). Verified: milestone-based KPIs for
collaboration/competition quality; compares star, chain, tree and graph
topologies and strategies (group discussion, cognitive planning). Repository
URL **unverified** (two candidates seen). Difference: MultiAgentBench varies
the *topology and prompting strategy* of LLM-to-LLM text communication;
CoordBench varies the *medium* (text vs. structured decaying signals vs.
surprise-gated signals) and includes non-LLM policies, and grades hard
invariants rather than milestones.

**CommNet / DIAL / TarMAC** — Sukhbaatar, Szlam, Fergus, *Learning Multiagent
Communication with Backpropagation*, NeurIPS 2016; Foerster, Assael,
de Freitas, Whiteson, *Learning to Communicate with Deep Multi-Agent
Reinforcement Learning* (RIAL/DIAL), NeurIPS 2016; Das et al., *TarMAC:
Targeted Multi-Agent Communication*, ICML 2019. (Standard citations; venues
not re-checked this session — treat as **unverified** in detail.) These learn
continuous message vectors end-to-end with the policy (CommNet: averaged
hidden-state broadcast; DIAL: gradients through the channel during
centralized training; TarMAC: attention-based targeted messages). Difference:
CoordBench's `field` and `surprise_only` signals are hand-specified with fixed
semantics (intent, commitment, confidence, staleness, load, budget slice) and
nothing is trained, so a result cannot be attributed to learning a code. The
surprise gate resembles event-triggered / learned-gating communication in this
literature only loosely; no equivalence is claimed.

**CALM theorem and coordination avoidance** — Hellerstein's CALM conjecture
(*The Declarative Imperative*, SIGMOD Record 2010), proved by Ameloot, Neven
& Van den Bussche (PODS 2011 / JACM 2013), surveyed in Hellerstein & Alvaro,
*Keeping CALM*, CACM 2020: a program has a coordination-free consistent
implementation iff it is monotone. Bailis et al., *Coordination Avoidance in
Database Systems*, PVLDB 8(3), 2014: invariant confluence (I-confluence) is
necessary and sufficient for coordination-free invariant preservation. (Venue
details from the repo's prior-art notes; `FINDINGS_PRIOR_ART.md` records that
an earlier summarizer invented claims about Bailis — the paper does not
mention escrow or demarcation.) Relevance: "spend ≤ B" is **not** I-confluent
under concurrent decrements, and "execute irreversible task at most once" is
not monotone, so this theory predicts that *no* coordination-free contender
can guarantee both invariants under a partition **without** pre-partitioning
the resource. CoordBench does not test the theory; it measures how often each
contender violates these two non-confluent invariants and what it pays in
value to avoid doing so.

**Escrow transactions** — O'Neil, *The Escrow Transactional Method*, ACM TODS
11(4), 1986. Verified via the repo's reading: concurrent commutative updates
to an aggregate are admitted against reserved quantities (inf/val/sup bounds);
single-sided and commutative by its own stated scope. Relevance: the `field`
contender's escrowed budget slices are this technique applied per agent, and
`research/escrow/FINDINGS.md` already measured that, in this codebase, escrow
removes the loss but converts it into forgone gain. CoordBench reuses the
technique; it does not extend it.

**Demarcation protocol** — Barbará & Garcia-Molina, *The Demarcation
Protocol: A Technique for Maintaining Constraints in Distributed Database
Systems*, VLDB Journal 1994 (an EDBT 1992 version exists — **unverified**
here). Verified via the repo's reading: each site holds a local limit and may
act without coordination while inside it; limits are changed by an explicit
transfer protocol; the authors state it applies to linear arithmetic
constraints. Relevance: the shared budget B is exactly such a linear
constraint, and the `field` contender's slice-rebalancing requests are a
demarcation limit transfer. Under a partition a transfer cannot complete, so
demarcation predicts zero overspend and some stranded budget — CoordBench
reports both. The duplicate-execution invariant is not linear arithmetic and
is outside demarcation's scope; it is handled by claims, which diverge under
partition.
