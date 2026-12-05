"""CI installs requirements.txt and nothing else. Is everything CI needs in it?

Found 2026-12-05: CI had not passed in its last 60 runs, and the scheduled
heavy-integration workflow had failed 182 of 182 times WITHOUT RUNNING A TEST.
Both workflows pass `--timeout`, a pytest-timeout flag; requirements.txt did
not list pytest-timeout, so pytest exited 4 at argument parsing. httpx, fastapi,
uvicorn and hypothesis were imported by tests and also undeclared.

This is "ask what supplies the quantity" applied to the test suite itself:
a workflow that runs `pytest` is a checker, and the quantity it needs is an
installed environment. Two checks, both by AST / by parsing, never by grep:

  1. every third-party module imported at MODULE LEVEL under gyza/ or tests/
     maps to a distribution named in requirements.txt;
  2. every pytest plugin flag a workflow passes has its plugin declared.

Function-level imports are exempt: they are how optional dependencies are
written here (e.g. `anthropic`, lazily imported in runner.py), and tests that
need an optional package use `pytest.importorskip`.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# import name -> distribution name, where they differ.
DIST_FOR = {
    "sentence_transformers": "sentence-transformers",
    "grpc": "grpcio",
    "google": "protobuf",
    "pytest_asyncio": "pytest-asyncio",
    "pytest_timeout": "pytest-timeout",
}

# pytest command-line flag -> plugin distribution that defines it.
PLUGIN_FOR_FLAG = {
    "--timeout": "pytest-timeout",
}


def _declared() -> set[str]:
    out = set()
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.add(re.split(r"[<>=!~\[; ]", line, maxsplit=1)[0].lower())
    return out


def _first_party() -> set[str]:
    names = {p.name for p in ROOT.iterdir() if p.is_dir()}
    names |= {p.stem for p in ROOT.iterdir() if p.suffix == ".py"}
    # research harnesses put their own directories on sys.path
    names |= {p.stem for p in (ROOT / "research").rglob("*.py")}
    return names


def _module_level_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    mods = set()
    for node in tree.body:  # module level only, by construction
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module.split(".")[0])
        # an import inside `try: ... except ImportError` is a node of type
        # ast.Try and is deliberately not inspected: that is an optional import
    return mods


def test_every_module_level_third_party_import_is_declared():
    declared = _declared()
    skip = set(sys.stdlib_module_names) | _first_party() | {"__future__"}
    missing = {}
    for sub in ("gyza", "tests"):
        for path in (ROOT / sub).rglob("*.py"):
            if "__pycache__" in path.parts or path.name.endswith("_pb2.py") \
                    or path.name.endswith("_pb2_grpc.py"):
                continue
            for mod in _module_level_imports(path) - skip:
                dist = DIST_FOR.get(mod, mod).lower().replace("_", "-")
                if dist not in {d.replace("_", "-") for d in declared}:
                    missing.setdefault(dist, []).append(str(path.relative_to(ROOT)))
    assert not missing, (
        "imported at module level but absent from requirements.txt, so CI "
        f"cannot import them: {missing}")


def test_every_pytest_plugin_flag_in_a_workflow_has_its_plugin_declared():
    declared = _declared()
    wf_dir = ROOT / ".github" / "workflows"
    if not wf_dir.is_dir():
        return
    problems = []
    for wf in sorted(wf_dir.glob("*.yml")):
        text = wf.read_text()
        for flag, dist in PLUGIN_FOR_FLAG.items():
            if "pytest" in text and flag in text and dist not in declared:
                problems.append(f"{wf.name} passes {flag} but requirements.txt "
                                f"does not declare {dist}")
    assert not problems, problems
