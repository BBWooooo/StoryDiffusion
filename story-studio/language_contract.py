"""Contracts for Chinese storyboard planning and English prompt conversion."""

from dataclasses import dataclass
import re
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from story_contract import MAX_SCENES, MIN_SCENES

CHARACTER_TOKEN = "Protagonist"
MAX_SOURCE_LENGTH = 5000
MAX_DESCRIPTION_LENGTH = 1000
MAX_SCENE_LENGTH = 1000
CHINESE_TAG_PATTERN = re.compile(r"^\[([^\[\]]+)\]\s*(\S.*)$")
ALL_TAGS_PATTERN = re.compile(r"\[([^\[\]]+)\]")
CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")


def _required_text(value: Any, label: str, maximum: int) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{label}不能为空。")
    if len(text) > maximum:
        raise ValueError(f"{label}不能超过 {maximum} 个字符。")
    return text


@dataclass(frozen=True)
class Protagonist:
    display_name: str
    token: str
    description_zh: str

    def as_dict(self) -> Dict[str, str]:
        return {
            "display_name": self.display_name,
            "token": self.token,
            "description_zh": self.description_zh,
        }


@dataclass(frozen=True)
class ChineseScene:
    scene_id: str
    index: int
    caption_zh: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "index": self.index,
            "caption_zh": self.caption_zh,
        }


@dataclass(frozen=True)
class StoryboardRequest:
    source_story: str
    protagonist: Protagonist
    desired_scene_count: Optional[int]


@dataclass(frozen=True)
class PromptRequest:
    source_story: str
    protagonist: Protagonist
    scenes: Tuple[ChineseScene, ...]
    reference_mode: bool


def parse_protagonist(value: Any) -> Protagonist:
    if not isinstance(value, Mapping):
        raise ValueError("主角信息格式有误。")
    display_name = _required_text(value.get("display_name"), "主角名字", 50)
    if any(character in display_name for character in "[]\r\n"):
        raise ValueError("主角名字不能包含方括号或换行。")
    description = _required_text(
        value.get("description_zh"), "主角形象描述", MAX_DESCRIPTION_LENGTH
    )
    supplied_token = str(value.get("token", CHARACTER_TOKEN)).strip()
    if supplied_token != CHARACTER_TOKEN:
        raise ValueError(f"主角内部标记必须为 {CHARACTER_TOKEN}。")
    return Protagonist(display_name, CHARACTER_TOKEN, description)


def parse_storyboard_request(payload: Any) -> StoryboardRequest:
    if not isinstance(payload, Mapping):
        raise ValueError("请求内容必须是 JSON 对象。")
    source_story = _required_text(
        payload.get("source_story"), "故事原文", MAX_SOURCE_LENGTH
    )
    protagonist = parse_protagonist(payload.get("protagonist"))
    raw_count = payload.get("desired_scene_count")
    if raw_count is None:
        return StoryboardRequest(source_story, protagonist, None)
    if isinstance(raw_count, bool):
        raise ValueError(f"分镜数量必须为 {MIN_SCENES}–{MAX_SCENES}。")
    try:
        desired_scene_count = int(raw_count)
    except (TypeError, ValueError):
        raise ValueError(f"分镜数量必须为 {MIN_SCENES}–{MAX_SCENES}。") from None
    if not MIN_SCENES <= desired_scene_count <= MAX_SCENES:
        raise ValueError(f"分镜数量必须为 {MIN_SCENES}–{MAX_SCENES}。")
    return StoryboardRequest(source_story, protagonist, desired_scene_count)


def parse_chinese_scenes(
    values: Any, protagonist: Protagonist
) -> Tuple[ChineseScene, ...]:
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ValueError("分镜必须是 JSON 数组。")
    if not MIN_SCENES <= len(values) <= MAX_SCENES:
        raise ValueError(f"故事需要 {MIN_SCENES}–{MAX_SCENES} 幅分镜。")

    scenes = []
    expected_tag = protagonist.display_name
    for expected_index, value in enumerate(values, start=1):
        if not isinstance(value, Mapping):
            raise ValueError(f"第 {expected_index} 幅分镜格式有误。")
        scene_id = _required_text(
            value.get("scene_id"), f"第 {expected_index} 幅分镜编号", 40
        )
        if scene_id != f"scene-{expected_index}":
            raise ValueError("分镜编号或顺序发生变化，请重新生成分镜。")
        if value.get("index") != expected_index:
            raise ValueError("分镜序号必须连续且与数组顺序一致。")
        caption = _required_text(
            value.get("caption_zh"), f"第 {expected_index} 幅中文分镜", MAX_SCENE_LENGTH
        )
        match = CHINESE_TAG_PATTERN.match(caption)
        if not match:
            raise ValueError(
                f"第 {expected_index} 幅必须以 [{expected_tag}] 或 [NC] 开头。"
            )
        tag = match.group(1)
        if tag not in {expected_tag, "NC"}:
            raise ValueError(
                f"第 {expected_index} 幅出现未知角色 [{tag}]，当前只支持主角 [{expected_tag}]。"
            )
        unknown_tags = set(ALL_TAGS_PATTERN.findall(caption)) - {expected_tag, "NC"}
        if unknown_tags:
            unknown = sorted(unknown_tags)[0]
            raise ValueError(
                f"第 {expected_index} 幅出现未知角色 [{unknown}]，当前只支持主角 [{expected_tag}]。"
            )
        scenes.append(ChineseScene(scene_id, expected_index, caption))
    return tuple(scenes)


