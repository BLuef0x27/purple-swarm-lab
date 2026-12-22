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
}


class Responder:
    """Turns a campaign into PROPOSED actions, tagged by authority tier. The spike
    executes nothing; destructive actions are flagged as human-gated per the
    design's tiered model (and the vantage-soc action broker)."""

    def propose(self, campaign: Campaign) -> list[Proposal]:
        src = campaign.source
        out = [
            self._p("deploy_tarpit", src, "slow the swarm's Act loop (reversible)"),
            self._p("rate_limit", src, "add friction to the suspected-swarm session"),
            self._p("tag_source", src, "mark the campaign source for tracking"),
            self._p("open_incident", src, "raise an incident with the campaign evidence"),
        ]
        if campaign.canary_tripped:
            out.append(self._p("arm_more_canaries", src,
                               "canary tripped — expand deception to map intent"))
        if campaign.confidence >= 0.95:
            # high-confidence containment — but destructive, so human-gated
            out.append(self._p("block_ip", src,
                               "high-confidence campaign; perimeter block (needs human approval)"))
        return out

    def _p(self, action: str, target: str, reason: str) -> Proposal:
        tier, auto = _CATALOG[action]
        return Proposal(action=action, target=target, tier=tier, reason=reason, auto_allowed=auto)
