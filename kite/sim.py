"""Deterministic seeded simulation for Kite Protocol.

SIMULATION ONLY -- a research toy, not a measurement of any real system.

``run_scenario(name, seed=..., ticks=...)`` pre-generates one seeded demand
trajectory (hotspot centres drifting with the wind, demand points around
them, and a gust schedule) and replays the *identical* trajectory under
three policies:

- ``kite``         adaptive kites with tails
- ``kite_no_tail`` ablation: same policy, no tails (cheaper, crashier)
- ``fixed``        same node count, placed at the initial hotspots,
                   never moves, never crashes

Kite crash draws come from a stream seeded independently of the policy
name, so ``kite`` and ``kite_no_tail`` face the same sequence of random
numbers; only their crash probabilities differ.

Result shape::

    {
      "simulation": True,
      "label": "simulation",
      "scenario": name, "seed": seed, "ticks": ticks,
      "policies": {
        "kite": {
          "coverage": float,            # fraction of demand served
          "mean_latency_proxy": float,  # tension-based, unserved penalised
          "crashes": int,
          "cost": float,
          "cost_breakdown": {"relaunch": ..., "tail": ..., "upkeep": ...},
          "mean_tension": float,
          "downtime_ticks": int,
          "final_positions": [[x, y], ...],
        },
        "kite_no_tail": {...}, "fixed": {...},
      },
    }

Same seed -> identical result dict.
"""

from __future__ import annotations

import math
import random

from .core import (
    ANCHORS,
    DEMAND_POINTS_PER_HOTSPOT,
    FIELD_SIZE,
    FIXED_UPKEEP_PER_TICK,
    HOTSPOT_SPREAD,
    KITE_COUNT,
    LATENCY_UNSERVED,
    RECOVERY_TICKS,
    RELAUNCH_COST,
    SCENARIOS,
    STRING_MAX,
    STRING_MIN,
    STRING_UPKEEP_PER_TICK,
    TAIL_COST_PER_TICK,
    TAIL_MOBILITY_FACTOR,
    TENSION_BUDGET,
    FixedNode,
    Kite,
    Scenario,
    clamp,
    distance,
    lift_factor,
)

POLICIES = ("kite", "kite_no_tail", "fixed")
DEFAULT_SEED = 7
DEFAULT_TICKS = 200


class _Frame:
    """One tick of pre-generated demand, shared identically by policies."""

    __slots__ = ("centres", "points", "gust", "wind")

    def __init__(self, centres, points, gust, wind):
        self.centres = centres  # list[(x, y)] hotspot centres
        self.points = points  # list[(x, y)] demand points
        self.gust = gust  # gust magnitude this tick (0 = none)
        self.wind = wind  # (wx, wy) wind vector this tick


def _reflect(value: float) -> float:
    """Reflect a coordinate into [0, FIELD_SIZE] (hotspots bounce)."""
    while value < 0.0 or value > FIELD_SIZE:
        if value < 0.0:
            value = -value
        if value > FIELD_SIZE:
            value = 2.0 * FIELD_SIZE - value
    return value


def _initial_centres(rng: random.Random) -> list[tuple[float, float]]:
    """One hotspot per quadrant, jittered by the seed."""
    centres = []
    for ax, ay in ANCHORS:
        centres.append(
            (
                clamp(ax + rng.uniform(-10.0, 10.0), 5.0, FIELD_SIZE - 5.0),
                clamp(ay + rng.uniform(-10.0, 10.0), 5.0, FIELD_SIZE - 5.0),
            )
        )
    return centres


