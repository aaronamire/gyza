# Prior-art check — partition bound for a conserved budget

Date 2026-11-11. Claim checked: *"the (overspend, lost value) frontier of a
budget under partition is the newsvendor/overbooking frontier; zero overspend
forces escrow and costs the risk-pooling loss, ~0.2337·σ√T at critical load."*

| query | source | what it has | what it lacks |
|---|---|---|---|
| `escrow demarcation network partition conserved resource lower bound newsvendor risk pooling bounded counter CRDT expected loss` (web, standard) | Preguiça et al., *CRDTs: An Overview*, arXiv 1806.10254; Shapiro et al., *Just-Right Consistency*, arXiv 1801.06340; Balegas et al., SRDS 2015 (bounded counter) | the PROTOCOLS: rights partitioned among replicas, `donate` via demarcation, "proactively rebalancing reservations can avoid coordination for the vast majority of updates" | any expected-loss analysis, any lower bound, any link to inventory theory. The search summary says so explicitly |
| in-repo | `research/prior_art/FINDINGS_PRIOR_ART.md`, `research/escrow/FINDINGS.md` | close reading of O'Neil 1986 and Barbará & Garcia-Molina 1994; the measured fact that escrow "converts a realized loss into a forgone gain" | the quantity of the forgone gain as a function of anything |
| standard literature (NOT re-read this session) | newsvendor critical fractile; airline overbooking; Eppen (1979) on risk pooling and the √n law; Marschak & Radner (1972) static teams | every mathematical ingredient | the distributed-systems statement |

**Verdict: recombination, not discovery.** Each ingredient is textbook. The
note's contribution is (i) the statement that every partition-tolerant
protocol is dominated by an overbooked escrow split, with the check that
could have failed; (ii) the correction that the loss is the pooling term
`min(short, slack)` rather than per-side stock-out; (iii) the constant. It
may be claimed as "a newsvendor reading of escrow under partition, with a
verified constant", never as a new bound. A targeted search is not proof of
absence: an operations-research paper on "inventory allocation across
disconnected warehouses" would contain Theorem 2 outright, and probably
exists.
