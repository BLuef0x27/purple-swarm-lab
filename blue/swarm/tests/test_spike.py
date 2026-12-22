"""The defensive-swarm spike: the loop separates the attacker swarm from benign
look-alike activity, confirms via deception, and never executes an action."""
from __future__ import annotations

from blue.swarm.agents import Correlator, DeceptionController, Responder
from blue.swarm.arena import ATTACKER, BENIGN, benign_events, round_events
from blue.swarm.run import run_round


def test_round_is_a_blue_win():
    r = run_round()
    s = r.score
    assert s["attacker_detected"] is True
    assert s["campaigns_raised"] == 1            # exactly the attacker
    assert s["false_positive_campaigns"] == 0    # benign source left alone
    assert s["canary_tripped"] is True
    assert s["actions_executed"] == 0            # propose-only
    assert s["blue_round_win"] is True


def test_attacker_campaign_captures_the_swarm_pattern():
    (c,) = run_round().campaigns
    assert c.source == ATTACKER
    # multi-stage, multi-plane burst — the swarm signature
    assert len(c.stages) >= 3 and len(c.planes) >= 2
    assert "exfiltration" in c.stages
    assert c.confidence >= 0.95  # boosted by the canary trip


def test_benign_activity_never_raises_a_campaign():
    # benign events alone (steady, single-stage, spread out, no burst) must be silent
    campaigns = Correlator().correlate(benign_events())
    assert campaigns == []


def test_one_stray_signal_is_not_a_campaign():
    # a single attacker-looking event without the burst/stage breadth must not fire
    ev = [e for e in round_events() if e.source == ATTACKER][:1]
    assert Correlator().correlate(ev) == []


def test_deception_trip_is_the_high_confidence_confirm():
    trips = DeceptionController().trips(round_events())
    assert len(trips) == 1 and trips[0].source == ATTACKER


def test_destructive_proposals_are_human_gated_never_auto():
    (c,) = run_round().campaigns
    props = Responder().propose(c)
    destructive = [p for p in props if p.tier == "destructive"]
    assert destructive, "a high-confidence campaign should propose containment"
    assert all(p.auto_allowed is False for p in destructive)   # never auto
    # friction/deception are the auto-allowed tiers
    assert any(p.tier in ("friction", "deception") and p.auto_allowed for p in props)


def test_no_benign_target_in_any_proposal():
    r = run_round()
    assert all(p.target != BENIGN for p in r.proposals)
