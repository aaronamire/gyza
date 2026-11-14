"""Deterministic signing over gyza's own envelope format.

`gyza.icp.ICPSigner.sign_action` stamps `time.time_ns()`, so two runs of the
same seed would produce different logs. Here the envelope is built with the
simulated epoch as its timestamp and passed to `gyza.icp.sign_envelope`
unchanged -- the hashing, canonical encoding and Ed25519 are gyza's, not
reimplemented. Ed25519 is deterministic, so a seed reproduces its log byte for
byte.

Keys are DERIVED from the run seed and are worthless outside the run: this
must never touch `~/.gyza`, and it does not.
"""
from __future__ import annotations

import json
from dataclasses import asdict

import blake3
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from gyza.icp import ICPEnvelope, compute_envelope_hash, sign_envelope
from gyza.identity import manifest_hash_hex

BACKEND = "coordbench"
EPOCH_NS = 1_000_000_000   # one epoch rendered as one second of envelope time


def canonical(obj) -> bytes:
    """The same canonical form gyza signs: sorted keys, no whitespace, no NaN."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(obj) -> str:
    return blake3.blake3(canonical(obj)).hexdigest()


class Signer:
    """One identity's append-only chain. `parent_envelope_hash` links every
    envelope to the signer's previous one, so `gyza.icp.verify_chain` applies
    to each signer's sub-log as-is."""

    def __init__(self, run_seed: int, name: str, role: str):
        self.seed = blake3.blake3(
            f"coordbench/key/{run_seed}/{name}".encode()).digest()
        sk = Ed25519PrivateKey.from_private_bytes(self.seed)
        self.pubkey = sk.public_key().public_bytes_raw().hex()
        self.name = name
        self.manifest_hash = manifest_hash_hex(
            {"coordbench_identity": name, "role": role, "pubkey": self.pubkey})
        self._prev: ICPEnvelope | None = None
        self._seq = 0

    def sign(self, intent_id: str, epoch: int, payload: dict,
             input_hashes: list[str], model: str,
             tokens_in: int = 0, tokens_out: int = 0) -> tuple[ICPEnvelope, str]:
        out = digest(payload)
        env = ICPEnvelope(
            intent_id=intent_id,
            action_id=f"{self.name}/{self._seq}",
            agent_pubkey=self.pubkey,
            capability_manifest_hash=self.manifest_hash,
            input_hashes=list(input_hashes) or [out],
            output_hash=out,
            parent_envelope_hash=(compute_envelope_hash(self._prev)
                                  if self._prev is not None else None),
            timestamp_ns=epoch * EPOCH_NS + self._seq,
            inference_backend=BACKEND,
            model_identifier=model,
            duration_ms=0,
            tokens_in=int(tokens_in),
            tokens_out=int(tokens_out),
        )
        env = sign_envelope(env, self.seed)
        self._prev = env
        self._seq += 1
        return env, out


class EventLog:
    """Append-only JSONL of `{"envelope": ..., "payload": ...}` lines.

    The payload travels beside its envelope; the envelope commits to it
    through `output_hash`, so a grader that re-hashes the payload detects any
    edit to it.
    """

    def __init__(self, path):
        self.path = path
        self._f = open(path, "w", encoding="utf-8")
        self.n = 0

    def append(self, env: ICPEnvelope, payload: dict) -> None:
        self._f.write(json.dumps({"envelope": asdict(env), "payload": payload},
                                 sort_keys=True, separators=(",", ":"),
                                 allow_nan=False))
        self._f.write("\n")
        self.n += 1

    def close(self) -> None:
        self._f.close()
