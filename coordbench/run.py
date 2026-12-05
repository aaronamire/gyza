"""Run cells of (contender x setting x partition x N x seed) and grade them.

Each row of the output is computed by the GRADER from the signed log; the
simulator's own counters are not written. The reference value is the oracle
LP built from the log's genesis record. Logs are deterministic functions of
(config, seed, contender), so by default only their BLAKE3 is kept.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from coordbench import contenders, oracle
from coordbench.config import make_config
from coordbench.engine import run_episode
from coordbench.grader import genesis_of, grade
from coordbench.signing import digest
from coordbench.world import World

ALPHA = 1.0   # weight of overspend / B in D          (fixed in PREREG)
BETA = 1.0    # weight of duplicate irreversible share (fixed in PREREG)


def genesis(cfg, seed) -> dict:
    with tempfile.TemporaryDirectory(prefix="cb-gen-", dir="/dev/shm") as wd:
        return World(cfg, seed, Path(wd), "genesis").genesis_payload()


def oracle_for(cfg, seed, cache: Path, ilp: bool = False) -> dict:
    key = digest({"config": cfg.to_dict(), "seed": seed})[:20]
    f = cache / f"{key}.json"
    if f.exists():
        try:
            d = json.loads(f.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            # A torn cache file (crash mid-write; seen 2026-11-16). The oracle
            # is a pure function of (config, seed), so recomputing is exact.
            print(f"[run] oracle cache {f.name} unreadable; recomputing",
                  flush=True)
            d = None
        if d is not None and (d.get("ilp_value") is not None or not ilp):
            return d
    g = genesis(cfg, seed)
    r = oracle.solve(g, ilp=ilp, ilp_time_limit=120.0)
    if not oracle.dual_check(r):
        raise RuntimeError("oracle dual certificate does not match the primal")
    d = {"lp_value": r.lp_value, "lam": r.lam, "mu_max": float(r.mu.max()),
         "ilp_value": r.ilp_value, "ilp_plan": r.ilp_plan, "ilp_gap": r.ilp_gap}
    cache.mkdir(parents=True, exist_ok=True)
    _durable_write(f, json.dumps(d).encode("utf-8"))
    return d


def _durable_write(path: Path, data: bytes) -> None:
    """tmp + fsync + rename + fsync(dir). Rename alone is atomic between
    processes, not across a power loss: the name can land before the data and
    leave a zero-filled file, which is what the 2026-11-16 crash produced."""
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def load_done_rows(rows_f: Path) -> list[dict]:
    """Read a rows file, repairing ONLY a torn tail.

    Both crashes (2026-11-14, 11-16) left the same shape: every complete line
    intact, then NUL bytes and/or a partial line after the last newline. That
    tail is truncated, with a message, so a resume can proceed. Anything
    unreadable BEFORE the last complete line is not a crash artifact and
    raises -- silently dropping a confirmatory row is the failure the
    preregistration discipline exists to prevent.
    """
    if not rows_f.exists():
        return []
    raw = rows_f.read_bytes()
    # The torn region starts at the first NUL, or after the last newline,
    # whichever is earlier; the cut is the line boundary before it.
    nul = raw.find(b"\0")
    end = raw.rfind(b"\n") + 1 if nul == -1 else raw.rfind(b"\n", 0, nul) + 1
    body, tail = raw[:end], raw[end:]
    if b"\n" in tail.replace(b"\0", b"").rstrip(b"\n"):
        raise ValueError(
            f"{rows_f}: damage is followed by further complete lines, so it is "
            f"not a torn tail. Refusing to guess which rows are real.")
    try:
        rows = [json.loads(line) for line in body.decode("utf-8").splitlines()
                if line.strip()]
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"{rows_f}: an unreadable row before the last complete "
                         f"line ({exc}) is not a crash tail") from exc
    cut = end
    if tail:
        print(f"[run] {rows_f}: truncating a torn tail of {len(tail)} bytes "
              f"after {len(rows)} complete rows", flush=True)
        with open(rows_f, "r+b") as fh:
            fh.truncate(cut)
            fh.flush()
            os.fsync(fh.fileno())
    return rows


def run_cell(job: dict) -> dict:
    cfg = make_config(job["n"], job["setting"], job["partition"],
                      **job.get("overrides", {}))
    seed, name = job["seed"], job["name"]
    out = Path(job["out"])
    need_plan = name == "clairvoyant"
    orc = oracle_for(cfg, seed, out / "oracle", ilp=need_plan)
    g = genesis(cfg, seed) if (need_plan or name.startswith("central")) else None
    c = contenders.make(name, g, orc.get("ilp_plan"))
    t0 = time.time()
    res = run_episode(cfg, seed, c, out / "logs", job.get("prereg"))
    gr = grade(res.log_path)
    row = asdict(gr)
    comp = gr.components(orc["lp_value"])
    row.update(comp)
    row.update(
        name=name, v_oracle=orc["lp_value"], lam_star=orc["lam"],
        D=gr.distortion(orc["lp_value"], ALPHA, BETA),
        R=gr.rate(), R_msg=gr.rate(("msg",)), R_board=gr.rate(("board",)),
        R_ledger=gr.rate(("ledger",)), log_blake3=res.log_blake3,
        overrides=job.get("overrides", {}), wall_s=round(time.time() - t0, 2),
        oracle_class=bool(getattr(c, "oracle_class", False)))
    if not job.get("keep_logs"):
        res.log_path.unlink()
    return row


def _seeds(s: str) -> list[int]:
    out: list[int] = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", required=True, help="comma list, or @file")
    ap.add_argument("--settings", default="static,skew,churn,arrivals,dynamic")
    ap.add_argument("--partitions", default="none,split")
    ap.add_argument("--n", default="50")
    ap.add_argument("--seeds", default="0-4")
    ap.add_argument("--out", required=True)
    ap.add_argument("--prereg", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--overrides", default="{}")
    ap.add_argument("--keep-logs", action="store_true")
    a = ap.parse_args(argv)
    names = (Path(a.names[1:]).read_text().split() if a.names.startswith("@")
             else a.names.split(","))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows_f = out / "rows.jsonl"
    done = set()
    for r in load_done_rows(rows_f):
        done.add((r["name"], r["setting"], r["partition"], r["n_agents"],
                  r["seed"], json.dumps(r["overrides"], sort_keys=True)))
    ov = json.loads(a.overrides)
    jobs = []
    for n in a.n.split(","):
        for setting in a.settings.split(","):
            for part in a.partitions.split(","):
                for seed in _seeds(a.seeds):
                    for name in names:
                        k = (name, setting, part, int(n), seed,
                             json.dumps(ov, sort_keys=True))
                        if k not in done:
                            jobs.append(dict(n=int(n), setting=setting,
                                             partition=part, seed=seed,
                                             name=name, out=str(out),
                                             prereg=a.prereg, overrides=ov,
                                             keep_logs=a.keep_logs))
    print(f"{len(jobs)} cells to run ({len(done)} already done)", flush=True)
    t0 = time.time()
    with mp.get_context("fork").Pool(a.workers) as pool, open(rows_f, "a") as f:
        for i, row in enumerate(pool.imap_unordered(run_cell, jobs, chunksize=1)):
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())  # ~ms against ~1-5 s per episode
            if (i + 1) % 50 == 0:
                print(f"  {i + 1}/{len(jobs)}  {time.time() - t0:.0f}s", flush=True)
    print(f"done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
