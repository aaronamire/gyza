# M3 — learned signalers and the shadow price

Confirmatory. Preregistration: `../prereg/M3.md`, commit `6792672`. Data:
`../runs/m3/confirm.jsonl` (27 models: 9 configurations × training seeds
100–102, 3,000 steps, evaluation seed 10000, 4,000 episodes). Scoring:
`../analyze_m3.py` → `analysis_m3.json`. Reasoning behind each hypothesis:
`../M3_PREANALYSIS.md`.

## Things to know before reading any number

1. **The run was interrupted by a machine crash after 18 models and
   resumed.** Before resuming, one finished model was retrained from scratch
   and reproduced its weight hash and score exactly. The nine missing models
   were then trained through the unmodified training function.
2. **`run_m3.py` gained a grid two minutes after the prereg commit** that
   lists exactly the nine preregistered configurations. No training or
   analysis code changed.
3. **`analyze_m3.py` was written after the prereg**, from its thresholds,
   before any confirmatory value had been read, and smoke-tested on
   throwaway 20-step models.
4. **The planted control reproduces** (probe R² 1.000, dispersion ratio
   0.000, interchange slope 1.000), so the run is not void.
5. Everything is a toy: 8 agents, 12 opportunities, one budget, one game.

## Decision rules (for `d=2, K=1`, median of three seeds; all three shown)

| id | threshold | values (seeds 100, 101, 102) | result | predicted |
|---|---|---|---|---|
| **H3.1a** law of one price | dispersion ratio ≤ 0.10 and below `K=0`; R²(τ, log λ*) ≥ 0.70 | ratio 0.020, 0.014, 0.024 (`K=0`: 0.171, 0.177, 0.173); R² 0.850, 0.888, 0.836 | **HOLDS** | holds |
| **H3.1b** aggregate decodes log λ* | probe ≥ 0.70; shuffled ≤ 0.05; beyond private facts ≥ 0.30 | probe 0.745, 0.812, **0.678**; shuffled −0.003 ×3; beyond-private 0.532, 0.517, 0.530 | **HOLDS** on the median; one seed is under 0.70 | holds |
| **H3.1c** causal use | slope ≥ 0.25, r² ≥ 0.50; poor/rich slope gap ≤ 0.10; same-price donor shift < ½ random donor shift | slope 0.391, 0.514, 0.332; r² 0.710, 0.741, 0.541; gap 0.091, 0.127, 0.047; shift ratio 0.495, 0.423, **0.644** | **HOLDS, barely** — see below | holds |
| **H3.2** decodability tracks performance | Spearman ≥ 0.70 in ≥ 2 of 3 seeds | −0.17, 0.45, −0.41 | **FAILS** | holds — **wrong** |
| **NEG** a first-round message carries the sender's price | R²(msg → own price) > R²(msg → log λ*), all seeds | 0.478 > 0.262; 0.513 > 0.291; 0.385 > 0.208 | **HOLDS** | holds |
| **P-DIM** d=2 beats d=1 by ≥ 0.05 with slope heterogeneity, < 0.05 without | margin on / off | on: **0.020** (paired 0.014, 0.046, 0.012); off: **0.054** (paired 0.032, 0.049, 0.054) | **FAILS, and in the opposite direction** | fails — correct that it fails |
| **H3.3** each training approach finds one price | H3.1a's dispersion test for discrete-gated and ES | discrete: ratio 0.031, 0.042, 0.025, R² 0.80 — passes. ES: ratio 5.108, 0.116, 0.123 — fails | **FAILS** (ES) | discrete holds, ES uncertain |

Gap closed (share of the autarky → oracle gain captured): `K=0` 0.20;
`d=1,K=1` 0.53; `d=2,K=1` 0.55; `d=4,K=1` 0.57; `d=2,K=2` 0.59; discrete
0.52. Predicted "about one half, not near 1" — correct, and it bounds every
claim below.

## What holds

