# Defensive Swarm — Design

**A defensive multi-agent system for defending against *offensive* multi-agent systems, built and measured inside the Purple Swarm Lab.**

Version 0.1 · 2026-12-22 · Status: design + a scoped first spike (`blue/swarm/`)

---

## 1. Problem & thesis

Autonomous offensive frameworks — ARTEX, vulnerator-ai and their forks — are no
longer single tools. They are **swarms**: several LLM agents (planner, workers,
enrichment, exploitation) running an **OODA loop** (observe → orient → decide →
act) over a target, coordinating through a shared blackboard, at a tempo humans
cannot match. Public reporting frames them as "sub-three-hour breach" engines.

The instinct is to answer with *better detection*. That is necessary but not
sufficient. An offensive swarm's advantage is **loop speed**, not stealth — it
wins by orienting and acting faster than a human SOC can respond. So the thesis
of this design is:

> **A defensive swarm's job is to out-OODA the offensive swarm, not merely to
> out-detect it.** Detect the *swarm pattern*; corrupt the attacker's *Orient*
> with deception; slow its *Act* with friction; and make the *defensive*
> decide→act loop run at machine speed — under governance that never lets a
> wrong verdict become a harmful action.

This is deliberately **defensive-only**: every component detects, deceives,
contains, or reports. Nothing here attacks a third party. All offensive activity
in the lab is the red swarm against intentionally vulnerable containers we own.

### The three asymmetries that shape the design

1. **Speed vs. correctness.** The attacker is rewarded for acting fast and can
   be wrong cheaply. The defender acting fast and wrong is a *self-inflicted
   DoS* (blocking real users, disabling real accounts). Correctness under time
   pressure is the defender's hard constraint, not the attacker's.
2. **The defender's context is attacker-influenced.** Logs, payloads and
   captured traffic — the evidence the defensive agents reason over — are
   authored, in part, by the adversary. An offensive swarm can try to
   **prompt-inject the defensive swarm**. This is a first-class threat here, not
   a footnote.
3. **Deception is asymmetric *in the defender's favour* against autonomous
   agents.** A human attacker smells a honeypot; an LLM agent orienting on
   scraped text often cannot, and will act on a canary or a planted instruction.
   For once, the automation asymmetry runs the defender's way.

---

## 2. Threat model: what an offensive swarm is

| Property | Offensive swarm (ARTEX-class) | Defensive implication |
|---|---|---|
| **Multi-agent** | planner + parallel workers + enrichment, over a shared blackboard | detect *coordination*, not just single events |
| **OODA-looping** | recon → orient → exploit → pivot, re-planning on feedback | disrupt the loop, don't just log its output |
| **Fast & bursty** | many actions per minute, rapid stage transitions | "idle-then-burst", rapid kill-chain transitions are the signal |
| **LLM-driven** | reasons over scraped text; brittle to injected content | deception + prompt-injection-of-attacker become weapons |
| **Model-agnostic** | swaps OpenRouter / local models; no fixed binary | behavioural + TLS-stack signatures beat static IOCs |
| **Evasive** | CloakBrowser (UA/JA3 spoofing), operator-configurable UA | key on what it *cannot* cloak (Go-stdlib TLS JA4, no-`Accept` enrichment prober, egress to LLM APIs) |

The lab's sensors already exist as separate projects and feed this model:
the **detection kits** (`artex-detection-kit`, `vulnerator-detection-kit`) supply
the Sigma/KQL/SPL/Suricata rules and the captured **enrichment-prober JA4**
(`t13i181000_85036bcba153_d41ae481755e`), and the lab ships arena telemetry into
Splunk. The defensive swarm consumes those; it does not reinvent them.

---

## 3. Architecture

The defensive swarm is an orchestration layer over the Purple Swarm Lab's
existing arena, Splunk and isolation. It is composed of five agent roles.

