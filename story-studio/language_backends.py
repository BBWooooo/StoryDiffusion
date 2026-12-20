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


class DeepSeekStoryboardBackend:
    """Create Chinese storyboards with DeepSeek's OpenAI-compatible API."""

    name = "deepseek"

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
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": self._system_prompt(request)},
                        {"role": "user", "content": self._user_prompt(request)},
                    ],
                    response_format={"type": "json_object"},
                    max_tokens=1800,
                    temperature=0.4,
                )
                content = response.choices[0].message.content
                if not content or not content.strip():
                    raise ValueError("DeepSeek 返回了空的 JSON 内容。")
                payload = json.loads(content)
                if not isinstance(payload, dict) or "scenes" not in payload:
                    raise ValueError("DeepSeek 返回结果缺少 scenes 数组。")
                scenes = validate_storyboard_result(request, payload["scenes"])
                return list(scenes)
            except Exception as error:
                last_error = error
        raise RuntimeError("DeepSeek 未返回有效的中文分镜。") from last_error