def parse_prompt_request(payload: Any) -> PromptRequest:
    if not isinstance(payload, Mapping):
        raise ValueError("请求内容必须是 JSON 对象。")
    source_story = _required_text(
        payload.get("source_story"), "故事原文", MAX_SOURCE_LENGTH
    )
    protagonist = parse_protagonist(payload.get("protagonist"))
    scenes = parse_chinese_scenes(payload.get("scenes"), protagonist)
    reference_mode = payload.get("reference_mode", False)
    if not isinstance(reference_mode, bool):
        raise ValueError("参考图模式标记必须是布尔值。")
    return PromptRequest(source_story, protagonist, scenes, reference_mode)


def validate_storyboard_result(
    request: StoryboardRequest, scenes: Sequence[ChineseScene]
) -> Tuple[ChineseScene, ...]:
    values = [scene.as_dict() if isinstance(scene, ChineseScene) else scene for scene in scenes]
    parsed = parse_chinese_scenes(values, request.protagonist)
    if (
        request.desired_scene_count is not None
        and len(parsed) != request.desired_scene_count
    ):
        raise ValueError("返回的中文分镜数量与请求数量不一致。")
    return parsed


def validate_prompt_result(request: PromptRequest, result: Any) -> Dict[str, Any]:
    if not isinstance(result, Mapping):
        raise ValueError("提示词转换结果格式有误。")
    character_prompt = _required_text(
        result.get("character_prompt_en"), "英文人物提示词", 2000
    )
    expected_token = f"[{CHARACTER_TOKEN}]"
    if not character_prompt.startswith(expected_token + " "):
        raise ValueError(f"英文人物提示词必须以 {expected_token} 开头。")
    if CJK_PATTERN.search(character_prompt):
        raise ValueError("英文人物提示词不能包含中文。")
    if request.reference_mode and not re.search(r"\bimg\b", character_prompt):
        raise ValueError("参考图模式的英文人物提示词必须包含 img 触发词。")

    values = result.get("scenes")
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ValueError("英文提示词结果必须包含分镜数组。")
    if len(values) != len(request.scenes):
        raise ValueError("中英文分镜数量不一致。")

    converted = []
    allowed_tags = {CHARACTER_TOKEN, "NC"}
    for source, value in zip(request.scenes, values):
        if not isinstance(value, Mapping):
            raise ValueError(f"第 {source.index} 幅英文提示词格式有误。")
        if value.get("scene_id") != source.scene_id or value.get("index") != source.index:
            raise ValueError("英文提示词顺序与中文分镜不一致。")
        if value.get("caption_zh") != source.caption_zh:
            raise ValueError("提示词转换不能修改中文分镜。")
        prompt = _required_text(
            value.get("prompt_en"), f"第 {source.index} 幅英文提示词", 2000
        )
        match = CHINESE_TAG_PATTERN.match(prompt)
        if not match or match.group(1) not in allowed_tags:
            raise ValueError(
                f"第 {source.index} 幅英文提示词必须以 [{CHARACTER_TOKEN}] 或 [NC] 开头。"
            )
        if set(ALL_TAGS_PATTERN.findall(prompt)) - allowed_tags:
            raise ValueError(f"第 {source.index} 幅英文提示词包含未知角色标记。")
        if CJK_PATTERN.search(prompt):
            raise ValueError(f"第 {source.index} 幅英文提示词不能包含中文。")
        expected_source_tag = (
            "NC" if source.caption_zh.startswith("[NC]") else CHARACTER_TOKEN
        )
        if match.group(1) != expected_source_tag:
            raise ValueError(f"第 {source.index} 幅的中英文角色标记不一致。")
        converted.append({
            "scene_id": source.scene_id,
            "index": source.index,
            "caption_zh": source.caption_zh,
            "prompt_en": prompt,
        })
    return {
        "protagonist": request.protagonist.as_dict(),
        "character_prompt_en": character_prompt,
        "scenes": converted,
    }