Agents that can exchange one round of two numbers end up acting on nearly
one price. Dispersion of implied prices falls from 17% of autarky's (no
communication) to 2%, the common price tracks the true shadow price
(R² 0.85), what an agent receives linearly decodes the price well beyond
what the agent already knew (0.53 of the residual variance), swapping in
another episode's messages moves behaviour in the direction of that
episode's price, and a single outgoing message is about the sender's own
price rather than the global one — the global price exists only in the
aggregate. The discrete, gated channel reaches the same place at slightly
lower performance. This was the prediction and the data agree with it.

## What does not, and what it does to the claim

**H3.1c passes on margins too thin to lean on.** The same-price-donor
control passes at 0.495 against a threshold of 0.5, with one seed at 0.644.
Read plainly: replacing an agent's incoming messages with those of an
episode that has *nearly the same price* still moves its implied price about
half as much as a random episode does. **Roughly half of what the messages
do to behaviour is not the price.** The poor/rich gap passes at 0.091
against 0.10, and in all three seeds poor agents respond more than rich ones
(0.44/0.35, 0.58/0.45, 0.36/0.31): a price would move everyone alike. The
honest statement is "the aggregate contains the price and agents use it",
not "the aggregate is the price".

**H3.2 fails, and the reason is in the curves.** The linear probe reaches
0.77–0.85 by the first checkpoint after initialisation (step 300), when the
model has closed at most 0.31 of the gap (0.27, −0.10, 0.31). Over the remaining 2,700
steps performance doubles and decodability is flat or drifts down (0.85 →
0.70 in seed 102). Ten of the eleven checkpoints lie after the probe
saturates, so the rank correlation is over a plateau. Two consequences:
* The checkpoint grid could not have resolved the rise. That is a rule-4
  failure of the prereg (the feasibility section checked the probe's ceiling,
  not whether the sampling could see it move) and it is mine.
* What the grid *can* show, it shows: after step 300, getting better at the
  task is not accompanied by becoming more linearly decodable. `d=2, K=2`
  says the same thing from another side — the best performer (0.59) has
  last-round probe R² of 0.12–0.24. That comparison was not preregistered
  and is exploratory.

**P-DIM fails in the direction opposite to the theory.** The pre-analysis
derived that a second number is needed when demand slopes differ and not
when they are equal. Measured: the second number is worth 0.020 with
heterogeneous slopes and 0.054 without. The failure was predicted from
exploration; the sign of the heterogeneity-off margin was not. The
derivation in `M3_PREANALYSIS.md` is first-order and assumes the receiver
uses a slope estimate it may not need; it should be treated as refuted for
this game, not as awaiting a better test.

**ES did not train.** Gap closed −1.35, −0.41, −0.64: worse than no
communication at all, with overspend two to six times the gradient
models'. As stated in the prereg this is an optimizer too weak at this
budget, not evidence about signals. H3.3 is therefore established for two
of three training approaches and untested for the third.

## A hole in the instrument, found by the smoke test

At initialisation every model has dispersion ratio 0.000–0.002 — better
than any trained model — because an untrained network implies the same
constant price for everyone. **Dispersion alone is satisfied by a model that
ignores its inputs.** H3.1a is protected by its R²(τ, log λ*) clause. H3.3
as preregistered names only "H3.1a's dispersion test", which a degenerate
model would pass; both readings are reported above and they agree here
(discrete passes both, ES fails both), so no verdict turns on it.

## Reported, not a decision criterion

Shifting the received aggregate along the linear probe direction moves the
implied price with slope 0.42, 0.46, 0.30; an orthogonal shift of equal
size gives −0.20, −0.27, +0.23. In exploration the two were
indistinguishable for d ≥ 2; here the probe direction is used and the
orthogonal one is not consistently.

## The claim this supports

**Signalers that capture about half of the available gain behave as if they
shared one price, and the received aggregate carries it. The aggregate also
carries about as much again that is not the price, and decodability of the
price does not track how well the agents do.** "Learned messages are dual
variables" is stronger than the evidence. The prior-art verdict
(`../prior_art/2026-11-11_learned_signals_as_duals.md`: gap stands on two
searches, not established) is unchanged.

## Not established

Any other game, n, or noise level; rate versus regret (the noise grid was
not in the confirmatory run); M4 (no learned bidder has been trained);
anything about ES.
