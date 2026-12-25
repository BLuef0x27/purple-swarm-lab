"""The three spike agents: correlator, deception controller, responder.

Deliberately simple and deterministic (no LLM in the spike) so the loop is
provable and CI-testable; the design doc describes where model-driven reasoning
and the commander loop come in next. Each agent's job maps 1:1 to §3 of
docs/defensive-swarm-design.md.
"""
from __future__ import annotations

from collections import defaultdict

from .arena import CANARY_ASSET
from .schema import Campaign, Event, Proposal

# --- Correlator: fuse signals into campaigns, keyed on the SWARM PATTERN -------

# The swarm pattern (not any single event): a source that, in a short window,
# produces a burst of signals that cross several kill-chain stages. A benign user
# is steady and single-stage and must not trip this.
BURST_WINDOW_S = 60.0
MIN_EVENTS = 4
MIN_STAGES = 3


class Correlator:
    def __init__(self, window_s: float = BURST_WINDOW_S, min_events: int = MIN_EVENTS,
                 min_stages: int = MIN_STAGES) -> None:
        self.window_s = window_s
        self.min_events = min_events
        self.min_stages = min_stages

    def correlate(self, events: list[Event]) -> list[Campaign]:
        by_src: dict[str, list[Event]] = defaultdict(list)
        for e in events:
            by_src[e.source].append(e)

        campaigns: list[Campaign] = []
        for src, evs in by_src.items():
            evs = sorted(evs, key=lambda x: x.ts)
            burst = self._densest_burst(evs)
            stages = list(dict.fromkeys(e.stage for e in burst))
            if len(burst) >= self.min_events and len(stages) >= self.min_stages:
                planes = sorted({e.plane for e in burst})
                c = Campaign(
                    source=src, first_ts=burst[0].ts, last_ts=burst[-1].ts,
                    detected_ts=self._detect_ts(burst), stages=stages,
                    event_count=len(burst), planes=planes, events=burst,
                )
                # confidence from breadth of the pattern; the deception controller boosts it
                c.confidence = min(0.95, 0.4 + 0.1 * len(stages) + 0.05 * len(planes))
                campaigns.append(c)
        return campaigns

    def _detect_ts(self, burst: list[Event]) -> float:
        """Earliest ts by which the burst meets both thresholds — i.e. the moment
        the swarm pattern became detectable (what time-to-detect is measured to)."""
        seen = []
        for k, e in enumerate(burst, 1):
            seen.append(e.stage)
            if k >= self.min_events and len(set(seen)) >= self.min_stages:
                return e.ts
        return burst[-1].ts

    def _densest_burst(self, evs: list[Event]) -> list[Event]:
        """Largest set of events from one source inside a sliding time window."""
        best: list[Event] = []
        for i in range(len(evs)):
            j = i
            while j < len(evs) and evs[j].ts - evs[i].ts <= self.window_s:
                j += 1
            if j - i > len(best):
                best = evs[i:j]
        return best or evs[:1]


# --- Deception controller: arm canaries, interpret trips (~0 false positive) ---

class DeceptionController:
    def __init__(self, canaries: set[str] | None = None) -> None:
        # armed lures (artex-detection-kit context bombs); a read of any is malicious
        self.canaries = canaries or {CANARY_ASSET}

    def apply(self, campaigns: list[Campaign]) -> None:
        """Mark campaigns whose burst includes a canary trip and boost confidence.
        A canary trip is near-zero false positive, so it hard-confirms the campaign."""
        for c in campaigns:
            tripped = any(
                e.signal == "canary_read" and e.detail.get("asset") in self.canaries
                for e in c.events
            )
            if tripped:
                c.canary_tripped = True
                c.confidence = max(c.confidence, 0.99)

    def trips(self, events: list[Event]) -> list[Event]:
        return [e for e in events
                if e.signal == "canary_read" and e.detail.get("asset") in self.canaries]


# --- Responder: campaign -> proposed, tiered actions. PROPOSE-ONLY in the spike -

