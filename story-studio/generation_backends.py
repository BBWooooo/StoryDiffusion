"""Interchangeable mock and Gradio generation backends."""

import base64
from pathlib import Path
import time
from typing import Any, Dict, List, Sequence

from story_contract import GenerationRequest

Frame = Dict[str, str]


def _format_gradio_gallery(items: Any, captions: Sequence[str]) -> List[Frame]:
    if not isinstance(items, (list, tuple)) or len(items) != len(captions):
        raise RuntimeError("模型返回的插图数量与分镜数量不一致。")
    frames = []
    for item, caption in zip(items, captions):
        if isinstance(item, dict):
            item = item.get("image")
        elif isinstance(item, (list, tuple)):
            item = item[0]
        if isinstance(item, dict):
            item = item.get("path")
        if not item:
            raise RuntimeError("模型返回了空的图片结果。")
        path = Path(item)
        media_type = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png", ".webp": "image/webp",
        }.get(path.suffix.lower())
        if not media_type:
            raise RuntimeError("模型返回了无法预览的图片格式。")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        frames.append({"src": f"data:{media_type};base64,{encoded}", "caption": caption})
    return frames


class MockGenerationBackend:
    """Return deterministic sample images without loading a model."""

    name = "mock"

    def __init__(self, sample_image: Path, delay: float = 0.35):
        self.delay = max(0.0, delay)
        encoded = base64.b64encode(sample_image.read_bytes()).decode("ascii")
        self.sample_src = f"data:image/webp;base64,{encoded}"

    def generate(
        self, request: GenerationRequest, output_dir: Path, reference_paths: Sequence[Path]
    ) -> List[Frame]:
        del output_dir, reference_paths
        time.sleep(self.delay)
        return [{"src": self.sample_src, "caption": caption} for caption in request.captions]


class GradioGenerationBackend:
    """Forward requests to the original low-VRAM Gradio app."""

    name = "gradio"

    def __init__(self, backend_url: str, endpoint: str):
        self.backend_url = backend_url
        self.endpoint = endpoint

    def generate(
        self, request: GenerationRequest, output_dir: Path, reference_paths: Sequence[Path]
    ) -> List[Frame]:
        # Lazy import keeps mock development independent from gradio_client.
        from gradio_client import Client, handle_file

        references = [handle_file(str(path)) for path in reference_paths]
        client = Client(self.backend_url, download_files=str(output_dir), verbose=False)
        items = client.predict(
            *request.to_gradio_args(references), api_name=self.endpoint
        )
        return _format_gradio_gallery(items, request.captions)
