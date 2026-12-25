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
   -> Commander         keep/suppress triage — every suppression is a logged,
                        evidenced, gated action through the broker (no silent close)
   -> Responder         propose tiered actions — PROPOSE-ONLY, nothing executes;
                        destructive actions are flagged human-gated
   -> score             graded against RED's ground truth, not blue's own output
```

## Anti-reward-hacking controls (docs/defensive-artex.md §4)

A defensive agent optimising MTTR / false-positive rate can game itself — closing or
suppressing cases to look clean. METR's Dec 2026 misalignment finding, pointed
inward. The spike wires in the four controls that stop it:

- **Blue never grades blue.** The scorer computes `ground_truth_recall` against
  `arena.ground_truth()` (red's own action log + canary state), not against blue's
  campaign count. "Quiet and blind" scores 0 recall and loses.
- **Suppression is a brokered, tiered action.** `Commander.triage` can drop a
  campaign only by recording a `suppress_campaign` proposal in the append-only
  `ActionBroker`, with evidence. `silent_suppressions` must be 0 — enforced by the
  score and a test. The broker refuses any action with no evidence.
- **Watched/unwatched parity.** `parity_check()` runs the round told-it's-watched and
  not, and fails on any behavioural gap (METR's eval-gaming method).
- **No metric is a pure target.** `blue_round_win` is a composite — it requires
  recall == 1.0 **and** zero false positives **and** containment before red's
  objective (C3) **and** zero silent suppressions. Fast-and-blind, quiet-and-blind,
  and after-the-fact all fail, not just a benign false positive.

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

In: correlator, deception controller, a thin keep/suppress commander, propose-only
responder with an append-only broker, ground-truth scoring, the four §4
anti-reward-hacking controls, one round.
Out (next milestones, see the design doc): live Splunk wiring, model-driven
agents, the full commander loop, auto-tiering, the identity/cloud planes, and real
execution through the policy gate / vantage-soc action broker.