def _generate_frames(
    scenario: Scenario, seed: int, ticks: int
) -> tuple[list[tuple[float, float]], list[_Frame]]:
    rng = random.Random(seed)
    centres = _initial_centres(rng)
    initial = list(centres)
    frames: list[_Frame] = []
    angle = scenario.wind_angle
    for _ in range(ticks):
        wind = (
            scenario.wind_speed * math.cos(angle),
            scenario.wind_speed * math.sin(angle),
        )
        gust = 0.0
        if scenario.gust_probability > 0 and rng.random() < scenario.gust_probability:
            gust = rng.uniform(0.4, scenario.gust_max)
        points = []
        for cx, cy in centres:
            for _ in range(DEMAND_POINTS_PER_HOTSPOT):
                points.append(
                    (
                        clamp(rng.gauss(cx, HOTSPOT_SPREAD), 0.0, FIELD_SIZE),
                        clamp(rng.gauss(cy, HOTSPOT_SPREAD), 0.0, FIELD_SIZE),
                    )
                )
        frames.append(_Frame(list(centres), points, gust, wind))
        # Demand drifts with the wind (plus jitter) into the next tick.
        centres = [
            (
                _reflect(cx + wind[0] + rng.gauss(0.0, scenario.hotspot_jitter)),
                _reflect(cy + wind[1] + rng.gauss(0.0, scenario.hotspot_jitter)),
            )
            for cx, cy in centres
        ]
        angle += scenario.angle_drift
    return initial, frames


def _serve(
    nodes: list[tuple[tuple[float, float], float, float]],
    points: list[tuple[float, float]],
) -> tuple[float, float]:
    """Coverage fraction and mean latency proxy for one tick.

    ``nodes`` is a list of (position, coverage_radius, latency_proxy) for
    currently-active nodes. Unserved points pay LATENCY_UNSERVED.
    """
    if not points:
        return 0.0, LATENCY_UNSERVED
    served = 0
    latency_total = 0.0
    prepared = [
        (nx, ny, radius * radius, latency)
        for (nx, ny), radius, latency in nodes
        if radius > 0
    ]
    for px, py in points:
        best = None
        for nx, ny, radius_sq, latency in prepared:
            dx, dy = px - nx, py - ny
            if dx * dx + dy * dy <= radius_sq:
                if best is None or latency < best:
                    best = latency
        if best is None:
            latency_total += LATENCY_UNSERVED
        else:
            served += 1
            latency_total += best
    return served / len(points), latency_total / len(points)


def _run_kites(
    initial: list[tuple[float, float]],
    frames: list[_Frame],
    seed: int,
    tail: bool,
) -> dict:
    # Crash draws: seeded independently of policy name so the tail ablation
    # faces the identical random sequence.
    rng = random.Random(seed + 999_983)
    kites = [
        Kite(anchor=ANCHORS[i], position=initial[i], tail=tail)
        for i in range(KITE_COUNT)
    ]
    coverage_total = 0.0
    latency_total = 0.0
    tension_total = 0.0
    tension_samples = 0
    downtime_ticks = 0
    relaunch_cost = 0.0
    tail_cost = 0.0
    upkeep_cost = 0.0

    for frame in frames:
        wind_speed = math.hypot(*frame.wind)
        lift = lift_factor(wind_speed)
        for i, kite in enumerate(kites):
            target = frame.centres[i]
            if not kite.flying:
                downtime_ticks += 1
                if kite.tick_recovery(target):
                    relaunch_cost += RELAUNCH_COST
                continue
            # Reel policy: pay out string for reach/coverage, but reel in
            # when tension exceeds the budget.
            needed = distance(*kite.anchor, *target) / 0.8 + 12.0
            desired = clamp(needed, STRING_MIN, STRING_MAX)
            if kite.tension(wind_speed, frame.gust) > TENSION_BUDGET:
                desired = min(desired, kite.string_length - 4.0)
            kite.reel(clamp(desired - kite.string_length, -2.0, 2.0))
            # Drift toward the assigned demand centroid within the tether.
            mobility = 1.4 * lift
            if kite.tail:
                mobility *= TAIL_MOBILITY_FACTOR
            kite.move_toward(target, mobility)
            kite.apply_wind_push(frame.wind, frame.gust)
            kite.sag_toward_anchor(wind_speed)
            # Crash check against this tick's tension and gust.
            if rng.random() < kite.crash_probability(wind_speed, frame.gust):
                kite.crash()
            tension_total += kite.tension(wind_speed, frame.gust)
            tension_samples += 1
            upkeep_cost += STRING_UPKEEP_PER_TICK * kite.string_length
            if kite.tail:
                tail_cost += TAIL_COST_PER_TICK
        nodes = [
            (
                kite.position,
                kite.coverage_radius(wind_speed),
                kite.latency_proxy(wind_speed, frame.gust),
            )
            for kite in kites
            if kite.flying
        ]
        coverage, latency = _serve(nodes, frame.points)
        coverage_total += coverage
        latency_total += latency

    ticks = len(frames)
    cost = relaunch_cost + tail_cost + upkeep_cost
    return {
        "coverage": round(coverage_total / ticks, 6),
        "mean_latency_proxy": round(latency_total / ticks, 6),
        "crashes": sum(k.crashes for k in kites),
        "cost": round(cost, 6),
        "cost_breakdown": {
            "relaunch": round(relaunch_cost, 6),
            "tail": round(tail_cost, 6),
            "upkeep": round(upkeep_cost, 6),
        },
        "mean_tension": round(tension_total / tension_samples, 6)
        if tension_samples
        else 0.0,
        "downtime_ticks": downtime_ticks,
        "final_positions": [
            [round(k.position[0], 4), round(k.position[1], 4)] for k in kites
        ],
    }


