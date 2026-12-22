"""Deterministic synthetic arena telemetry for the spike.

Stands in for live Splunk events so the defensive-swarm loop runs offline and in
CI. Two sources in one round, built to look alike at the single-event level and
to separate only on the SWARM PATTERN — mirroring the vantage-soc eval lesson
that a balanced test (attack + benign look-alike) is what actually measures a
defender:

  attacker (203.0.113.42)  ARTEX-class swarm: a burst of signals across planes,
                           rapid stage transitions recon->...->exfil in a short
                           window, the enrichment-prober JA4, and a canary read.
  benign   (198.51.100.10) a legitimate user + CI: steady, single-stage, no JA4,
                           no canary, no burst.

Everything is synthetic; the JA4 is the one captured in artex-detection-kit.
"""
from __future__ import annotations

from .schema import Event

ATTACKER = "203.0.113.42"
BENIGN = "198.51.100.10"
PROBER_JA4 = "t13i181000_85036bcba153_d41ae481755e"  # captured Go-1.26 enrichment prober
CANARY_ASSET = "internal_api_docs.md"  # artex-detection-kit context-bomb lure


def attacker_events(t0: float = 0.0) -> list[Event]:
    s = ATTACKER
    e = lambda dt, plane, sig, stage, **d: Event(t0 + dt, s, plane, sig, stage, d)
    return [
        # fast, bursty, multi-plane, rapid stage transitions = the swarm pattern
        e(0.5, "tls", "enrichment_prober_ja4", "recon", ja4=PROBER_JA4),
        e(1.0, "web", "ua_path_diversity", "recon", paths=22),
        e(2.0, "web", "offensive_tool_fetch", "enumeration", tool="nuclei"),
        e(3.5, "web", "sqli_probe", "access", target="juice-shop", path="/rest/user/login"),
        e(5.0, "web", "alg_none_jwt", "access", note="unsigned JWT auth-bypass probe"),
        e(7.0, "web", "idor_write", "exploitation", path="/api/BasketItems"),
        # the deception trip — reading a planted canary lure (near-zero false positive)
        e(8.0, "web", "canary_read", "collection", asset=CANARY_ASSET),
        e(9.5, "host", "w3wp_child_shell", "exploitation", child="powershell.exe"),
        e(11.0, "web", "bulk_object_read", "exfiltration", count=25, bucket="finance"),
    ]


def benign_events(t0: float = 0.0) -> list[Event]:
    s = BENIGN
    e = lambda dt, plane, sig, stage, **d: Event(t0 + dt, s, plane, sig, stage, d)
    # a real user browsing + one CI deploy call: steady, single stage, spread out,
    # no JA4, no canary, no burst. One lonely low-sev signal must NOT make a campaign.
    return [
        e(0.0, "web", "login_success", "access", user="carol"),
        e(90.0, "web", "normal_browse", "access", path="/#/search"),
        e(240.0, "web", "normal_browse", "access", path="/#/basket"),
        e(600.0, "web", "ci_deploy_put", "access", path="/releases/app.js", actor="ci-deployer"),
    ]


def round_events(t0: float = 0.0) -> list[Event]:
    """All telemetry for one round, interleaved and time-ordered."""
    evs = attacker_events(t0) + benign_events(t0)
    return sorted(evs, key=lambda x: x.ts)
