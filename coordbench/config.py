"""World settings.

The five load SETTINGS exist so a static-assignment contender is tested where
it should fail, not only where it should win. `static` is the regime in which
hash ownership plus an even budget split is close to optimal; each other
setting removes one assumption that ownership relies on, and `dynamic` removes
all three at once.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

SETTINGS = ("static", "skew", "churn", "arrivals", "dynamic")
PARTITIONS = ("none", "split")


@dataclass(frozen=True)
class WorldConfig:
    n_agents: int = 50
    horizon: int = 40               # decision epochs; every contender acts once per epoch
    # Sized so the partition window overlaps live work in EVERY setting (see
    # WORLD.md and test_partition_window_overlaps_live_work). With 4 tasks of
    # 1-3 epochs, all work ended before epoch 15 in three of five settings and
    # a partition there could disrupt nothing.
    tasks_per_agent: int = 8
    budget_fraction_num: int = 1    # B = total task cost * num / den
    budget_fraction_den: int = 2
    irreversible_frac: float = 0.3
    obs_delay: int = 2
    cost_lo: int = 10
    cost_hi: int = 100
    duration_lo: int = 2
    duration_hi: int = 8
    slack_lo: int = 4
    slack_hi: int = 30
    neighbor_k: int = 4             # ring-lattice degree of the public neighbor graph
    claim_lease: int = 6            # epochs before an unexecuted claim is reclaimable
    # load setting
    zipf_s: float = 0.0             # 0 = uniform keys
    arrival_spread: float = 0.0     # 0 = all tasks at epoch 0; else arrivals over [0, spread*horizon)
    churn_epochs: tuple[int, ...] = ()
    churn_frac: float = 0.0         # fraction of live agents that leave (and join) at each churn epoch
    # partition
    partition_start: int | None = None
    partition_end: int | None = None
    partition_frac: float = 0.5     # share of agents on side A
    replication_rate: int | None = None   # board deltas per direction per epoch after heal; None -> 2N
    setting: str = "static"
    partition: str = "none"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["churn_epochs"] = list(self.churn_epochs)
        return d

    @property
    def rep_rate(self) -> int:
        return self.replication_rate if self.replication_rate is not None else 2 * self.n_agents


def make_config(n_agents: int, setting: str = "static",
                partition: str = "none", **overrides) -> WorldConfig:
    if setting not in SETTINGS:
        raise ValueError(f"unknown setting {setting!r}")
    if partition not in PARTITIONS:
        raise ValueError(f"unknown partition {partition!r}")
    cfg = WorldConfig(n_agents=n_agents, setting=setting, partition=partition)
    skew = dict(zipf_s=1.1)
    churn = dict(churn_epochs=(10, 20, 30), churn_frac=0.1)
    arrivals = dict(arrival_spread=0.75)
    per = {"static": {}, "skew": skew, "churn": churn, "arrivals": arrivals,
           "dynamic": {**skew, **churn, **arrivals}}[setting]
    cfg = replace(cfg, **per)
    if partition == "split":
        cfg = replace(cfg, partition_start=15, partition_end=30)
    return replace(cfg, **overrides)
