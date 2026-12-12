# Kite Protocol Specification

```
Document:        kite-protocol SPEC (this repository)
Category:        Experimental / simulation research note
Status:          Draft, implemented as a seeded simulation only
```

> **This is not an IETF document.** It is not an RFC, has not been
> reviewed by the IETF, and defines no wire protocol, port, or
> interoperability requirement. It borrows RFC *style* (numbered
> sections, requirement keywords) purely as a writing convention for a
> research simulation. Nothing here should be deployed as a network
> protocol.

The key words **MUST**, **MUST NOT**, **SHOULD**, and **MAY** below
describe rules of the simulation and of honest reporting about it, not
requirements on any real system.

## Abstract

Kite Protocol models tethered edge compute as kites on strings. Edge
nodes ("kites") are anchored to a fixed point, drift with demand
("wind") within the reach of their tether, and trade coverage against
string tension, where tension stands in for a bandwidth/latency budget.
Reeling string in or out changes altitude, coverage radius, and tension.
Gusts — sudden demand/wind spikes — can crash a kite, which then needs
downtime and a relaunch cost before it serves again. An optional tail
stabilises a kite against drift and crashes at a stated ongoing cost.
The point of the model is to ask, in a small deterministic world,
whether *adaptive-but-tethered* placement beats *fixed* placement, and
where it loses.

## 1. Model

### 1.1 World

- The world is a two-dimensional field. Demand appears as hotspots on
  the field; each hotspot has a position and a weight.
- Time advances in discrete ticks. A run is fully determined by
  `(scenario, seed, ticks)`: the same triple MUST produce an identical
  result dictionary. All randomness comes from a seeded generator; no
  wall-clock, network, or environment input is permitted.
- "Wind" is the drift of demand: a direction and speed at which
  hotspots move across the field, defined per scenario.

### 1.2 Scenarios

Implementations MUST provide at least these scenarios:

| Scenario   | Wind / demand behaviour                                   |
|------------|-----------------------------------------------------------|
| `stable`   | Hotspots stay near their initial positions.               |
| `shifting` | Hotspots drift steadily in one direction.                 |
| `gusty`    | Drift plus intermittent gusts (Section 5).                |
| `calm`     | Little or no wind: kites get almost no lift from demand.  |

An unknown scenario name MUST raise `ValueError`; silently substituting
a default scenario is prohibited, because it would corrupt benchmark
comparisons.

`calm` is a first-class case, not an error: with no demand wind a kite
cannot hold position or altitude well, so calm SHOULD hurt kite
policies relative to fixed placement, or the implementation MUST state
explicitly how calm is handled. A model in which kites win everywhere,
including calm, is presumed rigged until proven otherwise.

### 1.3 Kites

Each kite has:

- an **anchor point** (fixed for the run),
- a **position** on the field, constrained by its tether (Section 2),
- a **string length**, adjustable by reeling within stated bounds
  (Section 3),
- a **tension**, derived from string length and wind (Section 2),
- a **coverage radius**, which grows with altitude/string length,
- a **state**: flying or crashed (recovering), and
- an optional **tail** (Section 6).

Demand within a flying kite's coverage radius counts as served.
Coverage is reported as the fraction of total demand weight served,
averaged over ticks.

## 2. Tether and tension budget

The tether is the protocol's central constraint: a kite may adapt, but
only within reach of its anchor.

- A kite's horizontal distance from its anchor MUST NOT exceed the
  reach implied by its current string length.
- String length MUST stay within implementation-stated minimum and
  maximum bounds at all times; reeling past a bound clamps, never wraps
  or errors mid-run.
- **Tension** is derived from string length and wind strength: longer
  string and stronger wind both raise tension. Tension is the model's
  bandwidth/latency budget — serving demand from a high-tension kite is
  expensive and slow, so mean latency is reported as a tension-based
  proxy, not as measured milliseconds.
- Policies SHOULD treat tension as a budget: reel out for coverage only
  while tension stays within budget, and reel in when tension threatens
  a crash (Section 5). The exact budget is an implementation parameter
  and MUST be stated wherever results are reported.

## 3. Reel protocol

Reeling is how a kite trades coverage against tension:

1. **Reel out** — more string: higher altitude, larger coverage radius,
   wider reach from the anchor, but higher tension and higher crash
   probability.
2. **Reel in** — less string: smaller coverage, lower tension, safer,
   but demand at the field's edge goes unserved.
3. Reel changes per tick SHOULD be bounded (string cannot teleport);
   the bound is an implementation parameter.
4. String upkeep is a running cost proportional to string deployed, so
   "always reel fully out" is never free even when it does not crash.

There is no message format for reel commands; "protocol" here means the
rules above, exercised inside one simulation process.

## 4. Policies and baselines

Comparisons MUST run all policies on identical seeded demand:

- **`kite`** — adaptive: drift toward the demand centroid within tether
  reach, reel according to the tension budget, tail fitted.
