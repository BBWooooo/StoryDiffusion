"""Business rules and the StoryDiffusion Gradio parameter contract."""

from dataclasses import dataclass
import math
import re
import secrets
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

MIN_SCENES = 4
MAX_SCENES = 6
MAX_SEED = 2_147_483_647
MODELS = frozenset({"Unstable", "Juggernaut", "RealVision", "SDXL"})
STYLES = frozenset({
    "Japanese Anime", "(No style)", "Digital/Oil Painting", "Pixar/Disney Character",
    "Photographic", "Comic book", "Line art", "Black and White Film Noir", "Isometric Rooms",
})
MODES = frozenset({"text", "reference"})
CHARACTER_PATTERN = re.compile(r"^(\[[^\[\]]+\])\s*\S")
Number = Union[int, float]


@dataclass(frozen=True)
class NumberSpec:
    minimum: Number
    maximum: Number
    step: Number
    default: Number
    integer: bool = False

    def parse(self, form: Mapping[str, Any], name: str) -> Number:
        try:
            value = float(form[name])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"参数 {name} 缺失或格式有误。") from None
        steps = (value - self.minimum) / self.step
        if (
            not math.isfinite(value)
            or not self.minimum <= value <= self.maximum
            or abs(steps - round(steps)) > 1e-6
        ):
            raise ValueError(f"参数 {name} 超出范围。")
        return int(value) if self.integer else value


PARAMETERS: Dict[str, NumberSpec] = {
    "attention32": NumberSpec(0, 1, 0.1, 0.5),
    "attention64": NumberSpec(0, 1, 0.1, 0.5),
    "identity": NumberSpec(1, 4, 1, 2, integer=True),
    "seed": NumberSpec(-1, MAX_SEED, 1, 42, integer=True),
    "steps": NumberSpec(20, 100, 1, 35, integer=True),
    "height": NumberSpec(256, 1024, 32, 768, integer=True),
    "width": NumberSpec(256, 1024, 32, 768, integer=True),
    "guidance": NumberSpec(0.1, 10, 0.1, 5),
    "strength": NumberSpec(15, 50, 1, 20, integer=True),
}


@dataclass(frozen=True)
class GenerationRequest:
    model: str
    mode: str
    style: str
    character: str
    negative: str
    story: str
    scenes: Tuple[str, ...]
    captions: Tuple[str, ...]
    attention32: float
    attention64: float
    identity: int
    seed: int
    steps: int
    height: int
    width: int
    guidance: float
    strength: int

    @property
    def reference_count(self) -> int:
        return 1 if self.mode == "reference" else 0

    def to_gradio_args(self, reference_images: Optional[Sequence[Any]] = None) -> List[Any]:
        """Return arguments in process_generation()'s exact positional order."""
        seed = secrets.randbelow(MAX_SEED + 1) if self.seed == -1 else self.seed
        return [
            self.model,
            "Using Ref Images" if self.mode == "reference" else "Only Using Textual Description",
            list(reference_images) if reference_images else None,
            self.steps, self.style, 0.5, self.strength, self.guidance, seed,
            self.attention32, self.attention64, self.identity,
            self.character, self.negative, self.story, self.height, self.width,
            "No typesetting (default)", "Inkfree.ttf", "",
        ]


def parse_generation_form(form: Mapping[str, Any]) -> GenerationRequest:
    """Validate browser fields and return a backend-neutral request."""
    character = str(form.get("character", ""))
    story = str(form.get("story", ""))
    negative = str(form.get("negative", ""))
    if len(character) > 2000 or len(negative) > 2000 or len(story) > 10000:
        raise ValueError("提示词或故事内容过长。")

    characters = [line.strip() for line in character.splitlines() if line.strip()]
    scenes = [line.strip() for line in story.splitlines() if line.strip()]
    matches = [CHARACTER_PATTERN.match(line) for line in characters]
    if len(matches) != 1 or not all(matches):
        raise ValueError("请按「[角色名] 外观描述」填写且只填写一个主角。")
    if not MIN_SCENES <= len(scenes) <= MAX_SCENES:
        raise ValueError(f"故事需要 {MIN_SCENES}–{MAX_SCENES} 幅分镜，每行代表一幅。")

    model, mode, style = (str(form.get(key, "")) for key in ("model", "mode", "style"))
    if model not in MODELS or mode not in MODES or style not in STYLES:
        raise ValueError("模型、角色控制方式或风格模板无效。")

    values = {name: spec.parse(form, name) for name, spec in PARAMETERS.items()}
    identity = int(values["identity"])
    tag = matches[0].group(1)
    scene_prompts = [scene.split("#", 1)[0] for scene in scenes]
    if sum(tag in scene for scene in scene_prompts) < identity:
        raise ValueError("主角在分镜中出现的次数不能少于角色身份参考帧数。")
    if any("[NC]" in scene for scene in scene_prompts[:identity]):
        raise ValueError(f"前 {identity} 幅角色身份参考帧不能使用 [NC]。")
    if mode == "reference" and not re.search(r"\bimg\b", characters[0].split("#", 1)[0]):
        raise ValueError("参考图模式需要在主角描述中加入 PhotoMaker 触发词 img。")

    captions = tuple(
        re.sub(r"\[[^\]]+\]", "", scene.rsplit("#", 1)[-1]).strip() or f"分镜 {index}"
        for index, scene in enumerate(scenes, start=1)
    )
    return GenerationRequest(
        model=model,
        mode=mode,
        style=style,
        character="\n".join(characters),
        negative=negative,
        story="\n".join(scenes),
        scenes=tuple(scenes),
        captions=captions,
        attention32=float(values["attention32"]),
        attention64=float(values["attention64"]),
        identity=identity,
        seed=int(values["seed"]),
        steps=int(values["steps"]),
        height=int(values["height"]),
        width=int(values["width"]),
        guidance=float(values["guidance"]),
        strength=int(values["strength"]),
    )
