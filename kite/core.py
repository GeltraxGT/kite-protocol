"""Kite Protocol core model.

SIMULATION ONLY. This is a research toy modelling tethered edge compute:
kites (edge nodes) fly on wind (demand drift), string tension is the
bandwidth/latency budget, reeling in/out trades coverage against tension,
gusts crash kites, and tails stabilise at a cost. Nothing here measures a
real network, a real kite, or real hardware.

Python standard library only. All randomness is seeded by the caller
(see ``kite.sim``) so runs are deterministic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# --- Field geometry -------------------------------------------------------
FIELD_SIZE = 100.0  # square field, coordinates in [0, FIELD_SIZE]

# --- String / tether bounds ----------------------------------------------
STRING_MIN = 10.0
STRING_MAX = 60.0
STRING_INITIAL = 30.0
REEL_STEP_MAX = 2.0  # max string change per tick
# Horizontal reach from the anchor is a fraction of string length: the rest
# of the string is spent on altitude, which is what buys coverage radius.
REACH_FRACTION = 0.8

# --- Tension / latency ----------------------------------------------------
# tension = TENSION_BASE + TENSION_PER_STRING * string
#           + TENSION_PER_WIND * wind_speed + TENSION_PER_GUST * gust
# Bounded by construction: string <= STRING_MAX, scenario wind/gust are
# bounded, so tension <= TENSION_MAX for every scenario in SCENARIOS.
TENSION_BASE = 0.20
TENSION_PER_STRING = 0.015
TENSION_PER_WIND = 1.20
TENSION_PER_GUST = 0.80
TENSION_BUDGET = 1.10  # adaptive policy reels in above this
TENSION_MAX = (
    TENSION_BASE
    + TENSION_PER_STRING * STRING_MAX
    + TENSION_PER_WIND * 0.40
    + TENSION_PER_GUST * 1.60
)

# Latency proxy (arbitrary "ms-like" units, simulation only): served demand
# pays a tension-based latency; unserved demand pays a fixed penalty so a
# policy cannot win on latency by serving almost nothing.
LATENCY_BASE = 6.0
LATENCY_PER_TENSION = 14.0
LATENCY_UNSERVED = 80.0
FIXED_LATENCY = 18.0

# --- Coverage -------------------------------------------------------------
COVERAGE_BASE = 6.0
COVERAGE_PER_STRING = 0.35
COVERAGE_MAX = COVERAGE_BASE + COVERAGE_PER_STRING * STRING_MAX
FIXED_COVERAGE_RADIUS = 16.0  # comparable to a mid-length string

# Wind below LIFT_WIND_FULL gives partial lift: coverage radius and
# mobility shrink, and the kite sags toward its anchor. This is how the
# calm scenario hurts kites -- handled explicitly, not ignored.
LIFT_WIND_FULL = 0.20
LIFT_MIN = 0.30

# --- Crashes / recovery / costs ------------------------------------------
CRASH_BASE = 0.001
CRASH_PER_TENSION_SQ = 0.08  # on max(0, tension - 1) ** 2
CRASH_PER_GUST = 0.030
TAIL_CRASH_FACTOR = 0.35  # tail multiplies crash probability
TAIL_DRIFT_FACTOR = 0.40  # tail multiplies unwanted wind push
TAIL_MOBILITY_FACTOR = 0.85  # ... at a small mobility cost
RECOVERY_TICKS = 12  # downtime after a crash before relaunch
RELAUNCH_COST = 5.0
TAIL_COST_PER_TICK = 0.02
STRING_UPKEEP_PER_TICK = 0.001  # per unit of string length
FIXED_UPKEEP_PER_TICK = 0.04  # per fixed node

KITE_COUNT = 4
DEMAND_POINTS_PER_HOTSPOT = 40
HOTSPOT_SPREAD = 6.0  # gaussian sigma of demand points around a centre

# Ground anchors, one per field quadrant.
ANCHORS = ((25.0, 25.0), (75.0, 25.0), (25.0, 75.0), (75.0, 75.0))


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def distance(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


@dataclass(frozen=True)
class Scenario:
    """Wind/demand regime. ``wind_speed`` is demand drift per tick."""

    name: str
    wind_speed: float
    wind_angle: float  # radians; direction hotspots drift
    angle_drift: float  # radians per tick the wind direction rotates
    gust_probability: float  # per tick, field-wide
    gust_max: float  # gust magnitude is uniform in [0.4, gust_max]
    hotspot_jitter: float  # per-tick random walk sigma of centres
    description: str

    @property
    def wind_vector(self) -> tuple[float, float]:
        return (
            self.wind_speed * math.cos(self.wind_angle),
            self.wind_speed * math.sin(self.wind_angle),
        )


SCENARIOS: dict[str, Scenario] = {
    "stable": Scenario(
        name="stable",
        wind_speed=0.22,
        wind_angle=0.6,
        # Wind veers steadily, so demand wanders in a small circle around
        # its home instead of marching away: lift without net drift.
        angle_drift=0.035,
        gust_probability=0.02,
        gust_max=0.5,
        hotspot_jitter=0.03,
        description="Steady lift, wind veers so demand wanders near home; fixed nodes are hard to beat.",
    ),
    "shifting": Scenario(
        name="shifting",
        wind_speed=0.38,
        wind_angle=0.6,
        angle_drift=0.004,
        gust_probability=0.04,
        gust_max=0.7,
        hotspot_jitter=0.08,
        description="Demand hotspots drift steadily with the wind; fixed nodes are left behind.",
    ),
    "gusty": Scenario(
        name="gusty",
        wind_speed=0.28,
        wind_angle=0.6,
        angle_drift=0.002,
        gust_probability=0.20,
        gust_max=1.6,
        hotspot_jitter=0.10,
        description="Frequent strong gusts: tension spikes and kites crash; tails earn their keep.",
    ),
    "calm": Scenario(
        name="calm",
        wind_speed=0.02,
        wind_angle=0.6,
        angle_drift=0.0,
        gust_probability=0.0,
        gust_max=0.0,
        hotspot_jitter=0.03,
        description="Almost no wind: kites lose lift, coverage shrinks, they sag to their anchors.",
    ),
}


def lift_factor(wind_speed: float) -> float:
    """Fraction of full lift available at a wind speed, in [LIFT_MIN, 1]."""
    return clamp(wind_speed / LIFT_WIND_FULL, LIFT_MIN, 1.0)


@dataclass
class Kite:
    """One tethered edge node.

    ``anchor`` is the ground station; ``position`` must stay within
    ``REACH_FRACTION * string_length`` of it. ``tail`` stabilises the kite
    (lower crash probability and wind drift) at a per-tick cost and a
    small mobility penalty.
    """

    anchor: tuple[float, float]
    position: tuple[float, float]
    string_length: float = STRING_INITIAL
    tail: bool = True
    downtime: int = 0  # ticks remaining crashed; 0 means flying
    crashes: int = 0

    def __post_init__(self) -> None:
        self.string_length = clamp(self.string_length, STRING_MIN, STRING_MAX)
        self.position = self._clamp_to_tether(self.position)

    # -- derived quantities ------------------------------------------------
    @property
    def flying(self) -> bool:
        return self.downtime <= 0

    @property
    def reach(self) -> float:
        return REACH_FRACTION * self.string_length

    def tension(self, wind_speed: float, gust: float = 0.0) -> float:
        return (
            TENSION_BASE
            + TENSION_PER_STRING * self.string_length
            + TENSION_PER_WIND * wind_speed
            + TENSION_PER_GUST * gust
        )

    def coverage_radius(self, wind_speed: float) -> float:
        if not self.flying:
            return 0.0
        radius = COVERAGE_BASE + COVERAGE_PER_STRING * self.string_length
        return radius * lift_factor(wind_speed)

    def crash_probability(self, wind_speed: float, gust: float = 0.0) -> float:
        """Per-tick crash probability; rises with tension and gusts."""
        if not self.flying:
            return 0.0
        excess = max(0.0, self.tension(wind_speed, gust) - 1.0)
        prob = CRASH_BASE + CRASH_PER_TENSION_SQ * excess * excess
        prob += CRASH_PER_GUST * gust
        if self.tail:
            prob *= TAIL_CRASH_FACTOR
        return clamp(prob, 0.0, 1.0)

    def latency_proxy(self, wind_speed: float, gust: float = 0.0) -> float:
        return LATENCY_BASE + LATENCY_PER_TENSION * self.tension(wind_speed, gust)

    # -- actions -----------------------------------------------------------
    def reel(self, delta: float) -> float:
        """Reel string in/out, bounded by step and [STRING_MIN, STRING_MAX]."""
        delta = clamp(delta, -REEL_STEP_MAX, REEL_STEP_MAX)
        self.string_length = clamp(
            self.string_length + delta, STRING_MIN, STRING_MAX
        )
        self.position = self._clamp_to_tether(self.position)
        return self.string_length

    def move_toward(
        self, target: tuple[float, float], max_step: float
    ) -> tuple[float, float]:
        x, y = self.position
        dx, dy = target[0] - x, target[1] - y
        dist = math.hypot(dx, dy)
        if dist > 1e-9 and max_step > 0:
            step = min(max_step, dist)
            x += dx / dist * step
            y += dy / dist * step
        self.position = self._clamp_to_tether((x, y))
        return self.position

    def apply_wind_push(
        self, wind: tuple[float, float], gust: float = 0.0
    ) -> tuple[float, float]:
        """Unwanted drift downwind; a tail damps it."""
        factor = TAIL_DRIFT_FACTOR if self.tail else 1.0
        scale = factor * (0.7 + gust)
        x = self.position[0] + wind[0] * scale
        y = self.position[1] + wind[1] * scale
        self.position = self._clamp_to_tether((x, y))
        return self.position

    def sag_toward_anchor(self, wind_speed: float) -> tuple[float, float]:
        """In low wind the kite loses lift and sags toward its anchor."""
        lift = lift_factor(wind_speed)
        if lift >= 1.0:
            return self.position
        pull = (1.0 - lift) * 0.25
        x = self.position[0] + (self.anchor[0] - self.position[0]) * pull
        y = self.position[1] + (self.anchor[1] - self.position[1]) * pull
        self.position = self._clamp_to_tether((x, y))
        return self.position

    def crash(self) -> None:
        self.crashes += 1
        self.downtime = RECOVERY_TICKS

    def tick_recovery(self, relaunch_target: tuple[float, float]) -> bool:
        """Advance crash downtime. Returns True on the relaunch tick."""
        if self.downtime <= 0:
            return False
        self.downtime -= 1
        if self.downtime > 0:
            return False
        # Relaunch: fresh string, part-way from anchor toward the demand.
        self.string_length = 25.0
        self.position = self._clamp_to_tether(relaunch_target)
        return True

    def _clamp_to_tether(
        self, pos: tuple[float, float]
    ) -> tuple[float, float]:
        x = clamp(pos[0], 0.0, FIELD_SIZE)
        y = clamp(pos[1], 0.0, FIELD_SIZE)
        dx, dy = x - self.anchor[0], y - self.anchor[1]
        dist = math.hypot(dx, dy)
        if dist > self.reach and dist > 1e-9:
            scale = self.reach / dist
            x = self.anchor[0] + dx * scale
            y = self.anchor[1] + dy * scale
        return (x, y)


@dataclass
class FixedNode:
    """A fixed edge node: placed once, never moves, never crashes."""

    position: tuple[float, float]
    coverage_radius: float = FIXED_COVERAGE_RADIUS
    crashes: int = field(default=0, init=False)

    @property
    def flying(self) -> bool:
        return True

    def latency_proxy(self) -> float:
        return FIXED_LATENCY
