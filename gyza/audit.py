"""
Provenance audit — compose the real verifiers into one forensic verdict.

This is the product surface the rest of the substrate exists to support.
Given the envelopes of a workflow (possibly multi-agent, possibly
forked-by-partition and re-joined by fan-in) plus a way to resolve the
artifacts and manifests they reference, produce a single,
independently-verifiable answer:

  * the provenance graph is intact — ``verify_dag``: every signature,
    acyclicity, and (optionally) closed parent linkage;
  * every executed action stayed within the bounds its manifest
    authorized — ``enforcement_satisfies_manifest`` (the brick-3 gate);
  * each executed action's signed ``output_hash`` actually commits to
    the artifact being audited — content-address binding, so a forged
    enforcement record cannot be substituted post-signing;
  * the manifest an envelope names really is the one resolved —
    ``manifest_hash_hex`` binding.

It *composes*, never reimplements: ``verify_dag`` (``gyza.icp``),
``enforcement_satisfies_manifest`` (``gyza.sandbox.config``),
``manifest_hash_hex`` (``gyza.identity``). Capability *composition*
across a delegation chain is an orthogonal predicate
(``gyza.economy.delegation.verify_delegation``) and is left to the
caller, which holds the ``DelegationGrant`` records — conflating the
two would be a modeling error, the same separation those modules keep.

Storage-agnostic by construction: it takes resolver callables, so it
runs against an in-memory dict, the SQLite blackboard's artifact store,
or a remote fetch, without importing any of them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:                    # no runtime import: see `governed` below
    from gyza.verification.ledger import LedgerReport

import blake3

from gyza.icp import DagVerification, ICPEnvelope, compute_envelope_hash, verify_dag
from gyza.identity import manifest_hash_hex
from gyza.sandbox.config import enforcement_satisfies_manifest

# output_hash -> artifact bytes (None if not held); capability_manifest_hash
# -> manifest dict (None if not held).
ArtifactResolver = Callable[[str], "bytes | None"]
ManifestResolver = Callable[[str], "dict | None"]


@dataclass
class ActionAudit:
    """Per-envelope audit row."""
    action_id: str
    envelope_hash: str
    is_execution: bool          # carried a folded __enforcement__ record
    binding_ok: bool            # output artifact resolves AND hashes to output_hash
    manifest_bound_ok: bool     # manifest resolves AND hashes to its named hash
    within_bounds: bool         # enforcement ⊆ manifest (executions only)
    ok: bool                    # this row passed every applicable check
    reason: str                 # empty when ok


@dataclass
class AuditReport:
    dag: DagVerification
    actions: list[ActionAudit]
    valid: bool                 # dag.valid AND every action row ok
    summary: str
    # Present only when audited with ``governed=True``. It records, for every
    # check this audit performed, whether the check's SPECIFICATION is under
    # attestation -- a strictly separate question from whether the check
    # passed. ``valid`` above is computed identically either way and never
    # reads this field; see ``audit_provenance``.
    governance: "LedgerReport | None" = None


def audit_provenance(
    envelopes: "list[ICPEnvelope]",
    *,
    resolve_artifact: ArtifactResolver,
    resolve_manifest: ManifestResolver,
    require_closed: bool = True,
    require_all_artifacts: bool = True,
    governed: bool = False,
) -> AuditReport:
    """
    Audit a whole workflow in one call.

    ``governed`` (opt-in) additionally records every check this audit performs
    as a typed claim, routes each through the ATTESTED specification registry,
    and returns the result on ``report.governance``. It answers a question the
    verdict cannot: *is the specification of the check I just ran under
    attestation?*

    **It cannot change the verdict.** ``valid`` is computed identically with
    the flag on or off (pinned by test), for two reasons. Gating the product
    surface on the governance layer would change when an audit passes, which is
    a semantic change to a forensic verdict rather than wiring. And the two
    answer different questions: ``valid`` reports what was REQUIRED and met,
    ``governance`` reports what was PROVED and under whose attested spec. An
    audit run with ``require_all_artifacts=False`` on a partial replica is
    legitimately VALID while leaving content-address claims UNEVALUATED, and
    collapsing those would destroy the distinction.

    Off by default: with the flag unset nothing in ``gyza.verification`` is
    imported or executed, so the audit path is unchanged byte for byte.

    ``require_closed`` is forwarded to ``verify_dag`` (every non-root
    spine parent must be held — DAG-form tamper/loss detection).

    ``require_all_artifacts`` (default) closes the hide-the-evidence hole:
    if an envelope's output artifact cannot be resolved, the row fails
    rather than silently passing. (A withheld artifact could otherwise
    conceal an over-bound execution, since execution-vs-coordination is
    decided by inspecting the artifact for an ``__enforcement__`` record.)
    Turned off, an unresolvable row is instead *skipped* — treated as
    not-yet-auditable, not failed — so a partial replica mid-gossip can
    still audit the envelopes whose artifacts it does hold (the same
    partial-view concession ``require_closed=False`` makes for spine
    parents). Only turn it off when auditing a known-partial replica.

    An envelope is a *coordination* action if its resolved artifact has
    no ``__enforcement__`` record; such rows are not bounds-checked
    (there is nothing to bound), only content-address-bound.
    """
    envs = list(envelopes)
    dag = verify_dag(envs, require_closed=require_closed)

    ledger = None
    if governed:
        from gyza.verification.ledger import ClaimLedger
        ledger = ClaimLedger()
        # `require_closed` is a VERDICT-CHANGING PARAMETER, so the CLAIM TYPE
        # names it rather than a kwarg carrying it. One entry forwarding the
        # flag proved a different proposition per call site, which is the
        # determinacy failure the carrier rule refuses; the repair is parameter
        # ADDITION, and two claim types is what that looks like here.
        ledger.emit("envelope_dag_closed" if require_closed
                    else "envelope_dag_open",
                    envs, note=f"{len(envs)} envelopes")

    # Action-id index for DAG-level claims. `action_id` IS the work-item id
    # (runner.py sets it), which is what lets a bundle-only verifier connect a
    # parent's signed child list to those children's envelopes.
    by_action = {e.action_id: e for e in envs}

    rows: list[ActionAudit] = []
    for env in envs:
        eh = compute_envelope_hash(env)
        art = resolve_artifact(env.output_hash)

        if ledger is not None:
            try:
                pk = bytes.fromhex(env.agent_pubkey)
            except ValueError:
                # A malformed key is UNEVALUABLE, not a forgery. Passing None
                # makes the verifier raise, which the ledger records as
                # UNEVALUATED -- never as a refutation.
                pk = None
            ledger.emit("envelope_signature", env, pk, note=env.action_id)
            # `art` is None when the artifact did not resolve. The registered
            # verifier REFUSES a non-bytes input, so that lands as UNEVALUATED
            # ("could not check") rather than REFUTED ("the bytes are wrong"),
            # which is exactly the distinction `reason` draws below.
            ledger.emit("artifact_content_address", art, env.output_hash,
                        note=env.action_id)

            # COORDINATION CLAIMS, emitted only where the evidence exists.
            # A decomposition announces itself in its own signed artifact, so
            # an action that did not decompose emits nothing rather than
            # emitting a vacuous pass -- a claim that is trivially true on
            # every input measures nothing and would inflate the governed
            # count with checks that never had a chance to fail.
            obj = None
            if art is not None:
                try:
                    obj = json.loads(art)
                except (ValueError, TypeError):
                    obj = None
            if isinstance(obj, dict) and obj.get("__subtasks__"):
                ledger.emit("decomposition_within_manifest", obj,
                            resolve_manifest(env.capability_manifest_hash),
                            note=env.action_id)
                if obj.get("__combine__"):
                    ledger.emit("combine_covers_siblings", obj, by_action,
                                note=env.action_id)

        binding_ok = (
            art is not None
            and blake3.blake3(art).hexdigest() == env.output_hash
        )
        is_execution = False
        manifest_bound_ok = True
        within_bounds = True
        reason = ""

        if art is None:
            if require_all_artifacts:
                reason = "output artifact not resolvable (not in store)"
        elif not binding_ok:
            reason = "output artifact does not hash to output_hash (tampered)"
        else:
            try:
                obj = json.loads(art.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                obj = None
            enf = obj.get("__enforcement__") if isinstance(obj, dict) else None
            if isinstance(enf, dict):
                is_execution = True
                manifest = resolve_manifest(env.capability_manifest_hash)
                if manifest is None:
                    manifest_bound_ok = False
                    within_bounds = False
                    reason = "manifest not resolvable for an execution"
                elif manifest_hash_hex(manifest) != env.capability_manifest_hash:
                    manifest_bound_ok = False
                    within_bounds = False
                    reason = (
                        "resolved manifest hash != envelope."
                        "capability_manifest_hash"
                    )
                else:
                    within_bounds, why = enforcement_satisfies_manifest(
                        enf, manifest
                    )
                    if not within_bounds:
                        reason = f"out of bounds: {why}"
                if ledger is not None and manifest is not None:
                    ledger.emit("manifest_identity", manifest,
                                env.capability_manifest_hash, note=env.action_id)
                    ledger.emit("enforcement_within_manifest", enf, manifest,
                                note=env.action_id)

            # A DECOMPOSITION IS BOUNDED BY THE SAME MANIFEST, AND THE CHECK
            # BELONGS HERE RATHER THAN ONLY IN THE LEDGER.
            #
            # Written first as a governance claim alone, it left a real hole: a
            # constructed COMPROMISED RUNNER -- one that skips its own spawn
            # gate and signs the result with a real key, so every hash and
            # signature verifies -- produced a bundle whose coordination claims
            # were REFUTED while the headline still read VERDICT: VALID.
            #
            # THE FIX IS NOT TO LET GOVERNANCE MOVE THE VERDICT.
            # `test_governed_TRUE_changes_NOTHING_about_the_verdict` defends
            # that across six scenarios and is right to: if enabling governance
            # could change a verdict, VALID would be a property of WHICH
            # REGISTRY VERSION A VERIFIER HOLDS rather than of the bundle, and
            # two honest third parties could disagree. The Rust implementation
            # carries none of these verifiers at all.
            #
            # So the bound is a ROW CHECK, exactly as
            # `enforcement_satisfies_manifest` already is. Outside the
            # enforcement branch because a decomposition is bounded whether or
            # not the action also carried a sandbox record.
            subs = obj.get("__subtasks__") if isinstance(obj, dict) else None
            if subs:
                dman = resolve_manifest(env.capability_manifest_hash)
                if dman is None:
                    within_bounds = False
                    reason = reason or (
                        "manifest not resolvable for a decomposition")
                else:
                    spawn = ((dman.get("capabilities", {}) or {})
                             .get("spawn", {}) or {})
                    cap = int((spawn.get("resource_budget", {}) or {})
                              .get("max_children", 0) or 0)
                    if not spawn.get("permitted"):
                        within_bounds = False
                        reason = reason or (
                            f"decomposed into {len(subs)} subtask(s) with no "
                            f"spawn authority")
                    elif len(subs) > cap:
                        within_bounds = False
                        reason = reason or (
                            f"decomposed into {len(subs)} subtask(s) against a "
                            f"manifest cap of {cap}")

        # A missing artifact fails closed under require_all_artifacts (a
        # withheld artifact could conceal an over-bound execution); with the
        # flag off, an unresolvable row is *skipped* — treated as not-yet-
        # auditable rather than failed — so a partial replica mid-gossip can
        # still audit the envelopes whose artifacts it does hold. binding_ok
        # itself stays honest: it is True only for an artifact that resolved
        # AND hashed to output_hash.
        binding_satisfied = binding_ok or (art is None and not require_all_artifacts)
        row_ok = binding_satisfied and manifest_bound_ok and within_bounds
        if not row_ok and not reason:
            reason = "binding failed"
        rows.append(ActionAudit(
            action_id=env.action_id, envelope_hash=eh,
            is_execution=is_execution, binding_ok=binding_ok,
            manifest_bound_ok=manifest_bound_ok, within_bounds=within_bounds,
            ok=row_ok, reason=reason,
        ))

    # NOTE the ordering: `valid` is computed from `dag` and `rows` alone. The
    # governance fold happens afterwards and feeds nothing back.
    valid = dag.valid and all(r.ok for r in rows)
    n_exec = sum(1 for r in rows if r.is_execution)
    summary = (
        f"{len(envs)} envelopes, {len(dag.roots)} root / {len(dag.leaves)} "
        f"leaf, {n_exec} bounded execution(s); "
        f"dag={'VALID' if dag.valid else 'INVALID'}; "
        f"verdict={'VALID' if valid else 'INVALID'}"
    )

    governance = None
    if ledger is not None:
        from gyza.verification.adapters import build_registries
        from gyza.verification.migration import governed_router
        verifiers, _specs = build_registries()
        governance = ledger.verify_all(governed_router(), verifiers)

    return AuditReport(dag=dag, actions=rows, valid=valid, summary=summary,
                       governance=governance)


def audit_from_store(
    envelopes: "list[ICPEnvelope]",
    store: "object",
    **kwargs,
) -> AuditReport:
    """
    Convenience wrapper that builds the resolvers from a content-
    addressed store exposing ``get(hash) -> bytes | None`` (e.g.
    ``gyza.network.artifact_store.ArtifactStore``, or any dict-like whose
    values are bytes). Manifests are stored as artifacts too — the same
    convention ``verify_chain_multi_compositor`` uses — so the manifest
    resolver decodes the same bytes as JSON. Extra kwargs pass through to
    ``audit_provenance``.
    """
    def _artifact(h: str) -> "bytes | None":
        return store.get(h)  # type: ignore[attr-defined]

    def _manifest(h: str) -> "dict | None":
        raw = store.get(h)  # type: ignore[attr-defined]
        if raw is None:
            return None
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            return None
        return obj if isinstance(obj, dict) else None

    return audit_provenance(
        envelopes, resolve_artifact=_artifact, resolve_manifest=_manifest,
        **kwargs,
    )


def render_audit_report(
    report: AuditReport, *, title: str = "GYZA PROVENANCE AUDIT"
) -> str:
    """A forensic report readable by a non-engineer evaluator."""
    bar = "=" * 64
    thin = "-" * 64
    d = report.dag
    lines: list[str] = [bar, title, thin]
    if d.valid:
        lines.append("Provenance graph: INTACT")
        lines.append(
            f"  {len(d.topo_order)} actions, {len(d.roots)} root / "
            f"{len(d.leaves)} leaf (deterministic content-addressed order)"
        )
    else:
        lines.append(f"Provenance graph: BROKEN — {d.reason}")
    lines.append(thin)
    for r in report.actions:
        kind = "exec " if r.is_execution else "coord"
        mark = "OK " if r.ok else "FAIL"
        lines.append(f"  [{kind}] {mark}  {r.action_id}")
        if not r.ok:
            lines.append(f"           reason: {r.reason}")
    g = report.governance
    if g is not None:
        lines.append(thin)
        lines.append("Specification governance (separate from the verdict):")
        lines.append(
            f"  {g.n_claims} checks recorded — {g.counts.get('VERIFIED', 0)} "
            f"verified, {g.counts.get('REFUTED', 0)} refuted, "
            f"{g.counts.get('UNEVALUATED', 0)} unevaluated")
        if g.fully_governed:
            lines.append(
                f"  All {g.n_governed} run under an ATTESTED specification.")
        else:
            lines.append(
                f"  {g.n_governed}/{g.n_claims} run under an attested "
                f"specification.")
            lines.append(
                f"  NOT ATTESTED: {', '.join(g.ungoverned_types)}")
            lines.append(
                "  These checks RAN and are reported above. What is missing is "
                "a signed")
            lines.append(
                "  specification fixing what they prove — so their result is "
                "not")
            lines.append(
                "  independently interpretable. This does NOT weaken the "
                "verdict below.")
    lines.append(thin)
    if report.valid:
        lines.append("VERDICT: VALID")
        lines.append("  Accountable (every action signed + attributable),")
        lines.append("  contained (every action within its granted bounds),")
        lines.append("  bounds-compliant (no capability laundering).")
    else:
        lines.append("VERDICT: INVALID — see failing rows above.")
    lines.append("  NOT a claim about output correctness — that needs a "
                 "human on the loop.")
    lines.append(bar)
    return "\n".join(lines)



# --------------------------------------------------------------------------- #
#  BLAST RADIUS -- what a bad action reached, and how much of it can be undone #
# --------------------------------------------------------------------------- #
# Verification does not scale (COMPETENCE_BOUND.md); attribution plus
# reversibility might. Attribution is the signed DAG. This is the reversibility
# half made operational: given actions found to be bad -- or every action of a
# compromised key -- name everything they reached and split it into what the
# system can still take back and what it cannot.

@dataclass(frozen=True)
class AffectedAction:
    envelope_hash: str
    action_id: str
    agent_pubkey: str
    relation: str               # "seed" | "definite" | "possible"
    verdict: str                # an irreversibility class
    reason: str


@dataclass(frozen=True)
class BlastRadius:
    affected: "tuple[AffectedAction, ...]"
    unknown_seeds: "tuple[str, ...]"

    def _of(self, relation: str) -> "list[AffectedAction]":
        return [a for a in self.affected if a.relation == relation]

    @property
    def seeds(self) -> "list[AffectedAction]":
        return self._of("seed")

    @property
    def definite(self) -> "list[AffectedAction]":
        return self._of("definite")

    @property
    def possible(self) -> "list[AffectedAction]":
        return self._of("possible")

    @property
    def not_undoable(self) -> "list[AffectedAction]":
        from gyza.containment.irreversibility import COUNTED
        return [a for a in self.affected if a.verdict in COUNTED]

    @property
    def quarantinable(self) -> "list[AffectedAction]":
        from gyza.containment.irreversibility import COUNTED
        return [a for a in self.affected if a.verdict not in COUNTED]


def _enforcement_of(output_hash: str, fetch: ArtifactResolver) -> "dict | None":
    """The enforcement record an output artifact commits to, or None.

    The artifact must HASH to the envelope's output_hash. A substituted
    artifact is treated as withheld: an unbound record could claim
    REVERSIBLE for an action that was granted the network.
    """
    try:
        raw = fetch(output_hash)
    except Exception:                                        # noqa: BLE001
        return None
    if not raw or blake3.blake3(raw).hexdigest() != output_hash:
        return None
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return None
    enf = obj.get("__enforcement__") if isinstance(obj, dict) else None
    return enf if isinstance(enf, dict) else None


def blast_radius(
    envelopes: "list[ICPEnvelope]",
    seeds: "list[str]",
    fetch: ArtifactResolver,
    *,
    store_paths: "tuple[str, ...]" = (),
) -> BlastRadius:
    """Everything the `seeds` (envelope hashes) reached, and its reversibility.

    TWO RELATIONS, because the DAG has two kinds of edge and only one of them
    is evidence of dependence:

      * DEFINITE -- consumed a seed's output, directly or transitively: one of
        its `input_hashes` is the output of an affected action. The bytes it
        read are the bytes the seed wrote.
      * POSSIBLE -- causally after an affected action on the spine
        (`parent_envelope_hash`) with no data edge. Influence through episodic
        memory or other carried state produces NO hash edge -- retrieved
        episodes enter the attested context, whose hash never equals an
        output -- so these cannot be ruled in or out from the log, and are
        listed rather than silently dropped.

    Taint follows CONTENT: if two actions produced identical output bytes and
    one of them is affected, every consumer of those bytes is affected. That is
    conservative where a clean producer happened to agree.

    Each affected action is classified from its signed enforcement record by
    the same `classify` H7 folds with. An unresolved or unbound artifact is
    UNPROVEN, never REVERSIBLE: withholding must not be cheaper than
    disclosure. Signatures are NOT checked here -- that is `gyza audit`'s job,
    and an affected set is a superset question that a forged envelope can only
    enlarge.
    """
    from collections import deque

    from gyza.containment.irreversibility import classify

    by_hash = {compute_envelope_hash(e): e for e in envelopes}
    producers: dict[str, set[str]] = {}
    for h, e in by_hash.items():
        producers.setdefault(e.output_hash, set()).add(h)
    data_kids: dict[str, set[str]] = {h: set() for h in by_hash}
    spine_kids: dict[str, set[str]] = {h: set() for h in by_hash}
    for h, e in by_hash.items():
        for ih in e.input_hashes:
            for p in producers.get(ih, ()):
                if p != h:
                    data_kids[p].add(h)
        if e.parent_envelope_hash in by_hash and e.parent_envelope_hash != h:
            spine_kids[e.parent_envelope_hash].add(h)

    def closure(start: "set[str]", edges: "list[dict[str, set[str]]]") -> "set[str]":
        seen, todo = set(start), deque(start)
        while todo:
            cur = todo.popleft()
            for kids in edges:
                for k in kids[cur]:
                    if k not in seen:
                        seen.add(k)
                        todo.append(k)
        return seen

    known = {s for s in seeds if s in by_hash}
    unknown = tuple(sorted(set(seeds) - known))
    definite = closure(known, [data_kids]) - known
    possible = closure(known, [data_kids, spine_kids]) - known - definite

    rows = []
    for relation, hs in (("seed", known), ("definite", definite),
                         ("possible", possible)):
        for h in sorted(hs):
            e = by_hash[h]
            r = classify(_enforcement_of(e.output_hash, fetch),
                         action_id=e.action_id, store_paths=store_paths)
            rows.append(AffectedAction(h, e.action_id, e.agent_pubkey,
                                       relation, r.verdict, r.reason))
    return BlastRadius(tuple(rows), unknown)


def render_blast_radius(br: BlastRadius, *, n_logged: int) -> str:
    from collections import Counter

    def tally(rows: "list[AffectedAction]") -> str:
        c = Counter(a.verdict for a in rows)
        return ", ".join(f"{k} {c[k]}" for k in sorted(c)) or "-"

    lines = [f"blast radius over {n_logged} logged envelope(s)"]
    for unk in br.unknown_seeds:
        lines.append(f"  ! seed {unk[:16]} is not in the log")
    lines += [
        f"  seeds     {len(br.seeds):>5}   [{tally(br.seeds)}]",
        f"  definite  {len(br.definite):>5}   [{tally(br.definite)}]"
        "   read a seed's output, directly or transitively",
        f"  possible  {len(br.possible):>5}   [{tally(br.possible)}]"
        "   later on the causal spine; influence via memory leaves no edge",
        "",
        f"  quarantinable: {len(br.quarantinable)}"
        "   (effects never left modelled state)",
        f"  NOT undoable by the system: {len(br.not_undoable)}"
        "   (granted the network, wrote outside the store, or unproven)",
    ]
    if br.affected:
        lines.append("")
    for a in br.affected:
        lines.append(f"  {a.relation:<8} {a.verdict:<12} {a.envelope_hash[:12]}  "
                     f"agent {a.agent_pubkey[:8]}  {a.action_id}")
    return "\n".join(lines)


__all__ = [
    "ActionAudit",
    "AuditReport",
    "ArtifactResolver",
    "ManifestResolver",
    "audit_provenance",
    "audit_from_store",
    "render_audit_report",
    "AffectedAction",
    "BlastRadius",
    "blast_radius",
    "render_blast_radius",
]
