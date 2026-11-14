"""Seeds: a development range, and a held-out range development never touches.

The held-out range is refused unless the caller passes the commit hash of the
preregistration (`research/coordbench/PREREG.md`). That does not make peeking
impossible -- nothing in-process can -- but it makes it a deliberate act that
leaves the hash in the result, rather than a typo.
"""
from __future__ import annotations

import blake3
import numpy as np

DEV_SEEDS = range(0, 100)
TEST_SEEDS = range(10_000, 10_100)


class HeldOutSeedError(RuntimeError):
    pass


def check_seed(seed: int, prereg_commit: str | None = None) -> None:
    if seed in TEST_SEEDS and not prereg_commit:
        raise HeldOutSeedError(
            f"seed {seed} is a held-out test seed; pass the PREREG commit hash "
            f"to run it")
    if seed not in DEV_SEEDS and seed not in TEST_SEEDS:
        raise ValueError(f"seed {seed} is in neither the dev nor the test range")


def substream(seed: int, name: str) -> np.random.Generator:
    """An RNG stream that depends only on (seed, name).

    Named streams keep the world identical across contenders: a contender
    drawing from its own stream can never shift a task cost or a churn event.
    """
    digest = blake3.blake3(f"coordbench/{seed}/{name}".encode()).digest()
    return np.random.Generator(np.random.PCG64(int.from_bytes(digest[:16], "big")))
