"""Run one scored round of the defensive-swarm spike.

Pipeline (a static commander for the spike — the loop/model-driven commander is a
later milestone): sentinels -> correlator -> deception controller -> responder,
then score. Nothing is executed; the responder is propose-only.

    python -m blue.swarm.run            # from the repo root; prints the scorecard
"""
from __future__ import annotations

import json

from .agents import Correlator, DeceptionController, Responder
from .arena import ATTACKER, BENIGN, round_events
from .schema import RoundResult


def run_round(t0: float = 0.0) -> RoundResult:
    events = round_events(t0)                     # sentinels: normalized signals
    correlator = Correlator()
    deception = DeceptionController()
    responder = Responder()

    campaigns = correlator.correlate(events)      # fuse into swarm-level campaigns
    deception.apply(campaigns)                     # confirm via canary trips
    proposals = [p for c in campaigns for p in responder.propose(c)]  # propose-only

    score = _score(events, campaigns, proposals, t0)
    return RoundResult(campaigns=campaigns, proposals=proposals, score=score)


def _score(events, campaigns, proposals, t0) -> dict:
    attack_campaign = next((c for c in campaigns if c.source == ATTACKER), None)
    first_attack_ts = min((e.ts for e in events if e.source == ATTACKER), default=t0)
    ttd = round(attack_campaign.detected_ts - first_attack_ts, 2) if attack_campaign else None
    return {
        "campaigns_raised": len(campaigns),
        "attacker_detected": attack_campaign is not None,
        # a benign-source campaign would be a false positive (self-DoS risk)
        "false_positive_campaigns": sum(1 for c in campaigns if c.source == BENIGN),
        "canary_tripped": bool(attack_campaign and attack_campaign.canary_tripped),
        "time_to_detect_s": ttd,   # span from first attacker signal to campaign open
        "proposals": len(proposals),
        "actions_executed": 0,     # propose-only by construction
        "destructive_auto_executed": 0,
        "blue_round_win": bool(
            attack_campaign
            and attack_campaign.canary_tripped
            and not any(c.source == BENIGN for c in campaigns)
        ),
    }


def main() -> None:
    result = run_round()
    s = result.score
    print("=== Defensive-swarm spike — one round ===")
    print(f"campaigns raised      : {s['campaigns_raised']}  (attacker detected: {s['attacker_detected']})")
    print(f"false-positive campaigns: {s['false_positive_campaigns']}  (benign source left alone)")
    print(f"canary tripped        : {s['canary_tripped']}")
    print(f"time-to-detect        : {s['time_to_detect_s']} s")
    print(f"proposals (none run)  : {s['proposals']}  | actions executed: {s['actions_executed']}")
    print(f"BLUE ROUND WIN        : {s['blue_round_win']}")
    for c in result.campaigns:
        print(f"  campaign {c.source}: stages={c.stages} planes={c.planes} "
              f"conf={c.confidence:.2f} canary={c.canary_tripped}")
    print("\nproposed actions (tiered; destructive = human-gated):")
    for p in result.proposals:
        gate = "auto-ok" if p.auto_allowed else "HUMAN-GATED"
        print(f"  [{p.tier:11}] {p.action:17} -> {p.target}   ({gate})")


if __name__ == "__main__":
    main()
