# Defensive-swarm spike (`blue/swarm/`)

A runnable, offline first increment of the defensive swarm from
[docs/defensive-swarm-design.md](../../docs/defensive-swarm-design.md). It proves
the loop end-to-end for one round without needing the live arena: real agent
logic driven by a **deterministic synthetic arena** (as the vantage-soc analyst
was built and tested before attaching live Splunk).

## The loop

```
sentinels (synthetic Splunk signals)
   -> Correlator        fuse signals into a swarm-level campaign on the SWARM
                        PATTERN (bursty, multi-stage, multi-plane), not any
                        single event
   -> DeceptionController  confirm via a canary trip (~0 false positive)
   -> Responder         propose tiered actions — PROPOSE-ONLY, nothing executes;
                        destructive actions are flagged human-gated
   -> score
```

The round runs two sources that look alike at the single-event level: an
ARTEX-class attacker swarm and a benign user + CI job. The test that matters is
that the benign source **never** raises a campaign or a proposal — the
false-positive failure the vantage-soc evaluation showed weak models fall into.

## Run / test

```bash
python -m blue.swarm.run          # from the repo root — prints the scorecard
python -m pytest blue/swarm -q    # the spike's invariants
```

## Scope

In: correlator, deception controller, propose-only responder, scoring, one round.
Out (next milestones, see the design doc): live Splunk wiring, model-driven
agents, the commander loop, auto-tiering, the identity/cloud planes, and real
execution through the policy gate / vantage-soc action broker.
