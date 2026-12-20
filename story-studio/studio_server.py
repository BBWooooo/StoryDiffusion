"""Serve Story Studio and delegate generation to a selectable backend."""

import argparse
import logging
import os
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import List

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from generation_backends import GradioGenerationBackend, MockGenerationBackend
from language_backends import (
    DeepSeekPromptBackend,
    DeepSeekStoryboardBackend,
    MockLanguageBackend,
)
from language_contract import (
    parse_prompt_request,
    parse_storyboard_request,
    validate_prompt_result,
    validate_storyboard_result,
)
from story_contract import GenerationRequest, parse_generation_form

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
MOCK_IMAGE = WEB / "assets" / "yellow-hoodie.webp"
MAX_REFERENCE_SIZE = 10 * 1024 * 1024
log = logging.getLogger(__name__)


async def _save_references(
    request: GenerationRequest, form, output_dir: Path
) -> List[Path]:
    """Validate reference uploads and copy them into the request workspace."""
    if not request.reference_count:
        return []
    references = form.getlist("references")
    if len(references) != request.reference_count:
        raise ValueError("单主角参考图模式需要且只需要上传一张参考图。")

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
        target = output_dir / f"reference-{index}.{image_format.lower()}"
        target.write_bytes(await upload.read())
        paths.append(target)
    return paths


async def _json_payload(http_request: Request):
    try:
        return await http_request.json()
    except Exception:
        raise HTTPException(400, "请求内容必须是有效的 JSON。") from None


def make_app(backend, storyboard_backend=None, prompt_backend=None) -> FastAPI:
    storyboard_backend = storyboard_backend or MockLanguageBackend(delay=0)
    prompt_backend = prompt_backend or MockLanguageBackend(delay=0)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    generation_lock = threading.Lock()
    storyboard_lock = threading.Lock()
    prompt_lock = threading.Lock()

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "generation_backend": backend.name,
            "storyboard_backend": storyboard_backend.name,
            "prompt_backend": prompt_backend.name,
        }

    @app.post("/api/storyboard")
    async def storyboard(http_request: Request):
        if not storyboard_lock.acquire(blocking=False):
            raise HTTPException(409, "另一个分镜任务正在运行，请稍后再试。")
        try:
            try:
                request = parse_storyboard_request(await _json_payload(http_request))
                raw_scenes = await run_in_threadpool(
                    storyboard_backend.create_storyboard, request
                )
                scenes = validate_storyboard_result(request, raw_scenes)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            except HTTPException:
                raise
            except Exception as error:
                log.exception("Storyboard request failed")
                raise HTTPException(
                    502, "分镜服务暂时不可用，请在终端查看错误。"
                ) from error
            return {
                "source_story": request.source_story,
                "protagonist": request.protagonist.as_dict(),
                "scenes": [scene.as_dict() for scene in scenes],
                "storyboard_backend": storyboard_backend.name,
            }
        finally:
            storyboard_lock.release()

    @app.post("/api/prompts")
    async def prompts(http_request: Request):
        if not prompt_lock.acquire(blocking=False):
            raise HTTPException(409, "另一个提示词任务正在运行，请稍后再试。")
        try:
            try:
                request = parse_prompt_request(await _json_payload(http_request))
                raw_result = await run_in_threadpool(
                    prompt_backend.convert_prompts, request
                )
                result = validate_prompt_result(request, raw_result)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            except HTTPException:
                raise
            except Exception as error:
                log.exception("Prompt conversion request failed")
                raise HTTPException(
                    502, "提示词转换服务暂时不可用，请在终端查看错误。"
                ) from error
            return {**result, "prompt_backend": prompt_backend.name}
        finally:
            prompt_lock.release()

    @app.post("/api/generate")
    async def generate(http_request: Request):
        if not generation_lock.acquire(blocking=False):
            raise HTTPException(409, "另一个生成任务正在运行，请稍后再试。")
        try:
            with TemporaryDirectory(prefix="story-studio-") as temp:
                output_dir = Path(temp)
                async with http_request.form(max_files=1, max_fields=24) as form:
                    try:
                        generation_request = parse_generation_form(form)
                        reference_paths = await _save_references(
                            generation_request, form, output_dir
                        )
                    except (TypeError, ValueError) as error:
                        raise HTTPException(422, str(error)) from None

                try:
                    frames = await run_in_threadpool(
                        backend.generate,
                        generation_request,
                        output_dir,
                        reference_paths,
                    )
                except Exception as error:
                    log.exception("StoryDiffusion request failed")
                    raise HTTPException(
                        502,
                        "StoryDiffusion 未完成生成。请确认生成后端已启动，并在终端查看错误。",
                    ) from error
                return {"frames": frames, "generation_backend": backend.name}
        finally:
            generation_lock.release()

    app.mount("/", StaticFiles(directory=WEB, html=True), name="workbench")
    return app


def _build_backend(options):
    if options.backend == "mock":
        return MockGenerationBackend(MOCK_IMAGE, delay=options.mock_delay)
    return GradioGenerationBackend(
        f"http://127.0.0.1:{options.backend_port}", options.endpoint
    )


def _build_storyboard_backend(options):
    if options.storyboard_backend == "mock":
        return MockLanguageBackend(delay=options.mock_language_delay)
    return DeepSeekStoryboardBackend(
        api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
        timeout=options.deepseek_timeout,
    )


def _build_prompt_backend(options):
    if options.prompt_backend == "mock":
        return MockLanguageBackend(delay=options.mock_language_delay)
    return DeepSeekPromptBackend(
        api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
        timeout=options.deepseek_timeout,
    )


if __name__ == "__main__":
    import uvicorn

    cli = argparse.ArgumentParser(
        description="Run Story Studio's web API and static frontend."
    )
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=8000)
    cli.add_argument("--backend-port", type=int, default=7860)
    cli.add_argument("--endpoint", default="/process_generation")
    cli.add_argument(
        "--backend",
        choices=("gradio", "mock"),
        default=os.getenv("STORY_STUDIO_BACKEND", "gradio"),
        help="Use gradio for the low-VRAM model or mock for GPU-free development.",
    )
    cli.add_argument("--mock-delay", type=float, default=0.35)
    cli.add_argument(
        "--storyboard-backend",
        choices=("mock", "deepseek"),
        default=os.getenv("STORYBOARD_BACKEND", "mock"),
        help="Use mock or DeepSeek for Chinese storyboard creation.",
    )
    cli.add_argument(
        "--prompt-backend",
        choices=("mock", "deepseek"),
        default=os.getenv("PROMPT_BACKEND", "mock"),
        help="Use mock or DeepSeek for English prompt conversion.",
    )
    cli.add_argument("--mock-language-delay", type=float, default=0.15)
    cli.add_argument("--deepseek-timeout", type=float, default=45.0)
    options = cli.parse_args()
    try:
        storyboard_backend = _build_storyboard_backend(options)
        prompt_backend = _build_prompt_backend(options)
    except (ImportError, ValueError) as error:
        cli.error(str(error))
    uvicorn.run(make_app(
        _build_backend(options), storyboard_backend, prompt_backend
    ), host=options.host, port=options.port)
