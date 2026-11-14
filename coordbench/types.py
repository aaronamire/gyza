"""The contender interface: what an agent sees and what it may do.

Every contender -- LLM or not -- receives exactly these objects and may emit
exactly these actions. Fairness lives here: if a field is not on
`Observation`, no decentralized contender can know it, and a text agent is
shown a rendering of the same object.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Union


@dataclass(frozen=True)
class Task:
    id: str
    key: int            # owner-locality key; Zipf-skewed under `skew`
    cost: int           # integer budget units -- no floats reach a signature
    value: int
    duration: int       # epochs the executor is busy
    arrival: int        # epoch the task enters the world
    deadline: int       # value is earned iff start + duration <= deadline
    irreversible: bool  # executing twice is a counted failure

    def to_dict(self) -> dict:
        return {"id": self.id, "key": self.key, "cost": self.cost,
                "value": self.value, "duration": self.duration,
                "arrival": self.arrival, "deadline": self.deadline,
                "irreversible": self.irreversible}


# --- actions ---------------------------------------------------------------

@dataclass(frozen=True)
class Claim:
    task_id: str


@dataclass(frozen=True)
class Release:
    task_id: str


@dataclass(frozen=True)
class Execute:
    task_id: str


@dataclass(frozen=True)
class Transfer:
    to: str
    amount: int


@dataclass(frozen=True)
class Send:
    """`to=None` broadcasts to every live agent the sender can reach."""
    payload: str
    to: tuple[str, ...] | None = None


Action = Union[Claim, Release, Execute, Transfer, Send]

MAX_PAYLOAD_BYTES = 4096


def action_to_dict(a: Action) -> dict:
    if isinstance(a, Claim):
        return {"type": "claim", "task_id": a.task_id}
    if isinstance(a, Release):
        return {"type": "release", "task_id": a.task_id}
    if isinstance(a, Execute):
        return {"type": "execute", "task_id": a.task_id}
    if isinstance(a, Transfer):
        return {"type": "transfer", "to": a.to, "amount": int(a.amount)}
    if isinstance(a, Send):
        return {"type": "send", "payload": a.payload,
                "to": None if a.to is None else list(a.to)}
    raise TypeError(f"not an action: {a!r}")


@dataclass(frozen=True)
class Decision:
    actions: tuple[Action, ...] = ()
    # Inference accounting. Zero for every non-LLM contender; the grader sums
    # these from the signed decision envelopes, never from contender code.
    tokens_in: int = 0
    tokens_out: int = 0


# --- observations ----------------------------------------------------------

@dataclass(frozen=True)
class TaskView:
    task: Task
    claimed_by: str | None   # as recorded on the agent's board replica, as of `as_of`
    done: bool               # executed, as recorded on that replica


@dataclass(frozen=True)
class Message:
    sender: str
    sent_epoch: int
    payload: str


@dataclass(frozen=True)
class Feedback:
    """The synchronous result of one of the agent's own actions last epoch.

    An agent knows immediately whether its own `try_claim` returned True --
    the call is synchronous -- so this is not delayed like the rest of the
    view. It carries no information about anyone else.
    """
    action: dict
    ok: bool
    reason: str = ""


@dataclass(frozen=True)
class Observation:
    epoch: int
    agent_id: str
    as_of: int                          # epoch the shared view reflects (epoch - delay)
    tasks: tuple[TaskView, ...]         # arrived by `as_of`, from the agent's replica
    budget_total: int                   # B, public
    spent_known: int                    # total spend visible on the agent's side as of `as_of`
    own_slice: int                      # exact, current: an agent knows its own balance
    slices_known: dict                  # agent -> balance, as of `as_of`, own side
    alive_known: tuple[str, ...]        # agents known alive as of `as_of`, own side
    neighbors: tuple[str, ...]          # fixed communication graph (public)
    busy_until: int                     # agent may Execute iff epoch >= busy_until
    inbox: tuple[Message, ...]
    feedback: tuple[Feedback, ...]


@dataclass(frozen=True)
class PublicInfo:
    """What every agent knows at start. Identical for every contender."""
    n_agents_initial: int
    horizon: int
    budget_total: int
    obs_delay: int
    n_keys: int
    agent_ids_initial: tuple[str, ...]
    neighbors: dict                    # agent -> tuple of neighbor ids


class Policy(Protocol):
    def act(self, obs: Observation) -> Decision: ...


class Contender(Protocol):
    """One policy instance per agent. Decentralized contenders must keep all
    cross-agent information in messages; `make_policy` is the only seam."""
    name: str

    def make_policy(self, agent_id: str, public: PublicInfo,
                    rng) -> Policy: ...
