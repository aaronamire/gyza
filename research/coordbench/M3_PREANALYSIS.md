# M3 pre-analysis — what "learned signals rediscover shadow prices" can mean

Written 2026-11-11, before any confirmatory run. It changes the hypothesis
the program hands down (H3.1) because, as stated, that hypothesis is partly
ill-posed and partly a tautology. The reasons are arithmetic, so they are
given as arithmetic.

## 1. The setting

`n` agents, a shared budget `B`. Agent `i` holds opportunities with value
density `e^ℓ`; let `C_i(p)` be the total cost of its opportunities with
density at least `p` (its **demand curve**). The optimum accepts exactly the
opportunities above the price `λ*` that clears the budget:

    Σ_i C_i(λ*) = B.

Agent `i`'s **autarky price** `λ_i` clears its own share: `C_i(λ_i) = B/n`.

## 2. A single message cannot carry `λ*`

`λ*` is a function of every agent's demand curve. A message agent `i` emits
in the first round is a function of `C_i` and `B/n` alone. So **the first
message any agent sends cannot encode `λ*`**, whatever is learned; at best it
encodes something about `C_i`. `λ*` can appear only in (a) the *aggregate* an
agent receives, (b) an agent's *state* after receiving it, or (c) a message
sent in a later round. H3.1 ("a linear probe recovers `λ*` from messages")
must name which of these it means. Here: the **received aggregate** and the
**post-communication state**. The outgoing message is probed too, against
both `λ*` and `λ_i`, and the prediction is that it tracks the agent's own
quantities, not the global price.

## 3. "Price code" and "quantity code" are the same code to first order

Linearize demand at a reference price `p₀`:
`C_i(p) ≈ C_i(p₀) − s_i (p − p₀)` with slope `s_i > 0`. Then

    λ* − p₀  ≈  Σ_i (C_i(p₀) − B/n) / Σ_i s_i                       (1)
    λ_i − p₀ ≈  (C_i(p₀) − B/n) / s_i                                (2)

so `λ* − p₀ ≈ Σ s_i (λ_i − p₀) / Σ s_i`: **the clearing price is the
slope-weighted mean of the autarky prices** (the textbook result for a
linear exchange economy). Two consequences.

* A "quantity code" — send excess demand `C_i(p₀) − B/n` and slope `s_i` —
  and a "price code" — send `s_i λ_i` and `s_i` — are related by a fixed
  linear map. **No probe of an individual message can tell them apart**, and
  no experiment should claim to.
* Equation (1) needs **two** aggregates, a numerator and a denominator. With
  mean aggregation and one round, a `d = 1` message is sufficient only when
  slopes are equal across agents; with heterogeneous slopes `d = 2` is
  sufficient to first order and more adds only curvature. With more rounds a
  scalar can iterate toward the price (tâtonnement), so rounds substitute
  for dimension.

That gives a prediction made before any model is trained:

> **P-DIM.** With one round, `d = 2` beats `d = 1` by a clear margin when
> demand slopes are heterogeneous, and by little when they are not;
> `d = 4` adds little over `d = 2`; a second round narrows the gap between
> `d = 1` and `d = 2`.

## 4. Decodability of `λ*` is close to a tautology

Any representation sufficient to act optimally determines `λ*`, because the
optimal action *is* a threshold at `λ*`. A probe that finds `λ*` in a
well-performing agent's state has found that the agent performs well. This is
the objection Lowe et al. (arXiv 1903.05168) make in general, and it applies
here with full force.

What is **not** a tautology:

1. **The law of one price.** Each agent's behaviour defines an *implied
   price* `τ_i` — the density at which its acceptance crosses ½. An agent
   that ignores messages uses its share and has `τ_i = λ_i`; these differ
   across agents (measured within-episode variance ≈ 1.2 in log units). An
   agent can also use messages to do something that is not price-taking —
   e.g. learn a better *share* and still act at its own price for that
   share. Price coordination is the specific outcome `τ_i = τ_j` for all
   `i, j`. The **dispersion ratio** `Var_i(τ_i) / Var_i(λ_i)` is 1 under
   autarky and 0 under a common price. It is measurable from behaviour with
   no probe at all.
2. **Linearity.** That `log λ*` is a *linear* function of the received
   aggregate, rather than merely recoverable from it, is a property of the
   code, not of sufficiency.
3. **Causal use in the price direction.** Shifting what every agent receives
   along the probe direction, by an amount the probe reads as `+δ`, should
   move every agent's implied price by about `δ` — regardless of that
   agent's own type — and reduce spending. A shift of equal norm orthogonal
   to the probe direction is the control.
4. **Beyond what the agent already knew.** `λ*` is partly predictable from an
   agent's private facts and the public share (measured `R² ≈ 0.56` here,
   because agents share an episode-level richness). The aggregate must
   explain the *residual*.

## 5. The hypotheses as they will be tested

`PREREG_M3.md` states them with thresholds. In words:

* **H3.1a (behaviour).** Learned signalers obey the law of one price: the
  dispersion ratio is small, and the common implied price tracks `λ*`.
* **H3.1b (information).** The received aggregate linearly decodes
  `log λ*` on held-out episodes, the shuffled control does not, and the
  aggregate explains a substantial share of what private facts leave
  unexplained.
* **H3.1c (causal).** Intervening along the probe direction moves implied
  prices in the predicted direction with a slope of the right order, and the
  orthogonal control moves them less.
* **H3.2.** Decodability rises during training and tracks the share of the
  autarky-to-oracle gap that is closed.
* **P-DIM** as above.
* **Negative-control prediction.** The outgoing first-round message decodes
  the agent's *own* autarky price better than it decodes `λ*`.

A result of the form "the probe finds `λ*` but the dispersion ratio is near
1, or the intervention does nothing" is a **negative** result for the
program's thesis and will be reported as one.

## 6. What this experiment cannot show

* That *LLM* agents, or agents in the CoordBench world, do any of this. The
  game is the convex-budget constraint in isolation.
* That prices are *necessary*. The linear-equivalence point in §3 means the
  experiment can show agents converge to **one price**, not that they
  communicate **in prices**.
* Anything about exclusivity or irreversibility (M4, M5).
