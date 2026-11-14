# Prior-art check — do learned messages encode shadow prices?

Date 2026-11-11. Claim checked: *"no published work probes freely learned
multi-agent messages (trained on task reward only) for the dual variables of
the constraints the agents coordinate under."* This repeats the check in the
program document, which that document says must be re-run before any M3
claim.

| query (web, standard) | closest results | verdict |
|---|---|---|
| `emergent communication multi-agent reinforcement learning learned messages encode Lagrange multipliers shadow prices probing` | Gupta et al., *Networked MARL with Emergent Communication*, arXiv 2004.02780; *On the Role of Emergent Communication for Social Learning*, arXiv 2302.14276; an ICLR 2024 paper using representation probing on learned communication; *Communicating Plans, Not Percepts*, arXiv 2508.02912 | probing of emergent messages exists; none of it for constraint multipliers. The search summary: "didn't turn up any paper showing that learned messages … encode Lagrange multipliers or shadow prices" |
| `emergent prices learned communication agents resource allocation "dual variable" OR "shadow price" interpretability emergent protocol 2025 2026` | Johanson et al., *Emergent Bartering Behaviour in MARL*, arXiv 2205.06760 (prices emerge as ACTIONS and vary with local abundance); *Mitigating Emergent Collusion in LLM Pricing Agents*, arXiv 2609.13037 | price-like behaviour emerges; not studied as a message code, not compared to an LP dual |

Also carried from the program document (not re-verified here): Agorio et al.
(arXiv 2406.01782) and arXiv 2410.15335 communicate multipliers **by
design**; Cao et al. (ICLR 2018) probe negotiation messages for hidden
utilities; Lowe et al. (arXiv 1903.05168) on why decodability is not use.

**Verdict: the gap stands on two targeted searches; it is not established.**
Two caveats that bound what may be claimed even if the experiment succeeds:

1. Cao et al. is the methodological precedent (probe a learned message for a
   latent economic quantity). The honest framing is "the same probe, aimed at
   a dual variable instead of a private utility".
2. `M3_PREANALYSIS.md` shows the conjecture as stated is partly a tautology:
   any sufficient statistic for the optimal action decodes to `λ*`. The
   claim worth making is narrower — that the code is PRICE-like (invariant to
   primal changes that leave `λ*` fixed) rather than QUANTITY-like — and that
   claim has to be searched for again under its own name before publication.
