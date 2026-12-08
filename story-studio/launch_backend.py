"""Start the repository's existing low-VRAM Gradio app on localhost."""

import argparse
import os
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import gradio as gr


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--port", type=int, default=7860)
    options = parser.parse_args()
    repository = options.repo.resolve()
    script = repository / "gradio_app_sdxl_specific_id_low_vram.py"
    if not script.is_file():
        parser.error(f"找不到低显存版入口 {script}")

    os.chdir(repository)
    sys.path.insert(0, str(repository))
    original_launch = gr.Blocks.launch

    def launch_local(app, *args, **kwargs):
        kwargs.update(server_name="127.0.0.1", server_port=options.port, share=False)
        return original_launch(app, *args, **kwargs)

    with patch.object(gr.Blocks, "launch", launch_local):
        runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main()

