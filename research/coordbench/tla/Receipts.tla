------------------------------ MODULE Receipts ------------------------------
(* Completion receipts across two board replicas that can be partitioned.   *)
(*                                                                          *)
(* Legacy = TRUE models gyza's board as it is: a completed row is           *)
(* first-writer-wins PER REPLICA (merge_completion_direct) and a completed  *)
(* row's claim is never merged (merge_claim_direct). Legacy = FALSE models  *)
(* coordbench/receipts.py: a grow-only set, merge = union, winner derived.  *)
(*                                                                          *)
(* A partition is not a separate variable. It is the scheduler declining to *)
(* fire Deliver, which TLC explores for every interleaving.                 *)
EXTENDS Naturals, FiniteSets, Sequences

CONSTANTS Tasks, MaxExec, Legacy

Replicas == {"A", "B"}
Other(r) == IF r = "A" THEN "B" ELSE "A"

VARIABLES rs,      \* rs[r]     : receipts held by replica r
          q,       \* q[r]      : receipts in flight TO replica r
          issued,  \* every receipt ever produced (ground truth, never read by a replica)
          clock    \* clock[r]  : replica r's logical clock

vars == <<rs, q, issued, clock>>

Receipt == [task : Tasks, by : Replicas, hlc : Nat]

Before(x, y) == \/ x.hlc < y.hlc
                \/ (x.hlc = y.hlc /\ x.by = "A" /\ y.by = "B")

Of(S, t) == {x \in S : x.task = t}

\* The canonical winner is a pure function of the set.
Winner(S, t) ==
    IF Of(S, t) = {} THEN [task |-> t, by |-> "none", hlc |-> 0]
    ELSE CHOOSE x \in Of(S, t) : \A y \in Of(S, t) : x = y \/ Before(x, y)

Add(S, rc) ==
    IF Legacy
    THEN IF Of(S, rc.task) = {} THEN S \cup {rc} ELSE S   \* first writer wins
    ELSE S \cup {rc}                                       \* grow-only

Max(a, b) == IF a > b THEN a ELSE b

Init == /\ rs = [r \in Replicas |-> {}]
        /\ q = [r \in Replicas |-> <<>>]
        /\ issued = {}
        /\ clock = [r \in Replicas |-> 0]

\* Execution is never refused (WORLD.md §4): a replica may execute a task it
\* already believes complete. That is what a duplicate is.
Execute(r, t) ==
    /\ Cardinality(issued) < MaxExec
    /\ LET rc == [task |-> t, by |-> r, hlc |-> clock[r] + 1] IN
         /\ clock' = [clock EXCEPT ![r] = @ + 1]
         /\ issued' = issued \cup {rc}
         /\ rs' = [rs EXCEPT ![r] = Add(@, rc)]
         /\ q' = [q EXCEPT ![Other(r)] = Append(@, rc)]

Deliver(r) ==
    /\ q[r] # <<>>
    /\ LET rc == Head(q[r]) IN
         /\ rs' = [rs EXCEPT ![r] = Add(@, rc)]
         /\ clock' = [clock EXCEPT ![r] = Max(@, rc.hlc)]
    /\ q' = [q EXCEPT ![r] = Tail(@)]
    /\ UNCHANGED issued

Next == \/ \E r \in Replicas, t \in Tasks : Execute(r, t)
        \/ \E r \in Replicas : Deliver(r)

Spec == Init /\ [][Next]_vars /\ \A r \in Replicas : WF_vars(Deliver(r))

-----------------------------------------------------------------------------
Quiescent == \A r \in Replicas : q[r] = <<>>

TypeOK == /\ \A r \in Replicas : rs[r] \subseteq Receipt
          /\ issued \subseteq Receipt

\* RECEIPT PRESERVATION. Once everything in flight has landed, every replica
\* holds every receipt that was ever produced.
Preservation == Quiescent => \A r \in Replicas : rs[r] = issued

\* Both replicas name the same winner for every task.
WinnerAgreement ==
    Quiescent => \A t \in Tasks : Winner(rs["A"], t) = Winner(rs["B"], t)

\* ... and it is the true first execution, not merely an agreed one.
WinnerIsFirst ==
    Quiescent => \A r \in Replicas, t \in Tasks : Winner(rs[r], t) = Winner(issued, t)

\* The duplicate count each replica derives equals the true one.
DupCount ==
    Quiescent => \A r \in Replicas, t \in Tasks :
        Cardinality(Of(rs[r], t)) = Cardinality(Of(issued, t))

\* A replica never loses a receipt it held.
NeverDropped == [][\A r \in Replicas : rs[r] \subseteq rs'[r]]_vars

\* Every execution is eventually known everywhere.
Converges == <>[](\A r \in Replicas : rs[r] = issued) \/ []<>(~Quiescent)
=============================================================================
