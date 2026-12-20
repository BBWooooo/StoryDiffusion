"""Interchangeable language backends for storyboard and prompt creation."""

import json
import re
import time
from typing import Any, Dict, List

from language_contract import (
    CHARACTER_TOKEN,
    ChineseScene,
    PromptRequest,
    StoryboardRequest,
    validate_prompt_result,
    validate_storyboard_result,
)
from story_contract import MAX_SCENES, MIN_SCENES

PROTAGONIST_PLACEHOLDER = "__PROTAGONIST__"
NO_CHARACTER_PLACEHOLDER = "__NO_CHARACTER__"


class MockLanguageBackend:
    """Return deterministic contract-valid data without calling an LLM."""

    name = "mock"

    def __init__(self, delay: float = 0.15):
        self.delay = max(0.0, delay)

    def create_storyboard(self, request: StoryboardRequest) -> List[ChineseScene]:
        time.sleep(self.delay)
        scene_count = request.desired_scene_count or MIN_SCENES
        fragments = [
            item.strip()
            for item in re.split(r"[。！？!?；;\n]+", request.source_story)
            if item.strip()
        ]
        if not fragments:
            fragments = [request.source_story]
        scenes = []
        for index in range(1, scene_count + 1):
            fragment = fragments[min(index - 1, len(fragments) - 1)]
            if index > len(fragments):
                fragment = f"故事继续发展：{fragment}"
            caption = f"[{request.protagonist.display_name}] {fragment}。"
            scenes.append(ChineseScene(f"scene-{index}", index, caption))
        return list(validate_storyboard_result(request, scenes))

    def convert_prompts(self, request: PromptRequest) -> Dict[str, Any]:
        time.sleep(self.delay)
        trigger = " person img," if request.reference_mode else ""
        character_prompt = (
            f"[{CHARACTER_TOKEN}]{trigger} a consistent single protagonist, "
            "matching the supplied character design"
        )
        scenes = []
        for scene in request.scenes:
            tag = "NC" if scene.caption_zh.startswith("[NC]") else CHARACTER_TOKEN
            subject = "environment-only" if tag == "NC" else "the consistent protagonist"
            scenes.append({
                "scene_id": scene.scene_id,
                "index": scene.index,
                "caption_zh": scene.caption_zh,
                "prompt_en": (
                    f"[{tag}] {subject} in storyboard scene {scene.index}, "
                    "clear action, coherent environment, cinematic composition, detailed illustration"
                ),
            })
        return validate_prompt_result(request, {
            "character_prompt_en": character_prompt,
            "scenes": scenes,
        })


