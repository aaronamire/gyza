# The partition bound for a conserved budget

Status: **proved for the stated model; checked numerically; not mechanized in
a proof assistant** (§7). Written 2026-11-11. Every number below is produced
by `partition_lab.py` in this directory and stored in `partition_lab.json`.

**Prior art first.** Nothing here is new mathematics. The frontier is the
newsvendor / overbooking trade-off; the zero-overspend endpoint is risk
pooling in inventory allocation (the equal-fractile rule); the √T constant is
a two-line normal computation; the structural step (best response is a cap)
is a static team argument in the sense of Marschak–Radner. Escrow and
demarcation (O'Neil 1986; Barbará & Garcia-Molina 1994) are the protocols it
is about. What this note adds is the statement in distributed-systems terms,
a correction to the program's own theorem target (§2), and a check that could
have failed (§6). See `../prior_art/2026-11-11_partition_bound.md`.

---

## 1. Model

A budget `B` remains when the network splits into sides 1 and 2. During the
partition, side `k` meets **demand** `D_k ≥ 0`: the total cost of work it
could usefully execute. `(D_1, D_2)` has a known joint law. A
**partition-tolerant protocol** is a pair of measurable maps
`σ_k : D_k ↦ S_k ∈ [0, D_k]` — each side's spend depends on its own demand
only, because nothing crosses the partition. Shared randomness agreed before
the split is allowed.

Unit value density (every unit of cost spent on demand earns one unit of
value). Heterogeneous density is §5.

With `S = S_1 + S_2` and `D = D_1 + D_2`:

    overspend     O = (S − B)⁺
    lost value    L = (min(D, B) − S)⁺

`L` is regret against the **pooled** optimum, which spends `min(D, B)`. It is
not unserved demand: demand beyond `B` is lost by every protocol, including
the oracle, and charging it to the partition would blame the split for
scarcity.

## 2. A correction to the theorem target

The program document states the zero-overspend loss as "at least
`E[(D_k − s_k)⁺]` on each side". **That is not a lower bound on lost value**,
and it over-counts. If both sides run out (`D_1 > s_1` and `D_2 > s_2`),
escrow spends exactly `B` and so does the oracle: nothing is lost. Value is
lost only when one side is short **while the other has slack**:

    L_escrow(s) = min((D_1 − s_1)⁺, (s_2 − D_2)⁺) + min((D_2 − s_2)⁺, (s_1 − D_1)⁺)   (s_1 + s_2 = B)

(*Proof.* `S = min(D_1,s_1) + min(D_2,s_2) ≤ B`. If neither side is short,
`S = D` and `L = 0`. If both are short, `S = B` and `L = 0`. If only side 1
is short, `S = s_1 + D_2`, and `min(D,B) − S = min(D_1 − s_1, s_2 − D_2)`. ∎)

This is the **risk-pooling loss**: the value of the pooled budget that
splitting it destroys. It is strictly smaller than
`Σ_k (D_k − s_k)⁺` whenever both sides can be short at once.

## 3. Theorem 1 — the frontier is traced by caps

> **Theorem 1.** Let `D_1 ⊥ D_2`. For any weights `c_o, c_u > 0` and any
> policy `σ_2`, a best response of side 1 to `σ_2` is a **cap**:
> `σ_1(d) = min(d, s_1)`, where `s_1` satisfies
>
>     P(S_2 < B − s_1)  ≤  c_o / (c_o + c_u)  ≤  P(S_2 ≤ B − s_1).
>
> Consequently the set of achievable `(E[O], E[L])` has the same lower-left
> convex frontier as the cap policies alone: **every partition-tolerant
> protocol is weakly dominated by an escrow split `(s_1, s_2)` whose caps
> may sum to more than `B`.**

*Proof.* Fix `σ_2` and `D_1 = d`. Side 1 chooses `x ∈ [0, d]` to minimize

    h(x; d) = E[ c_o (x + S_2 − B)⁺ + c_u (min(d + D_2, B) − x − S_2)⁺ ].

By independence the law of `(S_2, D_2)` does not depend on `d`. Since
`S_2 ≤ D_2` and `x ≤ d`, we have `d + D_2 − x − S_2 ≥ 0`, so the loss term is
`min(d + D_2 − x − S_2, (B − x − S_2)⁺)`. For `x < d` the first argument is
strictly positive, so the loss term has slope `−1` in `x` exactly when
`x + S_2 < B`, and slope 0 otherwise; the overspend term has slope `+1`
exactly when `x + S_2 > B`. Hence for `x < d`

    ∂h/∂x = c_o · P(S_2 > B − x) − c_u · P(S_2 < B − x),

which is non-decreasing in `x` (so `h(·; d)` is convex on `[0, d]`) and
**does not depend on `d`**. The minimizer over `[0, d]` is therefore
`min(d, s_1)` for any `s_1` at which the derivative changes sign, which is
the displayed fractile condition.

So for any pair `(σ_1, σ_2)`, replacing `σ_1` by its cap best response does
not increase `c_o E[O] + c_u E[L]`, and then replacing `σ_2` likewise. Each
replacement is weakly improving, so for every weight vector the minimum over
all policy pairs is attained (or approached) by cap pairs. The lower-left
convex frontier of a set is determined by its support function over positive
weights, which gives the second claim. ∎

**The fractile condition is the newsvendor critical fractile**, with the
"demand" being the *other side's spend*: a side should hold its cap where the
probability that the other side leaves room equals `c_o / (c_o + c_u)`.

**What the theorem does not say.** It needs independence. If a side's own
demand is informative about the other's, the best spend is not a cap and can
even be non-monotone in demand (§6 has a three-point example with a gap of
0.167). That is not a loophole in the bound; it is the only way through it:
**information about the other side's demand, held before the split, is the
one thing that buys the loss back.** Consistency after the heal does not.

## 4. Theorem 2 — a protocol that never overspends is escrow, and what it costs

> **Theorem 2.** Let `D_1 ⊥ D_2`. If `P(O > 0) = 0`, then with
> `s_k = ess sup σ_k(D_k)` we have `s_1 + s_2 ≤ B`, and
> `E[L] ≥ E[L_escrow(s)] ≥ L* := min_{s_1 + s_2 = B} E[L_escrow(s)]`.
> At an interior minimizer the split **equalizes the stock-out probability**:
> `P(D_1 > s_1) = P(D_2 > s_2)` (for continuous demand).

*Proof.* If `s_1 + s_2 > B`, choose `u_1 < s_1`, `u_2 < s_2` with
`u_1 + u_2 > B`. Each event `{σ_k(D_k) > u_k}` has positive probability, and
by independence so does their intersection, on which `O > 0`. So
`s_1 + s_2 ≤ B`. Pointwise `S_k ≤ min(D_k, s_k)`, and `L` is non-increasing
in each `S_k`, so the protocol loses at least what escrow with caps `s` does;
raising the caps until they sum to `B` only lowers `L` further.

For the split: `E[L_escrow]` differs from `−E[min(D_1,s_1)] − E[min(D_2,s_2)]`
by a constant, and `d/ds E[min(D,s)] = P(D > s)`. Setting the derivative
along `s_2 = B − s_1` to zero gives the condition. ∎

The split is by **fractile, not by mean and not by headcount**. Measured on
an asymmetric pair (means 100 and 200, s.d. 50 and 40, `B = 300`): the
optimal `s_1 = 97.5` gives stock-out probabilities 0.452 and 0.448 and
`E[L] = 10.09`; an even split gives `E[L] = 31.99`, three times worse.

## 5. Theorem 3 — the price grows as √T

> **Theorem 3.** Let side `k`'s demand over a partition of length `T` be a
> sum of `T` i.i.d. per-epoch demands with mean `μ_k` and variance `σ²`, the
> sides independent, and the budget critically loaded, `B = (μ_1 + μ_2) T`.
> Then as `T → ∞`
>
>     L*            ~  c_esc  · σ√T,    c_esc  = (√2 − 1)/√π  ≈ 0.2337
>     E[O_free]     ~  c_free · σ√T,    c_free = 1/√π         ≈ 0.5642
>
> where `O_free` is the overspend of a protocol that spends all demand.

*Proof sketch.* By the central limit theorem
`D_k ≈ μ_k T + σ√T Z_k` with `Z_k` independent standard normals; by symmetry
the optimal caps are `s_k = μ_k T`. Then
`L_escrow/σ√T → min(Z_1⁺, Z_2⁻) + min(Z_2⁺, Z_1⁻)`, whose mean is
`2 · ¼ · E[min(|Z_1|, |Z_2|)]`, and
`E[min(|Z_1|,|Z_2|)] = 2E|Z| − E[max(|Z_1|,|Z_2|)] = 2√(2/π) − 2/√π`.
For free spending, `D − B ≈ σ√(2T) Z` and `E[Z⁺] = 1/√(2π)`. Uniform
integrability of the normalized sums gives convergence of the means. ∎

| T | `L*/(σ√T)` | `E[O_free]/(σ√T)` |
|---|---|---|
| 5 | 0.2329 | 0.5640 |
| 15 | 0.2335 | 0.5636 |
| 30 | 0.2321 | 0.5628 |
| 60 | 0.2339 | 0.5616 |
| 240 | 0.2335 | 0.5656 |
| predicted | 0.2337 | 0.5642 |

(400,000 draws per row, gamma per-epoch demand; the constants are already
within Monte Carlo error at `T = 5`.)

**Reading.** Keeping the invariant through a partition costs about 41% of
what breaking it would have overspent (`0.2337 / 0.5642`), and both grow as
the square root of the partition length. Away from critical loading both
terms are exponentially small in `|B − E D|/σ√T`: a partition is expensive
only when the budget was going to be *nearly* exhausted, which is the regime
a well-tuned system operates in.

**Heterogeneous density.** If value per unit cost varies, each side spends on
its best work first and its value is a concave function `v_k(S_k)` of spend.
Theorem 2's first part is unchanged (zero overspend ⇒ caps summing to at most
`B`); the split condition becomes "equalize the *expected marginal value* of
budget", `E[v_1'(s_1); D_1 > s_1] = E[v_2'(s_2); D_2 > s_2]`. The marginal
value of budget on a side is its local shadow price, so the optimal
pre-partition split **equalizes expected shadow prices across the sides** —
the point at which this note meets the duality thread of the program.

