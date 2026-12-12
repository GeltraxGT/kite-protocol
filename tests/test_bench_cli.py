import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_bench():
    spec = importlib.util.spec_from_file_location(
        "kite_bench", ROOT / "bench" / "bench.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def core_present():
    return importlib.util.find_spec("kite.sim") is not None \
        if importlib.util.find_spec("kite") is not None else False


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "bin" / "kite"), *args],
        capture_output=True, text=True, cwd=ROOT, timeout=120)


def fake_run_scenario(name, seed=1, ticks=200):
    if name not in ("stable", "shifting", "gusty", "calm"):
        raise ValueError("unknown scenario %r" % name)
    return {
        "kite": {"coverage": 0.8, "mean_latency_proxy": 1.5,
                 "crashes": seed, "cost": 10.0},
        "kite_no_tail": {"coverage": 0.7, "mean_latency_proxy": 1.4,
                         "crashes": seed + 2, "cost": 8.0},
        "fixed": {"coverage": 0.6, "mean_latency_proxy": 1.0,
                  "crashes": 0, "cost": 5.0},
    }


class SpecTest(unittest.TestCase):
    def test_spec_exists_and_is_honest(self):
        text = (ROOT / "SPEC.md").read_text(encoding="utf-8")
        for needle in ("not an IETF", "tension", "reel", "gust", "tail",
                       "spoofing", "string cutting", "denial",
                       "Measurement", "Honest limits", "simulation"):
            self.assertIn(needle.lower(), text.lower(), needle)


class BenchLogicTest(unittest.TestCase):
    def test_bench_with_fake_core_writes_all_scenarios_and_seeds(self):
        bench = load_bench()
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "results.json"
            payload = bench.run_bench(out=out, run_scenario=fake_run_scenario)
            self.assertTrue(out.is_file())
            on_disk = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(on_disk, payload)
            self.assertEqual(sorted(payload["scenarios"]),
                             ["calm", "gusty", "shifting", "stable"])
            self.assertGreaterEqual(len(payload["seeds"]), 5)
            for scenario in payload["scenarios"].values():
                self.assertEqual(len(scenario["runs"]), len(payload["seeds"]))
                agg = scenario["aggregate"]
                self.assertAlmostEqual(agg["kite"]["coverage"], 0.8)
                self.assertAlmostEqual(agg["fixed"]["crashes"], 0.0)
                self.assertIsNotNone(agg["kite"]["latency"])
                self.assertIsNotNone(agg["kite"]["cost"])

    def test_bench_requires_at_least_five_seeds(self):
        bench = load_bench()
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "results.json"
            with self.assertRaises(ValueError):
                bench.run_bench(seeds=[1, 2], out=out,
                                run_scenario=fake_run_scenario)
            self.assertFalse(out.exists())

    def test_bench_refuses_without_core_and_writes_nothing(self):
        bench = load_bench()
        original = bench._load_core

        def absent():
            raise bench.CoreAbsent("core absent (test)")

        bench._load_core = absent
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = pathlib.Path(tmp) / "results.json"
                with self.assertRaises(bench.CoreAbsent):
                    bench.run_bench(out=out)
                self.assertFalse(out.exists())
        finally:
            bench._load_core = original


class CliTest(unittest.TestCase):
    def test_bin_kite_is_executable(self):
        self.assertTrue(os.access(ROOT / "bin" / "kite", os.X_OK))

    def test_no_args_and_unknown_command_exit_1(self):
        self.assertEqual(run_cli().returncode, 1)
        self.assertEqual(run_cli("frobnicate").returncode, 1)
        self.assertEqual(run_cli("demo", "--bogus", "x").returncode, 1)

    def test_demo_exit_code_matches_core_presence(self):
        proc = run_cli("demo")
        if core_present():
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("simulation", proc.stdout.lower())
        else:
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("absent", proc.stderr.lower())

    def test_bench_exit_code_and_file_match_core_presence(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "results.json"
            proc = run_cli("bench", "--out", str(out))
            if core_present():
                self.assertEqual(proc.returncode, 0, proc.stderr)
                payload = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(sorted(payload["scenarios"]),
                                 ["calm", "gusty", "shifting", "stable"])
                for scenario in payload["scenarios"].values():
                    self.assertGreaterEqual(len(scenario["runs"]), 5)
            else:
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertFalse(out.exists(),
                                 "refusal must not fabricate results.json")

    def test_bench_script_directly_refuses_or_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "results.json"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "bench" / "bench.py"),
                 "--out", str(out)],
                capture_output=True, text=True, cwd=ROOT, timeout=120)
            self.assertEqual(proc.returncode, 0 if core_present() else 2,
                             proc.stderr)
            self.assertEqual(out.exists(), core_present())


if __name__ == "__main__":
    unittest.main()
