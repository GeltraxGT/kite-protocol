# Kite Protocol

Tethered edge compute: kites (edge nodes) fly on wind (demand), string
tension is the bandwidth/latency budget, reel in/out trades coverage against
tension, gusts crash kites, tails stabilise at a cost.

**Live demo:** https://geltraxgt.github.io/kite-protocol/ ·
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not IETF)

![Demo](docs/screenshots/demo.png)
![Kites in wind, gust](docs/screenshots/kites.gif)

Simulation/research example, labelled everywhere. Python stdlib only.

## Model

Demand hotspots drift with the wind. Each kite is tethered to an anchor:
reach is clamped by string length, coverage radius grows with string and
lift, tension rises with string, wind and gusts. Crash probability rises
with tension squared and gusts; a tail cuts crash risk and drift at a
running cost; crashed kites relaunch after downtime. Policies replay the
identical seeded demand trajectory: `kite` (adaptive, tailed),
`kite_no_tail` (ablation), `fixed` (same count at initial hotspots, never
moves, never crashes). Calm is explicit: lift floors, coverage shrinks,
kites sag to their anchors.

## Benchmark (real run, `bench/results.json`, 5 seeds x 200 ticks)

Coverage / crashes / cost, means:

| scenario | kite | kite, no tail | fixed |
|---|---:|---:|---:|
| stable | **0.940** / 0.4 / 38.8 | 0.931 / 1.0 / 25.7 | 0.832 / 0 / 32.0 |
| shifting | **0.701** / 0.8 / 41.9 | 0.685 / 2.4 / 33.6 | 0.263 / 0 / 32.0 |
| gusty | **0.828** / 5.2 / 63.7 | 0.751 / 11.0 / 72.9 | 0.310 / 0 / 32.0 |
| calm | 0.119 / 0.4 / 35.8 | 0.124 / 0.8 / 21.8 | **0.963 / 0 / 32.0** |

Honest reading: kites win while demand moves — shifting coverage 0.701 vs
fixed 0.263 — and tails earn their keep in gusts (crashes 5.2 vs 11.0,
coverage 0.828 vs 0.751, cheaper overall despite tail upkeep). But **calm
is catastrophic**: with no wind there is no lift, coverage collapses to
0.119 while fixed towers sit at 0.963. A kite fleet is a bet that demand
keeps moving; in stable conditions it also costs more than fixed (38.8 vs
32.0) for coverage fixed mostly had. Latency here is a tension-based proxy,
not milliseconds.

## Run

```sh
./bin/kite demo    # one scenario, per-policy metrics
./bin/kite bench   # 4 scenarios x 5 seeds -> bench/results.json
python3 -m unittest discover -s tests
```

Exit codes: 0 success, 2 core absent (bench refuses, writes nothing),
1 usage/other error.

## Honest limits

Toy 2-D field, invented wind/gust/lift constants, scalar demand, no real
radio/backhaul/energy model; anchors are given, not chosen; demand spoofing
could pull kites off real users (SPEC discusses, unsolved); demo mirrors
core rules qualitatively — bench numbers are authoritative. Real edge
placement already adapts (anycast, autoscaling, CDN steering); this models
the tether trade-off, it does not invent mobility.

## Future work

Anchor placement optimisation, hybrid kite+fixed fleets for calm insurance,
demand-spoofing defences, energy-aware reeling, second implementation
against SPEC.

MIT. Crazy slate 7.
