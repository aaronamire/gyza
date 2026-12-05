"""`gyza bundle` must SIGN the completeness claim that `gyza verify` checks.

Found by AST census 2026-09-13, fixed 2026-12-05: `attach_closure` had zero
production callers, so every bundle the command wrote reported
"Completeness: NOT ASSERTED" while the shipped proposal bundles -- built
out-of-tree -- carried closures. The checker ran; nothing produced what it
checked. No test drove `cmd_bundle` itself, which is how that stayed invisible,
so these tests run the real command against a real blackboard and store.
"""
from __future__ import annotations

import argparse
import json
import shutil

from gyza.blackboard import Blackboard
from gyza.cli import cmd_bundle
from gyza.evidence import load_bundle, verify_bundle, verify_closure
from gyza.identity import manifest_canonical_bytes
from gyza.network.artifact_store import ArtifactStore
from tests.test_audit import INTENT, _honest_workflow


def _stage(tmp_path, monkeypatch, *, with_node_key: bool):
    """Put a real two-action workflow where `gyza bundle` looks for one."""
    home = tmp_path / "home"
    (home / ".gyza").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))

    envs, artifacts, manifests, _ = _honest_workflow(tmp_path)
    bb = Blackboard(str(home / ".gyza" / "blackboard.db"))
    for e in envs:
        bb.store_envelope(e)
    store = ArtifactStore(base_path=str(home / ".gyza" / "artifacts"))
    for h, data in artifacts.items():
        assert store.store(data) == h
    for h, m in manifests.items():
        assert store.store(manifest_canonical_bytes(m)) == h
    if with_node_key:
        # the workflow's own compositor is this node's identity
        shutil.copy(tmp_path / "k.key", home / ".gyza" / "compositor.key")
    return home


def _run(tmp_path, capsys) -> tuple[int, dict, str]:
    out = tmp_path / "bundle.json"
    rc = cmd_bundle(argparse.Namespace(intent_id=INTENT, output=str(out)))
    printed = capsys.readouterr().out
    return rc, load_bundle(out.read_bytes()), printed


def test_bundle_from_a_node_with_a_key_asserts_completeness(
        tmp_path, monkeypatch, capsys):
    _stage(tmp_path, monkeypatch, with_node_key=True)
    rc, bundle, printed = _run(tmp_path, capsys)
    assert rc == 0, printed
    st = verify_closure(bundle)
    assert st.asserted and st.valid, st.reason
    assert st.count == 2
    assert "Completeness: ASSERTED over 2 action(s)" in printed
    assert verify_bundle(bundle).valid


def test_the_closure_catches_an_omitted_leaf_after_export(
        tmp_path, monkeypatch, capsys):
    """The property closures exist for: deleting a leaf envelope leaves a
    bundle that still chains, and only the signed set can tell."""
    _stage(tmp_path, monkeypatch, with_node_key=True)
    _, bundle, _ = _run(tmp_path, capsys)
    bundle["envelopes"] = bundle["envelopes"][:1]
    st = verify_closure(bundle)
    assert st.asserted and not st.valid
    assert "REMOVED" in st.reason


def test_export_never_mints_an_identity(tmp_path, monkeypatch, capsys):
    """Without a node key the bundle is written unclosed and SAYS so; no key
    file appears as a side effect of exporting."""
    home = _stage(tmp_path, monkeypatch, with_node_key=False)
    rc, bundle, printed = _run(tmp_path, capsys)
    assert rc == 0, printed
    assert not verify_closure(bundle).asserted
    assert "Completeness: NOT ASSERTED" in printed
    assert not (home / ".gyza" / "compositor.key").exists()
    assert json.loads(json.dumps(bundle))  # still a well-formed bundle
