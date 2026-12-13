import pathlib
import sys
import unittest

STUDIO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from generation_backends import MockGenerationBackend  # noqa: E402
from story_contract import parse_generation_form  # noqa: E402
from test_story_contract import valid_form  # noqa: E402


class MockBackendTests(unittest.TestCase):
    def test_returns_one_frame_per_scene(self):
        request = parse_generation_form(valid_form(6))
        image = STUDIO_ROOT / "web" / "assets" / "yellow-hoodie.webp"
        frames = MockGenerationBackend(image, delay=0).generate(request, STUDIO_ROOT, [])
        self.assertEqual(len(frames), 6)
        self.assertEqual([frame["caption"] for frame in frames], list(request.captions))
        self.assertTrue(all(frame["src"].startswith("data:image/webp;base64,") for frame in frames))


if __name__ == "__main__":
    unittest.main()