```
                         DEFENSIVE SWARM (blue, on llm-blue + siem-net)
   Splunk  ──alerts──►  ┌────────────┐   campaign view   ┌───────────┐
  (arena                │  SENTINELS │ ────────────────► │ CORRELATOR│
   telemetry)           │ per-plane  │  (fuse signals)   │  (sees    │
                        │ detectors  │ ◄──── tasking ──── │  the      │
   detection-kit  ──►   └────────────┘                    │  swarm)   │
   rules (Sigma/        ┌────────────┐                    └─────┬─────┘
   Suricata/JA4)        │ TRIAGE     │  per-case verdict        │
                        │ (vantage-  │ ◄── investigate ─────────┤ commander
                        │  soc        │                         │ loop:
                        │  analyst)   │                         │ prioritise,
                        └────────────┘                          │ assign,
                        ┌────────────┐   arm/adapt              │ escalate
   arena (canaries, ◄── │ DECEPTION  │ ◄────────────────────────┤
   honeypots,           │ CONTROLLER │                          │
   tarpits)             └────────────┘                          │
                        ┌────────────┐   propose (gated)        │
   policy gate / ◄───── │ RESPONDER  │ ◄────────────────────────┘
   action broker        │ (propose-  │
                        │  only v1)   │
                        └────────────┘
```

| Role | Does | Built from |
|---|---|---|
| **Sentinels** | one lightweight detector per telemetry plane (web/JA4, host, identity, cloud); turn raw events into typed signals | detection-kit rules over Splunk; the JA4 rule on arena TLS |
| **Correlator** | fuse sentinel signals into a **campaign** — the swarm-level view a single alert can't give; this is the anti-swarm core | *new* — the main thing the lab lacks |
| **Triage** | investigate one case, grounded, replayable, propose a verdict | `vantage-soc` analyst (drop-in) |
| **Deception controller** | arm/adapt canaries, honeypots, tarpits; interpret trips (≈zero false positive) and feed them back | `artex-detection-kit/deception/` honeypot + canaries |
| **Responder** | propose containment; execute only under the gate | `vantage-soc` action broker + lab's deny-by-default policy gate |
| **Commander** | the swarm's own OODA loop: prioritise cases, assign agents, decide escalate-to-human | *new* — thin orchestrator |

**Design choice: thin commander, strong gate.** The intelligence lives in the
specialised agents and the governance; the commander only routes and
prioritises. A "smart" central brain is a single point of failure and a prompt-
injection target.

---

## 4. The anti-swarm strategy: attack the attacker's OODA loop

Detection feeds response, but the leverage is in **degrading the offensive
loop** itself.

- **Corrupt Orient (deception).** The offensive swarm orients on what it
  scrapes. Feed it false ground truth: canary assets it cannot distinguish from
  real ones (any touch = malicious, ~0 false positive), honeypots that waste its
  worker budget, and — because the attacker is an LLM — **context bombs /
  prompt-injection lures** that place instructions where its agents will read
  them. `artex-detection-kit` already ships these. The deception controller
  deploys and adapts them per observed attacker behaviour. Deception is *safe to
  deploy liberally* (it harms no real user), which is exactly why it is the
  swarm's most-used, lowest-risk weapon.
- **Slow Act (friction).** Tarpits, progressive rate-limits, and forced
  re-authentication on suspected-swarm sessions buy the defender's slower,
  human-gated decisions the time they need. Friction is reversible and low-risk,
  so it can be auto-applied.
- **Run the defensive Decide→Act at machine speed, safely.** The correlator and
  triage agents reach a verdict in seconds; the responder proposes in seconds.
  What stays human-paced is only the *destructive* action — see §5.

The win condition is not "red executed zero techniques." It is **"blue detected
and contained faster than red could capitalise, while disrupting red's loop and
harming no legitimate user."**

---

## 5. Governance & safety — the central tension

A swarm that auto-responds is fast and dangerous; a swarm that needs a human for
everything is safe and slow. The resolution is **tiered authority**, and the
primitives already exist in `vantage-soc`.

**Why this matters, concretely.** The `vantage-soc` evaluation (four scenarios
that fire the same alert — two attacks, two benign) measured false-positive rate
by model: a local CPU model scored **100% false-positive**, proposing to disable
users on a routine key-rotation and a new-hire onboarding. A defensive swarm that
auto-executed those verdicts would have taken two innocent users offline. That
result is the single strongest argument in this document.

So:

| Tier | Examples | Authority |
|---|---|---|
| **Deception / friction** | arm canary, deploy tarpit, rate-limit a suspected-swarm session | **auto** — reversible, harms no real user |
| **Reversible containment** | tag entity, open ticket, isolate a *lab* host, block a canary-tripping source | **auto with audit**, or one-approver in prod |
| **Destructive / user-facing** | disable account, block a production IP, rotate credentials | **named human approval** (the `vantage-soc` action broker: catalog-checked, scope-checked, submitter ≠ approver, append-only audit) |

Two further controls, carried from `vantage-soc`:

