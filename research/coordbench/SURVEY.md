# CoordBench — Phase 0 survey

Written 2026-10-25 against `main` at `b58bf05`. Every `file:line` below was
read on that date. Nothing outside `docs/coordbench/` was written.

> Moved to `research/coordbench/` (tracked) on 2026-10-25 because `docs/` is
> gitignored (`.gitignore:50`) and the preregistration must be committed.

---

## 1. Map of the relevant substrate

| Component | Where | Language | What it gives CoordBench |
|---|---|---|---|
| Signed envelope | `gyza/icp.py:38` `ICPEnvelope` | Python | 14-field record: agent pubkey, manifest hash, `input_hashes`, `output_hash`, `parent_envelope_hash`, `timestamp_ns`, `tokens_in/out`, signature |
| Sign / hash | `gyza/icp.py:82` `compute_envelope_hash`, `:86` `sign_envelope` | Python | Canonical JSON (`allow_nan=False`) → BLAKE3 → Ed25519 over the digest. Ed25519 is deterministic, so a fixed seed gives byte-identical logs |
| Verify | `gyza/icp.py:101` `verify_envelope`, `:124` `verify_chain`, `:236` `verify_dag` | Python | Offline, no trust in the producer. `verify_chain` requires non-empty `input_hashes` at every hop |
| Convenience signer | `gyza/icp.py:354` `ICPSigner.sign_action` | Python | **Not usable as-is**: it stamps `time.time_ns()` (`icp.py:403`), which breaks determinism. CoordBench builds `ICPEnvelope` itself with the simulated tick as `timestamp_ns` and calls `sign_envelope` — same crypto, no reimplementation, no core change |
| Manifest hash | `gyza/identity.py:120` `manifest_hash_hex` | Python | Hash of a capability manifest dict; reused for each agent's `capability_manifest_hash` |
| Agent keys | `gyza/identity.py:147` `LocalCompositor` | Python | Writes a master key under `~/.gyza/`. **Not used** — a benchmark must not touch the host's identity. Agent seeds are derived from the run seed instead (thin adapter) |
| Claim board | `gyza/blackboard.py:199` `Blackboard` | Python + SQLite (WAL, file-backed) | `try_claim_direct` (`:386`) is an atomic test-and-set taking an **explicit** HLC tuple, so it is deterministic. `merge_claim_direct` (`:432`) is the gossip merge: LWW on `(hlc_l, hlc_c, node)`, refuses to touch completed rows. `merge_completion_direct` (`:507`) is first-writer-wins |
| HLC | `gyza/schema.py:90` `HLC` | Python | `now()` reads wall clock — **not used**; CoordBench passes tick-derived tuples to the `_direct` methods |
| Work item | `gyza/schema.py:34` `WorkItem` | Python | Requires a 384-dim float32 `desc_embedding`; CoordBench passes zeros. Has no cost/deadline/irreversibility fields — those live in the CoordBench task table, keyed by work-item id |
| Budget sub-allocation | `gyza/economy/subcontract.py:69` `Budget` (`try_allocate`, `refund`, `child`) | Python | Pure, in-process, enforces Σ children ≤ parent. This is the demarcation slice structure; reusable directly for escrowed local slices |
| Capability attenuation | `gyza/economy/delegation.py:86` `CapabilitySpec`, `:264` `verify_delegation` | Python | Not needed for the claim under test. Each agent gets one fixed manifest; no delegation |
| Sandbox | `gyza/sandbox/` (bubblewrap) | Python | Not used. Tasks are simulated, not executed; running 200 bwrap children per tick would measure the host, not coordination |
| Real network | `netd/` (Go, libp2p), `gyza/network/` | Go / Python | Not used. The partition is simulated at the message layer so it is seeded and exact. (`demo ddil_partition` shows the real one; mDNS rediscovery makes real loopback partitions cosmetic — CLAUDE.md §8) |
| TLA+ | `spec/` (gitignored) | TLA+ | Not used in Phase 1–4 |
| Tests | `tests/` (117 files) | pytest | Run with `~/dev/marshal/.os/bin/python -m pytest`. **Baseline has 9 intentional reds** (H7 unsigned; CLAUDE.md §3a). "All existing tests still pass" means "the same 9 fail and nothing else" |