## 6. Checks that could have failed

1. **Exhaustive enumeration (Theorem 1).** For demand on `{0,…,4}` there are
   120 policies per side. All 14,400 pairs were enumerated on 12 random
   independent instances with random `B`; the convex frontier of *all* pairs
   and of the 25 *cap* pairs agree to 0 (max gap `0.00e+00` over 99 weight
   vectors, every instance).
2. **The control.** With dependent demands
   (`D_1=1→D_2=4, D_1=2→D_2=4, D_1=3→D_2=0`, `B=4`) the full frontier reaches
   `(0, 0)` and the cap frontier does not (gap 0.167). The first version of
   this control used *perfectly* correlated demands and showed gap 0 — which
   is correct (the even cap `B/2` is optimal there) and proved nothing. It
   was replaced.
3. **Constants (Theorem 3).** Table above.
4. **Fractile (Theorem 2).** §4.

## 7. Duplicated irreversible work

> **Proposition 4.** A task visible to both sides at the split, with value
> `v` and duplicate penalty `w`, executed by side `k` with probability `p_k`
> chosen without cross-side information, yields
> `v (p_1 + p_2 − p_1 p_2) − w p_1 p_2` under independent randomization. The
> maximum is at a corner `(1, 0)` or `(0, 1)`: **an ownership rule fixed
> before the split achieves the full value with zero duplicates.**

