"""Slice A tests: deterministic simulation, bounds, crash/recovery.

Simulation only -- these tests check the toy model's internal rules, not
any real system.
"""

import math
import unittest

from kite import SCENARIOS, FixedNode, Kite, run_scenario
from kite.core import (
    COVERAGE_MAX,
    FIELD_SIZE,
    REACH_FRACTION,
    RECOVERY_TICKS,
    STRING_MAX,
    STRING_MIN,
    TENSION_MAX,
    lift_factor,
)


class DeterminismTest(unittest.TestCase):
    def test_same_seed_identical_result(self):
        first = run_scenario("gusty", seed=11, ticks=80)
        second = run_scenario("gusty", seed=11, ticks=80)
        self.assertEqual(first, second)

    def test_different_seed_differs(self):
        first = run_scenario("shifting", seed=11, ticks=80)
        second = run_scenario("shifting", seed=12, ticks=80)
        self.assertNotEqual(first, second)

    def test_result_shape_and_simulation_label(self):
        result = run_scenario("stable", seed=7, ticks=30)
        self.assertTrue(result["simulation"])
        self.assertEqual(result["label"], "simulation")
        self.assertEqual(
            set(result["policies"]), {"kite", "kite_no_tail", "fixed"}
        )
        for metrics in result["policies"].values():
            self.assertGreaterEqual(metrics["coverage"], 0.0)
            self.assertLessEqual(metrics["coverage"], 1.0)
            self.assertGreater(metrics["mean_latency_proxy"], 0.0)
            self.assertGreaterEqual(metrics["crashes"], 0)
            self.assertGreaterEqual(metrics["cost"], 0.0)
            self.assertEqual(len(metrics["final_positions"]), 4)
            breakdown = metrics["cost_breakdown"]
            self.assertAlmostEqual(
                metrics["cost"],
                breakdown["relaunch"] + breakdown["tail"] + breakdown["upkeep"],
                places=5,
            )

    def test_all_scenarios_run(self):
        self.assertEqual(
            set(SCENARIOS), {"stable", "shifting", "gusty", "calm"}
        )
        for name in SCENARIOS:
            result = run_scenario(name, seed=3, ticks=25)
            self.assertEqual(result["scenario"], name)

    def test_unknown_scenario_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_scenario("hurricane", seed=1, ticks=10)

    def test_non_positive_ticks_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_scenario("stable", seed=1, ticks=0)


class BoundsTest(unittest.TestCase):
    def test_reel_is_bounded(self):
        kite = Kite(anchor=(50.0, 50.0), position=(50.0, 50.0))
        for _ in range(100):
            kite.reel(10.0)  # step-clamped, then length-clamped
        self.assertEqual(kite.string_length, STRING_MAX)
        for _ in range(100):
            kite.reel(-10.0)
        self.assertEqual(kite.string_length, STRING_MIN)

    def test_string_clamped_on_construction(self):
        kite = Kite(
            anchor=(50.0, 50.0), position=(50.0, 50.0), string_length=999.0
        )
        self.assertEqual(kite.string_length, STRING_MAX)

    def test_position_stays_within_tether_and_field(self):
        kite = Kite(anchor=(25.0, 25.0), position=(99.0, 99.0))
        kite.move_toward((100.0, 100.0), 50.0)
        kite.apply_wind_push((1.0, 1.0), gust=1.6)
        x, y = kite.position
        self.assertTrue(0.0 <= x <= FIELD_SIZE)
        self.assertTrue(0.0 <= y <= FIELD_SIZE)
        dist = math.hypot(x - 25.0, y - 25.0)
        self.assertLessEqual(dist, REACH_FRACTION * kite.string_length + 1e-9)

    def test_tension_and_coverage_bounds(self):
        kite = Kite(
            anchor=(50.0, 50.0),
            position=(50.0, 50.0),
            string_length=STRING_MAX,
        )
        self.assertLessEqual(kite.tension(0.40, gust=1.60), TENSION_MAX + 1e-9)
        self.assertLessEqual(kite.coverage_radius(0.40), COVERAGE_MAX + 1e-9)
        # Longer string: more coverage, more tension (the core trade-off).
        short = Kite(
            anchor=(50.0, 50.0),
            position=(50.0, 50.0),
            string_length=STRING_MIN,
        )
        self.assertGreater(kite.coverage_radius(0.3), short.coverage_radius(0.3))
        self.assertGreater(kite.tension(0.3), short.tension(0.3))

    def test_crash_probability_rises_with_tension_and_gusts(self):
        calm_kite = Kite(
            anchor=(50.0, 50.0),
            position=(50.0, 50.0),
            string_length=STRING_MIN,
            tail=False,
        )
        strained = Kite(
            anchor=(50.0, 50.0),
            position=(50.0, 50.0),
            string_length=STRING_MAX,
            tail=False,
        )
        self.assertGreater(
            strained.crash_probability(0.3), calm_kite.crash_probability(0.3)
        )
        self.assertGreater(
            strained.crash_probability(0.3, gust=1.5),
            strained.crash_probability(0.3, gust=0.0),
        )
        for prob in (
            calm_kite.crash_probability(0.0),
            strained.crash_probability(0.4, gust=1.6),
        ):
            self.assertTrue(0.0 <= prob <= 1.0)

    def test_tail_reduces_crash_probability_at_a_cost(self):
        tailed = Kite(anchor=(50.0, 50.0), position=(50.0, 50.0), tail=True)
        bare = Kite(anchor=(50.0, 50.0), position=(50.0, 50.0), tail=False)
        self.assertLess(
            tailed.crash_probability(0.3, gust=1.0),
            bare.crash_probability(0.3, gust=1.0),
        )
        result = run_scenario("stable", seed=7, ticks=40)
        self.assertGreater(
            result["policies"]["kite"]["cost_breakdown"]["tail"], 0.0
        )
        self.assertEqual(
            result["policies"]["kite_no_tail"]["cost_breakdown"]["tail"], 0.0
        )


