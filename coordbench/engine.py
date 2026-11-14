"""Run one episode of one contender and write its signed event log.

Order within an epoch:
  1. world applies exogenous events (partition, churn, arrivals, lease reclaim,
     board replication) and signs an `epoch_start` record carrying the
     resolution order;
  2. every live agent observes and decides; the engine signs one `decision`
     envelope per agent (it carries inference tokens) and one envelope per
     action, chained under that agent's key;
  3. the world resolves the actions in the signed order and signs `epoch_end`.

The log is the only output the grader reads. `sim_metrics` is returned
alongside it ONLY so tests can check that the grader's independent
re-derivation agrees with the simulator.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import blake3

from coordbench.config import WorldConfig
from coordbench.seeds import check_seed, substream
from coordbench.signing import EventLog, Signer, digest
from coordbench.types import Contender, Decision, action_to_dict
from coordbench.world import World

INTENT = "coordbench"


class EpisodeAbort(Exception):
    """Raised by a policy to end the episode cleanly (e.g. a spending cap).

    The episode is recorded as ABORTED in the log, never as a short run that
    happened to finish: an aborted episode and a completed one are different
    claims, and the grader must be able to tell them apart.
    """


@dataclass
class EpisodeResult:
    run_id: str
    log_path: Path
    log_blake3: str
    world_pubkey: str
    aborted: str | None
    sim_metrics: dict


def _scratch_root() -> str | None:
    shm = "/dev/shm"
    return shm if os.path.isdir(shm) and os.access(shm, os.W_OK) else None


def run_episode(cfg: WorldConfig, seed: int, contender: Contender,
                out_dir: Path, prereg_commit: str | None = None) -> EpisodeResult:
    check_seed(seed, prereg_commit)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = digest({"config": cfg.to_dict(), "seed": seed,
                     "contender": contender.name})[:16]
    log_path = out_dir / f"{run_id}.jsonl"
    with tempfile.TemporaryDirectory(prefix="coordbench-", dir=_scratch_root()) as wd:
        world = World(cfg, seed, Path(wd), run_id)
        log = EventLog(log_path)
        ws = Signer(seed, "world", "world")
        signers: dict[str, Signer] = {}
        public = world.public_info()
        policies = {}

        def wsign(e: int, payload: dict) -> None:
            env, _ = ws.sign(INTENT, e, payload, [], "world")
            log.append(env, payload)

        def admit(agent: str) -> None:
            signers[agent] = Signer(seed, agent, "agent")
            policies[agent] = contender.make_policy(
                agent, public, substream(seed, f"contender/{contender.name}/{agent}"))

        for a in world.sched.initial:
            admit(a)
        for js in world.sched.joins.values():
            for a in js:
                signers[a] = Signer(seed, a, "agent")
        g = world.genesis_payload()
        g["contender"] = contender.name
        g["prereg_commit"] = prereg_commit
        g["pubkeys"] = {a: s.pubkey for a, s in signers.items()}
        wsign(0, g)

        aborted = None
        e = 0
        try:
            for e in range(cfg.horizon):
                start = world.start_epoch(e)
                for a in start["joined"]:
                    policies[a] = contender.make_policy(
                        a, public, substream(seed, f"contender/{contender.name}/{a}"))
                wsign(e, start)
                decisions: dict[str, Decision] = {}
                env_hashes: dict[str, list[str]] = {}
                for a in sorted(world.alive):
                    obs = world.observe(a, e)
                    dec = policies[a].act(obs)
                    _check_decision(dec)
                    od = world.obs_digest(obs)
                    s = signers[a]
                    denv, dout = s.sign(
                        INTENT, e, {"kind": "decision", "epoch": e, "agent": a,
                                    "n_actions": len(dec.actions), "obs": od},
                        [od], contender.name, dec.tokens_in, dec.tokens_out)
                    log.append(denv, {"kind": "decision", "epoch": e, "agent": a,
                                      "n_actions": len(dec.actions), "obs": od})
                    hs = []
                    for i, act in enumerate(dec.actions):
                        p = {"kind": "action", "epoch": e, "agent": a, "idx": i,
                             "action": action_to_dict(act)}
                        aenv, aout = s.sign(INTENT, e, p, [dout], contender.name)
                        log.append(aenv, p)
                        hs.append(aout)
                    decisions[a] = dec
                    env_hashes[a] = hs
                wsign(e, world.resolve(e, start["order"], decisions, env_hashes))
        except EpisodeAbort as exc:
            aborted = str(exc) or "aborted"
        wsign(cfg.horizon, {"kind": "end", "aborted": aborted,
                            "epochs_run": e + 1 if aborted is None else e})
        log.close()
    h = blake3.blake3(log_path.read_bytes()).hexdigest()
    return EpisodeResult(run_id=run_id, log_path=log_path, log_blake3=h,
                         world_pubkey=ws.pubkey, aborted=aborted,
                         sim_metrics=dict(world.m))


def _check_decision(dec: Decision) -> None:
    if not isinstance(dec, Decision):
        raise TypeError(f"policy returned {type(dec).__name__}, not Decision")
    for a in dec.actions:
        action_to_dict(a)   # raises on anything that is not an Action
