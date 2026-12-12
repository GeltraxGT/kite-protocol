#!/usr/bin/env python3
"""Benchmark harness for Kite Protocol (simulation only).

Runs the core simulation (`kite.sim.run_scenario`) over every scenario
and at least five seeds, writes raw per-seed results plus per-policy
aggregates to ``bench/results.json``.

Exit codes:
    0  benchmark ran and results were written
    2  core simulation absent -- refused, no results file written
    1  any other error (bad arguments, core raised, unwritable output)

Numbers are never fabricated: if the core cannot be imported, this
script refuses rather than inventing a results file.
"""

import argparse
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENARIOS = ("stable", "shifting", "gusty", "calm")
DEFAULT_SEEDS = (1, 2, 3, 4, 5)
DEFAULT_TICKS = 200
DEFAULT_OUT = ROOT / "bench" / "results.json"

# Metric names the core may use, mapped to canonical aggregate names.
METRIC_ALIASES = {
    "coverage": ("coverage", "mean_coverage", "coverage_fraction"),
    "latency": ("latency", "mean_latency", "latency_proxy",
                "mean_latency_proxy"),
    "crashes": ("crashes", "crash_count", "total_crashes"),
    "cost": ("cost", "total_cost", "mean_cost"),
}


class CoreAbsent(Exception):
    """Raised when kite.sim cannot be imported."""


def _load_core():
    """Return kite.sim.run_scenario or raise CoreAbsent."""
    try:
        from kite.sim import run_scenario
    except ImportError as exc:
        raise CoreAbsent(
            "core simulation absent (kite.sim not importable: %s); "
            "refusing to fabricate benchmark results" % exc
        ) from exc
    return run_scenario


def _policy_metrics(result):
    """Extract {policy: metrics-dict} from a run_scenario result.

    Tolerates the result being the policy mapping itself, or wrapping it
    under a 'policies'/'results'/'metrics' key. Non-dict values (e.g. a
    scenario name echo) are ignored.
    """
    if not isinstance(result, dict):
        return {}
    for key in ("policies", "results", "metrics"):
        inner = result.get(key)
        if isinstance(inner, dict) and inner:
            return {k: v for k, v in inner.items() if isinstance(v, dict)}
    return {k: v for k, v in result.items() if isinstance(v, dict)}


def _aggregate(runs):
    """Mean of each canonical metric per policy across runs."""
    per_policy = {}
    for run in runs:
        for policy, metrics in _policy_metrics(run["result"]).items():
            bucket = per_policy.setdefault(policy, {m: [] for m in METRIC_ALIASES})
            for canonical, aliases in METRIC_ALIASES.items():
                for alias in aliases:
                    value = metrics.get(alias)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        bucket[canonical].append(value)
                        break
    return {
        policy: {
            metric: (statistics.fmean(values) if values else None)
            for metric, values in bucket.items()
        }
        for policy, bucket in sorted(per_policy.items())
    }


def run_bench(seeds=DEFAULT_SEEDS, ticks=DEFAULT_TICKS, out=DEFAULT_OUT,
              run_scenario=None):
    """Run all scenarios x seeds, write results JSON, return the payload.

    Raises CoreAbsent (writing nothing) if the core is unavailable.
    """
    seeds = list(seeds)
    if len(seeds) < 5:
        raise ValueError("benchmark requires at least 5 seeds, got %d" % len(seeds))
    if run_scenario is None:
        run_scenario = _load_core()

    scenarios = {}
    for name in SCENARIOS:
        runs = []
        for seed in seeds:
            result = run_scenario(name, seed=seed, ticks=ticks)
            runs.append({"seed": seed, "result": result})
        scenarios[name] = {"runs": runs, "aggregate": _aggregate(runs)}

    payload = {
        "simulation": True,
        "note": "Seeded simulation results from kite.sim.run_scenario; "
                "latency is a tension-based proxy, not milliseconds.",
        "ticks": ticks,
        "seeds": seeds,
        "scenarios": scenarios,
    }
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    return payload


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Exit 2 is reserved for "core absent"; bad usage is exit 1.
        self.print_usage(sys.stderr)
        self.exit(1, "%s: error: %s\n" % (self.prog, message))


def main(argv=None):
    parser = _Parser(description="Run the Kite Protocol benchmark (simulation).")
    parser.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_SEEDS),
                        help="seeds to run (at least 5; default 1 2 3 4 5)")
    parser.add_argument("--ticks", type=int, default=DEFAULT_TICKS,
                        help="ticks per run (default %(default)s)")
    parser.add_argument("--out", default=str(DEFAULT_OUT),
                        help="results JSON path (default bench/results.json)")
    args = parser.parse_args(argv)
    try:
        payload = run_bench(seeds=args.seeds, ticks=args.ticks, out=args.out)
    except CoreAbsent as exc:
        print("bench: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:  # core raised, bad seeds, unwritable out, ...
        print("bench: error: %s" % exc, file=sys.stderr)
        return 1
    for name in SCENARIOS:
        agg = payload["scenarios"][name]["aggregate"]
        parts = []
        for policy in sorted(agg):
            cov = agg[policy]["coverage"]
            parts.append("%s coverage=%s" % (
                policy, "n/a" if cov is None else "%.3f" % cov))
        print("%-9s %s" % (name, "  ".join(parts)))
    print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
