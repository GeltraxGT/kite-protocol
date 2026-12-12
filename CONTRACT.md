# Kite Protocol — binding contract

Tethered edge compute: kites (edge nodes) fly on wind (demand), string
tension is the bandwidth/latency budget, reel in/out trades coverage against
tension, gusts crash kites, tails stabilise at a cost. Simulation only,
labelled everywhere. Python stdlib only. Identity GeltraxGT
<88043201+GeltraxGT@users.noreply.github.com>. Never Geltrax69, no
backdating, never credentials.

## Slice A — core (clone ~/workspace/kite-protocol-a, branch slice-a-core)
Files: `kite/__init__.py`, `kite/core.py`, `kite/sim.py`, `tests/test_core.py`.
- Deterministic seeded world: demand hotspots on a 2-D field; wind = demand
  drift direction/speed per scenario; scenarios at least `stable`,
  `shifting`, `gusty`, `calm`.
- Kite: anchor point, position, string length (reel in/out bounded),
  tension derived from string length + wind, coverage radius grows with
  altitude/string, crash probability rises with tension and gusts, tail
  option reduces crash/drift at a stated cost, crashed kite recovers after
  downtime (relaunch cost).
- Policies on identical seeded demand: `kite` (adaptive: drift toward
  demand centroid within tether, reel by tension budget, optional tail),
  `kite_no_tail` ablation, `fixed` (same count, placed at initial hotspots,
  never moves, no crashes).
- `run_scenario(name, seed=..., ticks=...) -> dict` with per-policy metrics:
  coverage (fraction demand served), mean latency proxy (tension-based),
  crashes, cost (relaunch + tail + string upkeep), final positions optional.
  Deterministic: same seed -> identical result dict.
- Tests: determinism, bounds (string/tension/coverage), crash/recovery,
  fixed never moves/crashes, calm hurts kites or is handled explicitly,
  unknown scenario raises ValueError.

## Slice B — SPEC/bench/CLI (clone -b, branch slice-b-spec-bench-cli)
Files: `SPEC.md`, `bench/bench.py`, `bin/kite`, `tests/test_bench_cli.py`.
- SPEC.md RFC-style, explicitly not IETF: model, tether/tension budget,
  reel protocol, gust crashes, tail stabilisation, abuse (demand spoofing
  pulling kites, string cutting, gust denial), measurement rules, honest
  limits.
- `bench/bench.py`: runs core over scenarios x >=5 seeds, writes
  `bench/results.json`; refuses (exit 2, no fabricated file) if core absent.
- `bin/kite demo|bench` exit 0/2/1, executable bit set.
- Tests must pass with core absent (skip/refusal paths) and present.

## Slice C — demo (clone -c, branch slice-c-demo)
Files: `index.html` (redirect to web/), `web/index.html`, `web/kite.js`,
`tests/test_demo.py`.
- Self-contained, zero external resources, labelled in-browser simulation
  mirroring core rules qualitatively (bench numbers authoritative).
- Kites on strings over a field, demand hotspots drifting (wind), reel
  control, gust button, tail toggle, fixed-vs-kite toggle, counters in
  words (coverage, crashes, tension), status in words not colour alone,
  loading state, keyboard + reduced-motion support.
- Tests: files exist, no external URLs, required labels/controls present.

## Integration (coordinator)
Merge PRs only after green CI (Python 3.10 + 3.12). Then integration PR:
real `bench/results.json`, README with honest losses, screenshots/GIF via
headless Chromium (unique port) + ffmpeg, exec-bit fix if API push drops
it. Verify fresh clone tests, CI green on final main, Pages 200 by curl.