class _DeepSeekJsonBackend:
    """Shared DeepSeek client setup and strict JSON request handling."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-flash",
        timeout: float = 45.0,
        retries: int = 1,
        client: Any = None,
    ):
        if not api_key:
            raise ValueError("缺少 DEEPSEEK_API_KEY 环境变量。")
        self.model = model
        self.retries = max(0, retries)
        if client is None:
            # Lazy import keeps mock development independent from the OpenAI SDK.
            from openai import OpenAI

            client = OpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
                max_retries=0,
            )
        self.client = client

    def _request_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float,
    ) -> Dict[str, Any]:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            max_tokens=max_tokens,
            temperature=temperature,
        )
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise ValueError("DeepSeek 返回了空的 JSON 内容。")
        payload = json.loads(content)
        if not isinstance(payload, dict):
            raise ValueError("DeepSeek 返回内容必须是 JSON 对象。")
        return payload


class DeepSeekStoryboardBackend(_DeepSeekJsonBackend):
    """Create Chinese storyboards with DeepSeek's OpenAI-compatible API."""

    name = "deepseek"

    @staticmethod
    def _system_prompt(request: StoryboardRequest) -> str:
        name = request.protagonist.display_name
        count_rule = (
            f"必须正好生成 {request.desired_scene_count} 幅分镜。"
            if request.desired_scene_count is not None
            else f"根据故事节奏自动生成 {MIN_SCENES}–{MAX_SCENES} 幅分镜。"
        )
        return f"""
你是中文故事分镜规划器。请把用户的中文短故事整理成适合插图生成的分镜。

必须遵守以下规则：
1. 只返回合法 JSON，不要返回 Markdown、代码围栏或解释。
2. {count_rule}
3. 保持原故事的发展顺序，每幅只描述一个明确、可绘制的画面瞬间。
4. 当前系统只有一个主角，名字是「{name}」。不得创造第二个主要角色。
5. 主角出现时，caption_zh 必须以 [{name}] 开头；主角不出现时必须以 [NC] 开头。
6. 方括号只能用作上述角色标记，不得生成其他方括号角色名。
7. scene_id 必须依次为 scene-1、scene-2、scene-3……；index 必须从 1 连续递增。
8. 只生成中文分镜，不生成英文提示词，也不生成 Stable Diffusion 参数。

JSON 输出格式示例：
{{
  "scenes": [
    {{"scene_id": "scene-1", "index": 1, "caption_zh": "[{name}] 走进清晨的森林。"}},
    {{"scene_id": "scene-2", "index": 2, "caption_zh": "[{name}] 在溪边停下脚步。"}}
  ]
}}
""".strip()

    @staticmethod
    def _user_prompt(request: StoryboardRequest) -> str:
        return json.dumps({
            "source_story": request.source_story,
            "protagonist": request.protagonist.as_dict(),
        }, ensure_ascii=False)

    def create_storyboard(self, request: StoryboardRequest) -> List[ChineseScene]:
        last_error = None
        for _attempt in range(self.retries + 1):
            try:
                payload = self._request_json(
                    self._system_prompt(request),
                    self._user_prompt(request),
                    max_tokens=1800,
                    temperature=0.4,
                )
                if "scenes" not in payload:
                    raise ValueError("DeepSeek 返回结果缺少 scenes 数组。")
                scenes = validate_storyboard_result(request, payload["scenes"])
                return list(scenes)
            except Exception as error:
                last_error = error
        raise RuntimeError("DeepSeek 未返回有效的中文分镜。") from last_error


