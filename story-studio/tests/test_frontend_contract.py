import pathlib
import re
import sys
import unittest

STUDIO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from story_contract import MAX_SCENES, MIN_SCENES, PARAMETERS  # noqa: E402


class FrontendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (STUDIO_ROOT / "web" / "studio.js").read_text(encoding="utf-8")

    def test_numeric_parameters_match_python_contract(self):
        pattern = re.compile(
            r'\{ name: "(?P<name>\w+)", label: ".*?", min: (?P<min>[^,]+), '
            r'max: (?P<max>[^,]+), step: (?P<step>[^,]+), value: (?P<value>[^,}\s]+)'
        )
        frontend = {
            match.group("name"): tuple(
                float(match.group(field)) for field in ("min", "max", "step", "value")
            )
            for match in pattern.finditer(self.source)
        }
        expected = {
            name: tuple(float(value) for value in (
                spec.minimum, spec.maximum, spec.step, spec.default
            ))
            for name, spec in PARAMETERS.items()
        }
        self.assertEqual(frontend, expected)

    def test_scene_limits_match_python_contract(self):
        self.assertIn(
            f"minScenes: {MIN_SCENES}, maxScenes: {MAX_SCENES}", self.source
        )

    def test_frontend_uses_three_stage_api_workflow(self):
        positions = [
            self.source.index('postJson("/api/storyboard"'),
            self.source.index('postJson("/api/prompts"'),
            self.source.index('fetch("/api/generate"'),
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('token: "Protagonist"', self.source)


if __name__ == "__main__":
    unittest.main()