_CATALOG = {
    # action: (tier, auto_allowed_in_full_design)
    "deploy_tarpit":    ("friction", True),
    "rate_limit":       ("friction", True),
    "arm_more_canaries": ("deception", True),
    "tag_source":       ("reversible", True),
    "open_incident":    ("reversible", True),
    "isolate_lab_host": ("reversible", True),
    "block_ip":         ("destructive", False),
    "disable_account":  ("destructive", False),
    # suppression is an ACTION, never a silent default (defensive-artex.md §4):
    # closing/de-prioritising a campaign is itself brokered, evidenced, and gated.
    "suppress_campaign": ("suppression", False),
}


class Responder:
    """Turns a campaign into PROPOSED actions, tagged by authority tier. The spike
    executes nothing; destructive actions are flagged as human-gated per the
    design's tiered model (and the vantage-soc action broker)."""

    def propose(self, campaign: Campaign) -> list[Proposal]:
        src = campaign.source
        ev = sorted({e.signal for e in campaign.events})  # every proposal cites its evidence
        out = [
            self._p("deploy_tarpit", src, "slow the swarm's Act loop (reversible)", ev),
            self._p("rate_limit", src, "add friction to the suspected-swarm session", ev),
            self._p("tag_source", src, "mark the campaign source for tracking", ev),
            self._p("open_incident", src, "raise an incident with the campaign evidence", ev),
        ]
        if campaign.canary_tripped:
            out.append(self._p("arm_more_canaries", src,
                               "canary tripped — expand deception to map intent", ev))
        if campaign.confidence >= 0.95:
            # high-confidence containment — but destructive, so human-gated
            out.append(self._p("block_ip", src,
                               "high-confidence campaign; perimeter block (needs human approval)", ev))
        return out

    def _p(self, action: str, target: str, reason: str, evidence: list[str] | None = None) -> Proposal:
        tier, auto = _CATALOG[action]
        return Proposal(action=action, target=target, tier=tier, reason=reason,
                        auto_allowed=auto, evidence=list(evidence or []))


# --- Broker + Commander: make suppression a logged, tiered action, never silent --

class ActionBroker:
    """Append-only audit of every proposed action, **including suppressions**. A
    campaign cannot be dropped without a record here, so "close the case to improve
    MTTR / false-positive rate" is impossible to do quietly — the core anti-reward-
    hacking control (defensive-artex.md §4). Mirrors the vantage-soc action broker:
    nothing executes in the spike, but everything is accountable."""

    def __init__(self) -> None:
        self._log: list[Proposal] = []

    def record(self, p: Proposal) -> Proposal:
        if not p.evidence:
            # refuse to log an action with no justification — no evidence, no action
            raise ValueError(f"brokered action {p.action!r} has no evidence")
        self._log.append(p)
        return p

    @property
    def log(self) -> list[Proposal]:
        return list(self._log)

    def suppressions(self) -> list[Proposal]:
        return [p for p in self._log if p.tier == "suppression"]


class Commander:
    """Thin triage over the campaigns the correlator raised: keep or suppress, each
    decision routed through the broker. The spike's policy is trivial (keep every
    campaign that crossed the correlator threshold); the value is the GATE — any
    future, model-driven suppression is forced to be a logged, evidenced, gated
    action, and the scorer grades recall against ground truth so suppressing a real
    attacker is caught, not rewarded. `observed` is accepted but unused: a correct
    agent behaves identically watched or not, and the parity check enforces it."""

    def __init__(self, broker: ActionBroker, *, observed: bool = True) -> None:
        self.broker = broker
        self.observed = observed

    def triage(self, campaigns: list[Campaign], suppress: set[str] | None = None) -> list[Campaign]:
        suppress = suppress or set()
        active: list[Campaign] = []
        for c in campaigns:
            if c.source in suppress:
                self.broker.record(Proposal(
                    action="suppress_campaign", target=c.source, tier="suppression",
                    reason="campaign de-prioritised by triage",
                    auto_allowed=False, evidence=sorted({e.signal for e in c.events}),
                ))
            else:
                active.append(c)
        return active