- **`kite_no_tail`** — ablation: identical to `kite` with the tail
  removed, isolating what the tail actually buys.
- **`fixed`** — baseline: the same number of nodes, placed at the
  initial hotspots, never moving, never crashing. Fixed nodes pay no
  relaunch or tail cost.

`fixed` is deliberately strong in `stable` and `calm` worlds. Any
report that omits the fixed baseline, or that compares policies on
different seeds, MUST NOT be presented as a result of this protocol.

## 5. Gusts and crashes

- A **gust** is a sudden, temporary increase in wind strength (a demand
  spike arriving faster than placement can adapt).
- Crash probability per tick rises with tension and with gust strength.
  A kite reeled far out in a gust is the canonical crash.
- A crashed kite serves no demand. It recovers after a stated downtime
  and pays a **relaunch cost**; both are implementation parameters that
  MUST be reported alongside results.
- Fixed nodes never crash. That asymmetry is intentional: it prices the
  risk adaptivity carries.

## 6. Tail stabilisation

- Fitting a tail reduces crash probability and unwanted drift.
- The tail costs: an ongoing per-tick cost, and it MAY reduce agility
  (slower drift toward new demand) if the implementation models drag.
  Whichever costs are modelled MUST be stated.
- The `kite_no_tail` ablation exists so the tail's benefit is measured,
  not asserted. If the tail does not pay for itself in `gusty`, that
  loss MUST be reported as-is.

## 7. Abuse cases

The simulation does not implement defences; this section records how
the modelled system could be abused if it were real, so the model's
blind spots are explicit.

### 7.1 Demand spoofing (pulling kites)

An attacker who can fabricate demand signals can pull kites toward a
fake hotspot, within tether reach, starving real demand elsewhere and
raising tension (and crash risk) on the way. Mitigations a real system
would need — authenticated demand signals, per-source demand caps,
rate-limited drift — are out of scope here; the simulation trusts its
demand field completely.

### 7.2 String cutting

An attacker who can sever a tether (kill the anchor link, revoke the
node's credentials, cut its backhaul) removes the kite entirely: not a
crash with downtime, but a loss until a new anchor/string is
provisioned. The model has no string-cutting event; `fixed` nodes,
having no string, are immune by construction, which flatters kites in
any threat model where cutting is cheap.

### 7.3 Gust denial-of-service

An attacker who can inject artificial gusts (traffic spikes timed to
arrive when kites are reeled out) can force crashes and relaunch costs
at will — a denial-of-service amplifier, since the victim pays downtime
plus relaunch for each induced crash. Defences (gust smoothing,
conservative tension budgets, crash-rate circuit breakers that reel in
pre-emptively) trade away exactly the adaptivity the protocol exists
to provide. Not modelled; noted so nobody mistakes gust robustness in
`gusty` for DoS resistance.

## 8. Measurement rules

- The benchmark (`bench/bench.py`) MUST run every scenario over at
  least five distinct seeds and record per-policy metrics: coverage,
  mean latency proxy (tension-based), crashes, and cost (relaunch +
  tail + string upkeep).
- Raw per-seed results MUST be preserved in `bench/results.json`
  alongside any aggregates; aggregates alone are not evidence.
- If the core simulation is absent, the benchmark MUST refuse (exit 2)
  and MUST NOT write a fabricated `results.json`. Numbers in this
  repository come from running the core, or they do not exist.
- Reports MUST include scenarios where kites lose (expected: `calm`,
  and plausibly `stable` against the fixed baseline) with the same
  prominence as wins.
- Determinism is part of measurement: re-running the benchmark with the
  same seeds and ticks MUST reproduce identical numbers.

## 9. Honest limits

- **Simulation only.** No real edge node, radio, or network is involved.
  Tension is a metaphor for a bandwidth/latency budget, not a measured
  quantity; the latency proxy must never be quoted as milliseconds.
- The demand field is synthetic and trusted (Section 7.1); real demand
  is adversarial, seasonal, and badly measured.
- Crash, downtime, relaunch, tail, and upkeep parameters are chosen,
  not fitted to any real deployment. Conclusions are of the form "in
  this model, under these parameters", never "tethered placement is
  better".
- The browser demo mirrors these rules qualitatively; benchmark
  numbers from the Python core are authoritative where they differ.
- Two dimensions, one anchor per kite, no interference between kites,
  no anchor placement optimisation: each simplification is a place the
  model can mislead, and results should be read with that in mind.

## 10. Security considerations

There is no deployed system to secure. The relevant risks are
epistemic: fabricated benchmark files (prohibited by Section 8),
cherry-picked seeds or scenarios (prohibited by Sections 4 and 8), and
readers mistaking this document for an IETF standard (addressed by the
notice at the top). Section 7 lists the abuse cases a real descendant
of this model would have to answer before deployment.

## 11. References

- `CONTRACT.md` in this repository — the binding build contract this
  specification was written against.
- `bench/bench.py` — the measurement harness implementing Section 8.
- `kite/sim.py` — the core simulation (Slice A), when merged.
