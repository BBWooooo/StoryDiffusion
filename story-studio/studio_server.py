"""Serve the Figma workbench and forward generation to local StoryDiffusion."""

import argparse
import base64
import logging
import re
import secrets
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from gradio_client import Client, handle_file
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

WEB = Path(__file__).resolve().parent / "web"
MODELS = {"Unstable", "Juggernaut", "RealVision", "SDXL"}
STYLES = {
    "Japanese Anime", "(No style)", "Digital/Oil Painting", "Pixar/Disney Character",
    "Photographic", "Comic book", "Line art", "Black and White Film Noir", "Isometric Rooms",
}
MAX_REFERENCE_SIZE = 10 * 1024 * 1024
CHARACTER = re.compile(r"^(\[[^\[\]]+\])\s*\S")
log = logging.getLogger(__name__)


def read_fields(form):
    character = str(form.get("character", ""))
    story = str(form.get("story", ""))
    negative = str(form.get("negative", ""))
    if len(character) > 2000 or len(negative) > 2000 or len(story) > 10000:
        raise ValueError("提示词或故事内容过长。")
    characters = [line.strip() for line in character.splitlines() if line.strip()]
    scenes = [line.strip() for line in story.splitlines() if line.strip()]
    matches = [CHARACTER.match(line) for line in characters]
    if len(matches) != 1 or not all(matches):
        raise ValueError("请按「[角色名] 外观描述」填写且只填写一个主角。")
    tags = [match.group(1) for match in matches]
    if len(tags) != len(set(tags)):
        raise ValueError("角色名不能重复。")

    def number(name, start, end, step=1):
        try:
            value = float(form[name])
        except (KeyError, ValueError, TypeError):
            raise ValueError(f"参数 {name} 缺失或格式有误。") from None
        if not start <= value <= end or abs((value - start) / step - round((value - start) / step)) > 1e-6:
            raise ValueError(f"参数 {name} 超出范围。")
        return int(value) if isinstance(start, int) and isinstance(step, int) else value

    model, mode, style = (form.get(key) for key in ("model", "mode", "style"))
    if model not in MODELS or mode not in {"text", "reference"} or style not in STYLES:
        raise ValueError("模型、角色控制方式或风格模板无效。")
    identity = number("identity", 1, 4)
    scene_prompts = [scene.split("#", 1)[0] for scene in scenes]
    if not identity <= len(scenes) <= 20 or any(
        sum(tag in scene for scene in scene_prompts) < identity for tag in tags
    ):
        raise ValueError("每个角色至少应出现于所设参考帧数的分镜中，分镜总数最多 20 幅。")
    if any("[NC]" in scene for scene in scene_prompts[:identity]):
        raise ValueError("前几幅角色参考帧不能使用 [NC]。")
    if mode == "reference" and any(not re.search(r"\bimg\b", line.split("#", 1)[0]) for line in characters):
        raise ValueError("参考图模式需要在每个角色描述中加入 PhotoMaker 触发词 img。")

    seed = number("seed", -1, 2147483647)
    args = [
        model, "Using Ref Images" if mode == "reference" else "Only Using Textual Description",
        None, number("steps", 20, 100), style, 0.5, number("strength", 15, 50),
        number("guidance", .1, 10, .1), secrets.randbelow(2147483648) if seed == -1 else seed,
        number("attention32", 0, 1, .1), number("attention64", 0, 1, .1), identity,
        "\n".join(characters), negative, "\n".join(scenes), number("height", 256, 1024, 32),
        number("width", 256, 1024, 32), "No typesetting (default)", "Inkfree.ttf", "",
    ]
    captions = [
        re.sub(r"\[[^\]]+\]", "", scene.rsplit("#", 1)[-1]).strip() or f"分镜 {index}"
        for index, scene in enumerate(scenes, start=1)
    ]
    return args, captions, len(tags) if mode == "reference" else 0


def format_gallery(items, captions):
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
        path = Path(item)
        media_type = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower())
        if not media_type:
            raise RuntimeError("模型返回了无法预览的图片格式。")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        frames.append({"src": f"data:{media_type};base64,{encoded}", "caption": caption})
    return frames


def make_app(backend_url, endpoint):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    generation_lock = threading.Lock()

    def predict(args, captions, output_dir):
        client = Client(backend_url, download_files=output_dir, verbose=False)
        return format_gallery(client.predict(*args, api_name=endpoint), captions)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/generate")
    async def generate(request: Request):
        if not generation_lock.acquire(blocking=False):
            raise HTTPException(409, "另一个生成任务正在运行，请稍后再试。")
        try:
            with TemporaryDirectory(prefix="story-studio-") as temp:
                async with request.form(max_files=2, max_fields=24) as form:
                    try:
                        args, captions, reference_count = read_fields(form)
                        if reference_count:
                            references = form.getlist("references")
                            if len(references) != reference_count:
                                raise ValueError("请按人物设定顺序，每个角色上传一张参考图。")
                            paths = []
                            for index, upload in enumerate(references):
                                if not hasattr(upload, "file") or not upload.size or upload.size > MAX_REFERENCE_SIZE:
                                    raise ValueError("参考图必须是小于 10 MB 的图片文件。")
                                try:
                                    image = Image.open(upload.file)
                                    with image:
                                        image_format = image.format
                                        if image_format not in {"PNG", "JPEG", "WEBP"}:
                                            raise ValueError("参考图仅支持 PNG、JPG 或 WebP。")
                                        image.verify()
                                except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
                                    raise ValueError("参考图无法读取，请重新选择。") from None
                                await upload.seek(0)
                                target = Path(temp) / f"reference-{index}.{image_format.lower()}"
                                target.write_bytes(await upload.read())
                                paths.append(handle_file(str(target)))
                            args[2] = paths
                    except (TypeError, ValueError) as error:
                        raise HTTPException(422, str(error)) from None

                try:
                    frames = await run_in_threadpool(predict, args, captions, temp)
                except Exception as error:
                    log.exception("StoryDiffusion request failed")
                    raise HTTPException(
                        502, "StoryDiffusion 未完成生成。请确认低显存版服务已启动，并在终端查看模型错误。"
                    ) from error
                return {"frames": frames}
        finally:
            generation_lock.release()

    app.mount("/", StaticFiles(directory=WEB, html=True), name="workbench")
    return app


if __name__ == "__main__":
    import uvicorn

    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=8000)
    cli.add_argument("--backend-port", type=int, default=7860)
    cli.add_argument("--endpoint", default="/process_generation")
    options = cli.parse_args()
    uvicorn.run(make_app(f"http://127.0.0.1:{options.backend_port}", options.endpoint), host="127.0.0.1", port=options.port)