### Prior in-repo work that bears directly on this claim

Read before designing; several results here predict CoordBench outcomes.

- `research/escrow/FINDINGS.md` — escrow drove unpaid work 80 → 0 **but both
  arms settled exactly the same total**: escrow "converts a realized loss into
  a forgone gain". Per-principal reservation (escrow) was perfect at M = 2 and
  indistinguishable from no guard from M = 4 upward. `CORRECTION_E1_PARTITIONED.md`
  shows a "0 violations" column was a 1e-9 float-tolerance artifact.
- `research/coordination/COORDINATION_IS_A_QUEUE.md` — the real claim board
  had **zero double-claims at every N** under process contention; duplicates
  can only come from replicas that diverge (i.e. partitions).
- `README.md` decision procedure — an invariant over *global present state*
  (a shared budget is one) cannot be enforced without serialization; escrow
  works by converting it into *local present state*.
- `research/prior_art/FINDINGS_PRIOR_ART.md` — the escrow/demarcation/
  I-confluence literature, read from the PDFs (and a record of a summarizer
  hallucinating claims about Bailis et al.).

## 2. Reuse classification

### Reuse directly (import, no wrapper)
- `icp.ICPEnvelope`, `icp.sign_envelope`, `icp.verify_envelope`,
  `icp.compute_envelope_hash`, `icp.verify_chain` / `verify_dag`.
- `identity.manifest_hash_hex`.
- `subcontract.Budget` for escrow slices.
- `blackboard.Blackboard` `_direct` methods for claims and merges.

### Thin adapter (inside `coordbench/`, no change to `gyza/`)
- **Deterministic signer**: seed → per-agent Ed25519 seed (BLAKE3 keyed
  derivation; key *derivation*, not signing), build the envelope with
  `timestamp_ns = tick`, call `sign_envelope`. Payload stored content-addressed
  next to the envelope; `output_hash = blake3(canonical payload)`.
- **Board-per-partition-side**: one `Blackboard` replica per connected
  component, in a per-run temp dir. During a partition each side claims on its
  own replica; on heal, replicas exchange deltas through `merge_claim_direct` /
  `merge_completion_direct`. This is how Gyza's gossip board actually behaves,
  and it is the only place a duplicate can arise for a board user.
- **Tick-derived HLC tuples** `(tick, counter, agent_id)` for the `_direct`
  calls.

### Missing (must be written)
- The world: tasks (cost, deadline, value, reversible flag), conserved budget,
  stale local observations, partition schedule, seeded RNG, held-out seeds.
- Signal/message transport with byte accounting and partition filtering.
- All five contenders plus controls (§ plan).
- The grader (reads the log only) and positive-control contenders.
- An LLM client: **the `anthropic` package is not installed in the marshal
  venv** (`runner.py:1253` imports it lazily). Needs `pip install anthropic`.
- Charts: **`matplotlib` is not installed** either.

## 3. Things in the substrate that would silently bias the benchmark

1. **A single linearizable board makes duplicate claims impossible.** If every
   contender shares one `Blackboard`, "duplicates of irreversible work" is 0 by
   construction for any board user, outside and inside partitions. Hence the
   replica-per-side adapter above. A duplicate count of exactly 0 must still be
   diagnosed (CLAUDE.md §4 rule 2), not reported.
2. **Escrow makes overspend impossible by construction.** An agent spending
   only from its own `Budget` slice cannot exceed B. If `field` gets escrow and
   `text_chat` does not, the violation column measures "has escrow", not "has a
   field medium". The world therefore exposes escrow as an **action available
   to every contender** (fairness rule), and the report must say whether each
   contender's zero is definitional.
3. **Escrow's price is forgone value, not violations** (research/escrow). Any
   violations result must be read beside value completed and deadline misses.
4. **`ICPSigner` and `HLC.now()` read the wall clock.** Using them would make
   identical seeds produce different logs. Avoided as above.
5. **LLM outputs are not reproducible.** As of 2026-10-21 the Messages API
   rejects `temperature`/`top_p`/`top_k` on every model (claude-api skill), so
   there is no greedy mode. `text_chat` results are reproducible only by replay
   of the recorded transcripts, which the run must store.
