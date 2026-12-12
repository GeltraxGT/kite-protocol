import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
WEB_INDEX = ROOT / "web" / "index.html"
KITE_JS = ROOT / "web" / "kite.js"


class DemoFilesTest(unittest.TestCase):
    def test_files_exist(self):
        for path in (INDEX, WEB_INDEX, KITE_JS):
            self.assertTrue(path.is_file(), f"missing {path.relative_to(ROOT)}")

    def test_root_redirects_to_web(self):
        html = INDEX.read_text(encoding="utf-8")
        self.assertIn("web/", html)
        self.assertTrue(
            'http-equiv="refresh"' in html or "location.replace" in html,
            "root index.html must redirect to web/",
        )


class DemoSelfContainedTest(unittest.TestCase):
    def test_no_external_resources(self):
        for path in (INDEX, WEB_INDEX, KITE_JS):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"https?://", f"external URL in {path.name}")
            self.assertNotRegex(
                text, r"""(?:src|href)\s*=\s*["']//""", f"protocol-relative URL in {path.name}"
            )
            self.assertNotIn("@import", text, f"CSS import in {path.name}")
            self.assertNotRegex(text, r"url\(\s*['\"]?https?:", f"external CSS url in {path.name}")

    def test_only_local_script(self):
        html = WEB_INDEX.read_text(encoding="utf-8")
        srcs = re.findall(r"""<script[^>]+src=["']([^"']+)["']""", html)
        self.assertEqual(srcs, ["kite.js"])


class DemoContentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = WEB_INDEX.read_text(encoding="utf-8")
        cls.js = KITE_JS.read_text(encoding="utf-8")
        cls.both = cls.html + cls.js

    def test_labelled_in_browser_simulation(self):
        self.assertIn("In-browser simulation", self.html)
        self.assertIn("bench", self.html.lower())
        self.assertIn("authoritative", self.html.lower())

    def test_required_controls(self):
        for element_id in ("reel", "gust", "tail", "mode", "pause", "reset", "field"):
            self.assertIn(f'id="{element_id}"', self.html, f"missing control #{element_id}")
        # Reel is a bounded range control; gust/tail/fixed are buttons.
        self.assertRegex(self.html, r'<input[^>]+type="range"[^>]+id="reel"')
        self.assertIn("Gust", self.html)
        self.assertIn("Tail", self.html)
        self.assertIn("Fixed towers", self.html)

    def test_scenarios_present(self):
        for name in ("stable", "shifting", "gusty", "calm"):
            self.assertIn(f'data-scenario="{name}"', self.html)
            self.assertIn(name, self.js)

    def test_counters_in_words(self):
        for word in ("Coverage", "Crashes", "Mean tension", "Cost"):
            self.assertIn(word, self.html)
        for element_id in ("c-coverage", "c-crashes", "c-tension", "c-cost"):
            self.assertIn(f'id="{element_id}"', self.html)
            self.assertIn(element_id, self.js)

    def test_status_in_words_not_colour_alone(self):
        self.assertIn('id="status"', self.html)
        self.assertIn('aria-live="polite"', self.html)
        for phrase in ("crashed", "relaunched", "Fixed towers", "Gust"):
            self.assertIn(phrase, self.js)

    def test_loading_state(self):
        self.assertIn('id="loading"', self.html)
        self.assertIn("Loading simulation", self.html)
        self.assertIn("loading.hidden = true", self.js)

    def test_keyboard_and_reduced_motion(self):
        self.assertIn("keydown", self.js)
        for key in ('"g"', '"t"', '"f"', "ArrowUp", "ArrowDown"):
            self.assertIn(key, self.js)
        self.assertIn("prefers-reduced-motion", self.js)
        self.assertIn("tabindex", self.html)

    def test_kites_strings_hotspots_model(self):
        # The qualitative core mirror: tether, tension, crash/relaunch,
        # tail stabilisation, fixed comparison, drifting demand.
        for term in (
            "anchorX",
            "stringLen",
            "tensionFor",
            "crashed",
            "tails",
            "fixed",
            "hotspots",
            "coverageRadius",
            "demandCentroid",
        ):
            self.assertIn(term, self.js, f"model term {term} missing from kite.js")


if __name__ == "__main__":
    unittest.main()
