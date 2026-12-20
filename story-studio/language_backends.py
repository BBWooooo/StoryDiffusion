"""Interchangeable language backends for storyboard and prompt creation."""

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


class MockLanguageBackend:
    """Return deterministic contract-valid data without calling an LLM."""

    name = "mock"

    def __init__(self, delay: float = 0.15):
        self.delay = max(0.0, delay)

    def create_storyboard(self, request: StoryboardRequest) -> List[ChineseScene]:
        time.sleep(self.delay)
        fragments = [
            item.strip()
            for item in re.split(r"[。！？!?；;\n]+", request.source_story)
            if item.strip()
        ]
        if not fragments:
            fragments = [request.source_story]
        scenes = []
        for index in range(1, request.desired_scene_count + 1):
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