So exclusivity alone has **no** partition price. Mirrored execution
(`p_1 = p_2 = 1`, the "100% duplicate" measurement) is the worst case of an
avoidable choice, not a bound. Exclusivity becomes costly only through the
budget: the owning side may lack the slice to do the work, which is exactly
`L_escrow`. The two invariants have one price, and it is the budget's.

If the sides cannot break symmetry (no shared key, no shared randomness),
`p_1 = p_2 = p`, the optimum is `p = v/(v + w)` and duplicates occur with
probability `p²`; that is the cost of anonymity, not of partition.

## 8. Mechanization

Lean is not installed on this host (`lean`, `lake`, `elan` absent), and
installing a toolchain is a network download that was not attempted without
asking. What is machine-checked instead:

* Theorem 1 by exhaustive enumeration on finite instances (§6.1). This is a
  check of the statement on those instances, **not** a proof of the theorem.
* The protocol property "escrow never overspends, for every interleaving and
  every partition schedule" in TLA+ (`../tla/Escrow.tla`).

The key lemma to mechanize first is the pointwise identity of §2 and the
`d`-independence of `∂h/∂x`; both are finite case analyses and are the right
size for a first Lean file.

## 9. What this does not establish

* Independence of the sides' demands is an assumption. In CoordBench the
  sides share one task table and one clock, so their demands are correlated
  through time; §3's caveat applies and the measured loss can be *below* `L*`
  computed as if independent. If a contender beats the bound, check this
  first.
* Unit value density in Theorems 1 and 3.
* Two sides. For `m` sides the zero-overspend argument is unchanged; the
  frontier claim needs the best-response argument against the *sum* of the
  others' spends, which goes through verbatim, but the constants do not.
* The partition's start is taken as known to the protocol (caps are set at
  the split). A protocol that cannot tell when it is partitioned must hold
  its caps always, and then pays the pooling loss even while connected. That
  is the regime CoordBench's slice discipline is in.