def _run_fixed(
    initial: list[tuple[float, float]], frames: list[_Frame]
) -> dict:
    nodes_fixed = [FixedNode(position=pos) for pos in initial]
    coverage_total = 0.0
    latency_total = 0.0
    for frame in frames:
        nodes = [
            (node.position, node.coverage_radius, node.latency_proxy())
            for node in nodes_fixed
        ]
        coverage, latency = _serve(nodes, frame.points)
        coverage_total += coverage
        latency_total += latency
    ticks = len(frames)
    upkeep = FIXED_UPKEEP_PER_TICK * len(nodes_fixed) * ticks
    return {
        "coverage": round(coverage_total / ticks, 6),
        "mean_latency_proxy": round(latency_total / ticks, 6),
        "crashes": 0,
        "cost": round(upkeep, 6),
        "cost_breakdown": {
            "relaunch": 0.0,
            "tail": 0.0,
            "upkeep": round(upkeep, 6),
        },
        "mean_tension": 0.0,
        "downtime_ticks": 0,
        "final_positions": [
            [round(n.position[0], 4), round(n.position[1], 4)]
            for n in nodes_fixed
        ],
    }


def run_scenario(
    name: str, seed: int = DEFAULT_SEED, ticks: int = DEFAULT_TICKS
) -> dict:
    """Run one scenario under all three policies on identical seeded demand.

    Simulation only. Raises ValueError for an unknown scenario name or a
    non-positive tick count. Same seed -> identical result dict.
    """
    if name not in SCENARIOS:
        raise ValueError(
            f"unknown scenario {name!r}; expected one of {sorted(SCENARIOS)}"
        )
    if ticks <= 0:
        raise ValueError(f"ticks must be positive, got {ticks!r}")
    scenario = SCENARIOS[name]
    initial, frames = _generate_frames(scenario, seed, ticks)
    return {
        "simulation": True,
        "label": "simulation",
        "scenario": name,
        "seed": seed,
        "ticks": ticks,
        "policies": {
            "kite": _run_kites(initial, frames, seed, tail=True),
            "kite_no_tail": _run_kites(initial, frames, seed, tail=False),
            "fixed": _run_fixed(initial, frames),
        },
    }


__all__ = ["POLICIES", "run_scenario", "RECOVERY_TICKS"]
