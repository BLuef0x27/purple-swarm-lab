"""Open value objects for the defensive-swarm spike.

Plain dataclasses with stable dicts, so the loop is inspectable and testable and
could later be fed by real Splunk events instead of the synthetic arena. See
docs/defensive-swarm-design.md.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Kill-chain stages a sentinel can tag (coarse, ATT&CK-aligned).
STAGES = ("recon", "enumeration", "access", "exploitation", "collection", "exfiltration")


@dataclass(frozen=True)
class Event:
    """One normalized detection signal (what a sentinel emits from Splunk)."""

    ts: float                 # seconds
    source: str               # attacker/user identity key (ip or session)
    plane: str                # web | tls | host | identity
    signal: str               # the rule/indicator that fired (e.g. detection-kit rule id)
    stage: str                # one of STAGES
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Campaign:
    """The correlator's swarm-level view: many signals from one source, fused."""

    source: str
    first_ts: float
    last_ts: float
    detected_ts: float  # when the swarm pattern crossed the threshold
    stages: list[str]
    event_count: int
    planes: list[str]
    canary_tripped: bool = False
    confidence: float = 0.0
    events: list[Event] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items() if k != "events"}
        d["events"] = [e.to_dict() for e in self.events]
        return d


@dataclass
class Proposal:
    """A proposed response. Propose-only in the spike: nothing executes."""

    action: str
    target: str
    tier: str                 # deception | friction | reversible | destructive
    reason: str
    auto_allowed: bool        # would the tier permit auto-execution? (not executed here)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RoundResult:
    campaigns: list[Campaign]
    proposals: list[Proposal]
    score: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "campaigns": [c.to_dict() for c in self.campaigns],
            "proposals": [p.to_dict() for p in self.proposals],
            "score": self.score,
        }