class DeepSeekPromptBackend(_DeepSeekJsonBackend):
    """Convert edited Chinese scenes into StoryDiffusion English prompts."""

    name = "deepseek"

    @staticmethod
    def _protect_text(text: str, display_name: str) -> str:
        protected = text.replace(f"[{display_name}]", PROTAGONIST_PLACEHOLDER)
        protected = protected.replace("[NC]", NO_CHARACTER_PLACEHOLDER)
        return protected.replace(display_name, PROTAGONIST_PLACEHOLDER)

    @staticmethod
    def _system_prompt() -> str:
        return f"""
You convert a Chinese single-protagonist storyboard into concise English image prompts for StoryDiffusion.

Rules:
1. Return only valid JSON. Do not return Markdown, code fences, or explanations.
2. Keep exactly the same scene count, scene_id values, indexes, and order as the input.
3. Translate visual content faithfully. Do not add, remove, merge, split, or reorder story events.
4. Translate the fixed character appearance into character_prompt_en. Do not add scene actions to it.
5. Every prompt must describe observable action, setting, composition, camera view, and lighting in natural English.
6. Do not output Chinese, dialogue, captions, negative prompts, model parameters, or artist names.
7. Never invent or translate a character name. Preserve {PROTAGONIST_PLACEHOLDER} exactly.
8. Preserve {NO_CHARACTER_PLACEHOLDER} exactly for environment-only scenes.
9. character_prompt_en must begin with "{PROTAGONIST_PLACEHOLDER} ".
10. Each prompt_en must begin with the same placeholder used by its input scene.
11. Use each placeholder exactly once, at the beginning of its prompt.

JSON output format:
{{
  "character_prompt_en": "{PROTAGONIST_PLACEHOLDER} a young woman with short black hair, wearing a yellow hooded raincoat",
  "scenes": [
    {{"scene_id": "scene-1", "index": 1, "prompt_en": "{PROTAGONIST_PLACEHOLDER} walking into a sunlit forest, wide shot, soft morning light"}},
    {{"scene_id": "scene-2", "index": 2, "prompt_en": "{NO_CHARACTER_PLACEHOLDER} a quiet forest stream beneath tall trees, wide shot, diffused daylight"}}
  ]
}}
""".strip()

    @classmethod
    def _user_prompt(cls, request: PromptRequest) -> str:
        name = request.protagonist.display_name
        return json.dumps({
            "character_description_zh": cls._protect_text(
                request.protagonist.description_zh, name
            ),
            "scenes": [
                {
                    "scene_id": scene.scene_id,
                    "index": scene.index,
                    "caption_zh": cls._protect_text(scene.caption_zh, name),
                }
                for scene in request.scenes
            ],
        }, ensure_ascii=False)

    @staticmethod
    def _restore_character_prompt(raw_prompt: Any, reference_mode: bool) -> str:
        prompt = str(raw_prompt or "").strip()
        if not prompt.startswith(PROTAGONIST_PLACEHOLDER + " "):
            raise ValueError("英文人物提示词没有使用固定主角占位符。")
        if prompt.count(PROTAGONIST_PLACEHOLDER) != 1:
            raise ValueError("英文人物提示词中的主角占位符数量有误。")
        if NO_CHARACTER_PLACEHOLDER in prompt:
            raise ValueError("英文人物提示词不能使用无角色占位符。")

        body = prompt[len(PROTAGONIST_PLACEHOLDER):].strip()
        body = re.sub(r"\bimg\b\s*,?\s*", "", body, flags=re.IGNORECASE).strip()
        if reference_mode:
            return f"[{CHARACTER_TOKEN}] person img, {body}"
        return f"[{CHARACTER_TOKEN}] {body}"

    @staticmethod
    def _restore_scene_prompt(raw_prompt: Any, source: ChineseScene) -> str:
        prompt = str(raw_prompt or "").strip()
        expected = (
            NO_CHARACTER_PLACEHOLDER
            if source.caption_zh.startswith("[NC]")
            else PROTAGONIST_PLACEHOLDER
        )
        other = (
            PROTAGONIST_PLACEHOLDER
            if expected == NO_CHARACTER_PLACEHOLDER
            else NO_CHARACTER_PLACEHOLDER
        )
        if not prompt.startswith(expected + " "):
            raise ValueError(f"第 {source.index} 幅英文提示词的角色占位符不一致。")
        if prompt.count(expected) != 1 or other in prompt:
            raise ValueError(f"第 {source.index} 幅英文提示词的角色占位符数量有误。")
        tag = "NC" if expected == NO_CHARACTER_PLACEHOLDER else CHARACTER_TOKEN
        return prompt.replace(expected, f"[{tag}]", 1)

    @classmethod
    def _normalize_result(
        cls, request: PromptRequest, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        values = payload.get("scenes")
        if not isinstance(values, list) or len(values) != len(request.scenes):
            raise ValueError("DeepSeek 返回的中英文分镜数量不一致。")

        scenes = []
        for source, value in zip(request.scenes, values):
            if not isinstance(value, dict):
                raise ValueError(f"第 {source.index} 幅英文提示词格式有误。")
            if value.get("scene_id") != source.scene_id or value.get("index") != source.index:
                raise ValueError("DeepSeek 改变了分镜编号或顺序。")
            scenes.append({
                "scene_id": source.scene_id,
                "index": source.index,
                "caption_zh": source.caption_zh,
                "prompt_en": cls._restore_scene_prompt(value.get("prompt_en"), source),
            })

        result = {
            "character_prompt_en": cls._restore_character_prompt(
                payload.get("character_prompt_en"), request.reference_mode
            ),
            "scenes": scenes,
        }
        return validate_prompt_result(request, result)

    def convert_prompts(self, request: PromptRequest) -> Dict[str, Any]:
        last_error = None
        for _attempt in range(self.retries + 1):
            try:
                payload = self._request_json(
                    self._system_prompt(),
                    self._user_prompt(request),
                    max_tokens=2400,
                    temperature=0.2,
                )
                return self._normalize_result(request, payload)
            except Exception as error:
                last_error = error
        raise RuntimeError("DeepSeek 未返回有效的英文提示词。") from last_error
