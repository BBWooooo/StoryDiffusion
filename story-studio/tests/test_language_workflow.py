import pathlib
import sys
import unittest

STUDIO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from language_backends import MockLanguageBackend  # noqa: E402
from language_contract import (  # noqa: E402
    CHARACTER_TOKEN,
    parse_prompt_request,
    parse_storyboard_request,
    validate_prompt_result,
)


def protagonist():
    return {
        "display_name": "小雨",
        "token": CHARACTER_TOKEN,
        "description_zh": "黑色短发，黄色连帽雨衣",
    }


def scenes(count=4):
    return [
        {
            "scene_id": f"scene-{index}",
            "index": index,
            "caption_zh": f"[小雨] 第 {index} 幅中文分镜。",
        }
        for index in range(1, count + 1)
    ]


class LanguageWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.backend = MockLanguageBackend(delay=0)

    def test_storyboard_contract_accepts_four_to_six_scenes(self):
        for count in (4, 5, 6):
            with self.subTest(count=count):
                request = parse_storyboard_request({
                    "source_story": "小雨在森林里完成了一次冒险。",
                    "protagonist": protagonist(),
                    "desired_scene_count": count,
                })
                result = self.backend.create_storyboard(request)
                self.assertEqual(len(result), count)
                self.assertEqual(
                    [scene.scene_id for scene in result],
                    [f"scene-{index}" for index in range(1, count + 1)],
                )

    def test_prompt_contract_rejects_a_second_character_tag(self):
        invalid = scenes()
        invalid[2]["caption_zh"] = "[小明] 走进森林。"
        with self.assertRaisesRegex(ValueError, "未知角色"):
            parse_prompt_request({
                "source_story": "测试故事",
                "protagonist": protagonist(),
                "scenes": invalid,
            })

    def test_prompt_contract_rejects_a_hidden_second_character_tag(self):
        invalid = scenes()
        invalid[1]["caption_zh"] = "[小雨] 在森林里遇见了 [小明]。"
        with self.assertRaisesRegex(ValueError, "未知角色"):
            parse_prompt_request({
                "source_story": "测试故事",
                "protagonist": protagonist(),
                "scenes": invalid,
            })

    def test_mock_prompts_preserve_count_order_and_chinese_captions(self):
        request = parse_prompt_request({
            "source_story": "测试故事",
            "protagonist": protagonist(),
            "scenes": scenes(6),
            "reference_mode": False,
        })
        result = self.backend.convert_prompts(request)
        self.assertEqual(len(result["scenes"]), 6)
        self.assertEqual(
            [item["caption_zh"] for item in result["scenes"]],
            [item["caption_zh"] for item in scenes(6)],
        )
        self.assertTrue(
            all(item["prompt_en"].startswith("[Protagonist] ") for item in result["scenes"])
        )

    def test_prompt_validator_rejects_reordered_results(self):
        request = parse_prompt_request({
            "source_story": "测试故事",
            "protagonist": protagonist(),
            "scenes": scenes(),
        })
        result = self.backend.convert_prompts(request)
        result["scenes"][0]["scene_id"] = "scene-2"
        with self.assertRaisesRegex(ValueError, "顺序"):
            validate_prompt_result(request, result)

    def test_prompt_validator_rejects_chinese_in_english_prompt(self):
        request = parse_prompt_request({
            "source_story": "测试故事",
            "protagonist": protagonist(),
            "scenes": scenes(),
        })
        result = self.backend.convert_prompts(request)
        result["scenes"][0]["prompt_en"] = "[Protagonist] 走进森林"
        with self.assertRaisesRegex(ValueError, "不能包含中文"):
            validate_prompt_result(request, result)

    def test_reference_mode_includes_photomaker_trigger(self):
        request = parse_prompt_request({
            "source_story": "测试故事",
            "protagonist": protagonist(),
            "scenes": scenes(),
            "reference_mode": True,
        })
        result = self.backend.convert_prompts(request)
        self.assertIn("img", result["character_prompt_en"].split("#", 1)[0])


if __name__ == "__main__":
    unittest.main()
