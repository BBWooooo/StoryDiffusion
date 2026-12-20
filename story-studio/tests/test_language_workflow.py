import pathlib
import sys
import unittest
from types import SimpleNamespace

STUDIO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from language_backends import (  # noqa: E402
    DeepSeekPromptBackend,
    DeepSeekStoryboardBackend,
    MockLanguageBackend,
    NO_CHARACTER_PLACEHOLDER,
    PROTAGONIST_PLACEHOLDER,
)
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


def deepseek_response(scene_count=5):
    import json

    content = json.dumps({"scenes": scenes(scene_count)}, ensure_ascii=False)
    return SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content=content)
    )])


def deepseek_prompt_response(scene_values):
    import json

    content = json.dumps({
        "character_prompt_en": (
            f"{PROTAGONIST_PLACEHOLDER} a young woman with short black hair, "
            "wearing a yellow hooded raincoat"
        ),
        "scenes": [
            {
                "scene_id": scene["scene_id"],
                "index": scene["index"],
                "prompt_en": (
                    f"{NO_CHARACTER_PLACEHOLDER} a quiet forest stream, wide shot, soft daylight"
                    if scene["caption_zh"].startswith("[NC]")
                    else f"{PROTAGONIST_PLACEHOLDER} walking through a forest, wide shot, soft daylight"
                ),
            }
            for scene in scene_values
        ],
    }, ensure_ascii=False)
    return SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content=content)
    )])


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def fake_client(*responses):
    completions = FakeCompletions(responses)
    return SimpleNamespace(
        chat=SimpleNamespace(completions=completions),
        recorded_completions=completions,
    )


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

    def test_storyboard_count_can_be_chosen_automatically(self):
        request = parse_storyboard_request({
            "source_story": "小雨在森林里完成了一次冒险。",
            "protagonist": protagonist(),
        })
        self.assertIsNone(request.desired_scene_count)
        self.assertEqual(len(self.backend.create_storyboard(request)), 4)

    def test_deepseek_storyboard_accepts_five_valid_scenes(self):
        client = fake_client(deepseek_response(5))
        backend = DeepSeekStoryboardBackend("test-key", client=client)
        request = parse_storyboard_request({
            "source_story": "小雨进入森林并完成了一次冒险。",
            "protagonist": protagonist(),
        })
        result = backend.create_storyboard(request)
        self.assertEqual(len(result), 5)
        call = client.recorded_completions.calls[0]
        self.assertEqual(call["model"], "deepseek-flash")
        self.assertEqual(call["response_format"], {"type": "json_object"})
        self.assertIn("4–6", call["messages"][0]["content"])

    def test_deepseek_retries_one_blank_json_response(self):
        blank = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="   ")
        )])
        client = fake_client(blank, deepseek_response(4))
        backend = DeepSeekStoryboardBackend("test-key", client=client, retries=1)
        request = parse_storyboard_request({
            "source_story": "测试自动重试。",
            "protagonist": protagonist(),
        })
        self.assertEqual(len(backend.create_storyboard(request)), 4)
        self.assertEqual(len(client.recorded_completions.calls), 2)

    def test_deepseek_prompts_preserve_order_and_protect_character_name(self):
        source_scenes = scenes(4)
        client = fake_client(deepseek_prompt_response(source_scenes))
        backend = DeepSeekPromptBackend("test-key", client=client)
        request = parse_prompt_request({
            "source_story": "小雨走进森林。",
            "protagonist": protagonist(),
            "scenes": source_scenes,
            "reference_mode": False,
        })
        result = backend.convert_prompts(request)
        self.assertTrue(result["character_prompt_en"].startswith("[Protagonist] "))
        self.assertNotIn("img", result["character_prompt_en"])
        self.assertEqual(
            [item["caption_zh"] for item in result["scenes"]],
            [item["caption_zh"] for item in source_scenes],
        )
        self.assertTrue(all(
            item["prompt_en"].startswith("[Protagonist] ")
            for item in result["scenes"]
        ))
        sent_payload = client.recorded_completions.calls[0]["messages"][1]["content"]
        self.assertNotIn("小雨", sent_payload)
        self.assertIn(PROTAGONIST_PLACEHOLDER, sent_payload)

    def test_deepseek_prompts_preserve_nc_and_add_reference_trigger(self):
        source_scenes = scenes(4)
        source_scenes[3]["caption_zh"] = "[NC] 空旷的森林里洒满夕阳。"
        client = fake_client(deepseek_prompt_response(source_scenes))
        backend = DeepSeekPromptBackend("test-key", client=client)
        request = parse_prompt_request({
            "source_story": "测试故事",
            "protagonist": protagonist(),
            "scenes": source_scenes,
            "reference_mode": True,
        })
        result = backend.convert_prompts(request)
        self.assertTrue(result["scenes"][3]["prompt_en"].startswith("[NC] "))
        self.assertIn("person img,", result["character_prompt_en"])

    def test_deepseek_prompts_retry_when_scene_order_changes(self):
        source_scenes = scenes(4)
        invalid = deepseek_prompt_response(source_scenes)
        import json

        invalid_payload = json.loads(invalid.choices[0].message.content)
        invalid_payload["scenes"][0]["scene_id"] = "scene-2"
        invalid.choices[0].message.content = json.dumps(invalid_payload)
        client = fake_client(invalid, deepseek_prompt_response(source_scenes))
        backend = DeepSeekPromptBackend("test-key", client=client, retries=1)
        request = parse_prompt_request({
            "source_story": "测试故事",
            "protagonist": protagonist(),
            "scenes": source_scenes,
        })
        self.assertEqual(len(backend.convert_prompts(request)["scenes"]), 4)
        self.assertEqual(len(client.recorded_completions.calls), 2)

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