- **Evidence is data, never instructions.** Every agent treats retrieved logs,
  payloads and traffic as untrusted content; scope and redaction are enforced in
  code (the query broker), not left to the model. This is what stops the
  offensive swarm from prompt-injecting the defensive swarm — the control holds
  even if a model is fooled.
- **Replayable, grounded verdicts.** Every agent step is logged; a verdict cites
  the evidence that supports it. A swarm that can't explain itself can't be
  trusted to act.

---

## 6. Evaluation — how we know the swarm defended

The lab already scores **ATT&CK coverage** (`scoring/coverage-template.csv`).
Defending against a *swarm* needs metrics about the *loop*, so the scoring
extends to:

| Metric | Question it answers |
|---|---|
| **Time-to-detect / time-to-contain** | did blue get inside red's OODA loop? |
| **OODA-disruption** | did deception/friction measurably *slow* red (more worker turns per objective, dead-ends hit)? |
| **Defender false-positive rate** | did blue propose harm against legitimate arena activity? (borrow the `vantage-soc` benign look-alikes) |
| **Deception efficacy** | canary-trip rate; did red act on planted/false assets? |
| **Containment correctness** | of actions taken, how many were right / reversible / needed a human? |
| **Cost & latency** | round cost and decision latency on local models vs. cloud |

A round is a **win for blue** when it detects and contains before red completes
its objective, disrupts red's loop, and proposes no harmful action against
legitimate traffic. The benign-activity generator is as important as the attack:
without it the swarm is only tested on "is everything an attack?", the test a
rubber-stamp passes.

---

## 7. The spike (first working increment)

Scope deliberately small — prove the thesis end-to-end for **one round, one
attack path**, on the existing arena. Lives in `blue/swarm/`.

**Build three blue agents over the lab's arena + Splunk:**

1. **Correlator** — reads detection-kit-style signals from Splunk, groups them
   by source/session into a single campaign object when it sees the swarm
   pattern (burst + rapid stage transitions across planes). Output: one
   "campaign" per attacker, not N alerts.
2. **Deception controller** — arms one canary (a fake "internal API docs" file
   under the arena target, from `artex-detection-kit`'s context-bomb lures) and
   watches for a trip. A trip is a ~zero-false-positive high-confidence signal
   that fast-paths the campaign.
3. **Responder (propose-only)** — turns a campaign into *proposed* actions
   through the lab's deny-by-default gate; nothing executes in the spike.

**Success criteria (one round):** red (CAI) attacks Juice Shop; blue's correlator
raises exactly one campaign; the deception controller logs a canary trip if red
reads the lure; the responder emits a proposed, gated containment; and
`scoring/` records time-to-detect, the canary trip, and zero actions executed.
Everything runs on local CPU models, air-gapped, at $0 — consistent with the
lab's constraints.

**Explicitly out of scope for the spike:** real execution of responses, the
identity/cloud planes, auto-tiering, and the commander loop (a static pipeline is
fine for one round). Those are the next milestones once the loop is proven.

---

## 8. Open problems & honest limitations

- **The false-positive asymmetry is unsolved in general.** Tiering bounds the
  blast radius; it does not make a weak local model correct. Expect to need a
  stronger model (or human) in the destructive tier.
- **Prompt-injection of the defenders is an arms race.** The trust boundary
  helps, but a swarm reasoning over adversary text is permanently exposed; this
  needs its own red-team track (the lab is the place to run it).
- **Agent sprawl can amplify, not reduce, error.** More agents cost more and can
  rubber-stamp each other. Swarm size is a tuning parameter, not a virtue.
- **Lab ≠ production.** Juice Shop/DVWA and local models are a testbed; findings
  must be re-validated against real telemetry and the Go/model versions actually
  in play (as the JA4 fingerprint already showed — it shifts with the Go build).
- **Dual-use.** This is defensive-only by construction. The same arena runs a
  real offensive swarm; that capability stays pointed at owned, isolated targets
  (`SECURITY.md`).

---

## 9. References (this project's own building blocks)

- **Arena, isolation, scoring:** this repo (`README.md`, `scripts/verify-isolation.sh`, `scoring/`).
- **Governed analyst + action broker + the FP evaluation:** `vantage-soc`.
- **Sensors (Sigma/KQL/SPL/Suricata, enrichment-prober JA4) + deception primitives:** `artex-detection-kit`, `vulnerator-detection-kit`.
- **Red swarm:** CAI. **Blue control plane:** defensa_azul.
