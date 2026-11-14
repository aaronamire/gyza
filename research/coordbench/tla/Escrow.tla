------------------------------- MODULE Escrow -------------------------------
(* One conserved budget B, two sides, a partition that comes and goes.      *)
(*                                                                          *)
(* Pool = FALSE: a side spends only from its own slice; slices move only    *)
(* while connected (escrow / demarcation).                                  *)
(* Pool = TRUE:  a side spends whenever the spend IT KNOWS OF leaves room;  *)
(* during a partition each side knows only its own spending.                *)
(*                                                                          *)
(* The first keeps spent <= B for every interleaving and every partition    *)
(* schedule. The second is the negative control: TLC must find overspend.   *)
EXTENDS Naturals

CONSTANTS B, MaxUnit, Pool

Sides == {"A", "B"}
Other(s) == IF s = "A" THEN "B" ELSE "A"

VARIABLES slice, spent, known, connected
vars == <<slice, spent, known, connected>>

Total == spent["A"] + spent["B"]

Init == /\ slice \in {f \in [Sides -> 0..B] : f["A"] + f["B"] = B}
        /\ spent = [s \in Sides |-> 0]
        /\ known = [s \in Sides |-> 0]     \* the other side's spend, as last seen
        /\ connected = TRUE

Spend(s, c) ==
    /\ IF Pool THEN spent[s] + known[s] + c <= B ELSE c <= slice[s]
    /\ spent' = [spent EXCEPT ![s] = @ + c]
    /\ slice' = IF Pool THEN slice ELSE [slice EXCEPT ![s] = @ - c]
    /\ known' = IF connected THEN [known EXCEPT ![Other(s)] = spent'[s]] ELSE known
    /\ UNCHANGED connected

Transfer(s, c) ==
    /\ connected /\ ~Pool /\ c <= slice[s]
    /\ slice' = [slice EXCEPT ![s] = @ - c, ![Other(s)] = @ + c]
    /\ UNCHANGED <<spent, known, connected>>

Split == connected /\ connected' = FALSE /\ UNCHANGED <<slice, spent, known>>

Heal == /\ ~connected /\ connected' = TRUE
        /\ known' = [s \in Sides |-> spent[Other(s)]]
        /\ UNCHANGED <<slice, spent>>

Next == \/ \E s \in Sides, c \in 1..MaxUnit : Spend(s, c) \/ Transfer(s, c)
        \/ Split \/ Heal

Spec == Init /\ [][Next]_vars

NoOverspend == Total <= B
Conserved == Pool \/ (slice["A"] + slice["B"] + Total = B)
=============================================================================
