import pathlib
import sys
import unittest

STUDIO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from story_contract import PARAMETERS, parse_generation_form  # noqa: E402


def valid_form(scene_count=4):
    scenes = [f"[小雨] 第 {index} 幅分镜。" for index in range(1, scene_count + 1)]
    return {
        "model": "Unstable",
        "mode": "text",
        "style": "Japanese Anime",
        "character": "[小雨] short black hair, yellow hoodie",
        "negative": "bad anatomy",
        "story": "\n".join(scenes),
        **{name: str(spec.default) for name, spec in PARAMETERS.items()},
    }


class StoryContractTests(unittest.TestCase):
    def test_accepts_four_to_six_scenes(self):
        for count in (4, 5, 6):
            with self.subTest(count=count):
                self.assertEqual(len(parse_generation_form(valid_form(count)).scenes), count)

    def test_rejects_scene_counts_outside_scope(self):
        for count in (3, 7):
            with self.subTest(count=count):
                with self.assertRaisesRegex(ValueError, "4–6"):
                    parse_generation_form(valid_form(count))

    def test_requires_exactly_one_character(self):
        form = valid_form()
        form["character"] += "\n[小明] blue jacket"
        with self.assertRaisesRegex(ValueError, "一个主角"):
            parse_generation_form(form)

    def test_gradio_argument_order_matches_original_function(self):
        request = parse_generation_form(valid_form())
        self.assertEqual(request.to_gradio_args(), [
            request.model,
            "Only Using Textual Description",
            None,
            request.steps,
            request.style,
            0.5,
            request.strength,
            request.guidance,
            request.seed,
            request.attention32,
            request.attention64,
            request.identity,
            request.character,
            request.negative,
            request.story,
            request.height,
            request.width,
            "No typesetting (default)",
            "Inkfree.ttf",
            "",
        ])


if __name__ == "__main__":
    unittest.main()