class CrashRecoveryTest(unittest.TestCase):
    def test_crash_downtime_then_relaunch(self):
        kite = Kite(anchor=(25.0, 25.0), position=(30.0, 30.0))
        kite.crash()
        self.assertFalse(kite.flying)
        self.assertEqual(kite.crashes, 1)
        self.assertEqual(kite.coverage_radius(0.3), 0.0)
        self.assertEqual(kite.crash_probability(0.3, gust=1.5), 0.0)
        relaunched = False
        for tick in range(RECOVERY_TICKS):
            relaunched = kite.tick_recovery((40.0, 40.0))
            if tick < RECOVERY_TICKS - 1:
                self.assertFalse(relaunched)
                self.assertFalse(kite.flying)
        self.assertTrue(relaunched)
        self.assertTrue(kite.flying)
        self.assertGreater(kite.coverage_radius(0.3), 0.0)

    def test_gusty_crashes_and_recovers_with_cost(self):
        result = run_scenario("gusty", seed=7, ticks=200)
        kite = result["policies"]["kite"]
        self.assertGreater(kite["crashes"], 0)
        self.assertGreater(kite["downtime_ticks"], 0)
        self.assertGreater(kite["cost_breakdown"]["relaunch"], 0.0)

    def test_tail_ablation_crashes_at_least_as_much_in_gusts(self):
        # Same seeded demand and same crash-draw stream; only the tail
        # differs, so across seeds the ablation must not crash less overall.
        tailed = bare = 0
        for seed in (7, 1, 42, 3):
            result = run_scenario("gusty", seed=seed, ticks=150)
            tailed += result["policies"]["kite"]["crashes"]
            bare += result["policies"]["kite_no_tail"]["crashes"]
        self.assertGreaterEqual(bare, tailed)


class FixedPolicyTest(unittest.TestCase):
    def test_fixed_never_moves_or_crashes(self):
        node = FixedNode(position=(30.0, 40.0))
        self.assertEqual(node.position, (30.0, 40.0))
        self.assertEqual(node.crashes, 0)
        self.assertTrue(node.flying)
        short = run_scenario("shifting", seed=5, ticks=10)
        long = run_scenario("shifting", seed=5, ticks=120)
        self.assertEqual(
            short["policies"]["fixed"]["final_positions"],
            long["policies"]["fixed"]["final_positions"],
        )
        self.assertEqual(long["policies"]["fixed"]["crashes"], 0)
        self.assertEqual(long["policies"]["fixed"]["downtime_ticks"], 0)


class CalmTest(unittest.TestCase):
    def test_calm_hurts_kites_explicitly(self):
        # Low wind -> low lift -> shrunken coverage and sagging kites.
        # Fixed nodes do not care, so calm is an honest kite loss.
        self.assertLess(lift_factor(0.02), lift_factor(0.30))
        kite = Kite(anchor=(25.0, 25.0), position=(40.0, 25.0))
        self.assertLess(kite.coverage_radius(0.02), kite.coverage_radius(0.30))
        before = math.hypot(
            kite.position[0] - 25.0, kite.position[1] - 25.0
        )
        kite.sag_toward_anchor(0.02)
        after = math.hypot(kite.position[0] - 25.0, kite.position[1] - 25.0)
        self.assertLess(after, before)

        result = run_scenario("calm", seed=7, ticks=150)
        self.assertLess(
            result["policies"]["kite"]["coverage"],
            result["policies"]["fixed"]["coverage"],
        )

    def test_shifting_demand_rewards_mobility(self):
        result = run_scenario("shifting", seed=7, ticks=200)
        self.assertGreater(
            result["policies"]["kite"]["coverage"],
            result["policies"]["fixed"]["coverage"],
        )


if __name__ == "__main__":
    unittest.main()
