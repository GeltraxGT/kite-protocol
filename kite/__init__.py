"""Kite Protocol: tethered edge compute (simulation only).

Kites (edge nodes) fly on wind (demand drift); string tension is the
bandwidth/latency budget; reeling trades coverage against tension; gusts
crash kites; tails stabilise at a cost. Research toy -- nothing here
measures a real system. Python standard library only.
"""

from .core import (
    ANCHORS,
    COVERAGE_MAX,
    FIELD_SIZE,
    SCENARIOS,
    STRING_MAX,
    STRING_MIN,
    TENSION_MAX,
    FixedNode,
    Kite,
    Scenario,
    lift_factor,
)
from .sim import POLICIES, run_scenario

__all__ = [
    "ANCHORS",
    "COVERAGE_MAX",
    "FIELD_SIZE",
    "POLICIES",
    "SCENARIOS",
    "STRING_MAX",
    "STRING_MIN",
    "TENSION_MAX",
    "FixedNode",
    "Kite",
    "Scenario",
    "lift_factor",
    "run_scenario",
]
