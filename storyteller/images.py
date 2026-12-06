"""Cached illustrations from the shared genimg tool."""

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

SOURCE_SIZE = (1188, 2112)  # 10% larger than the video, leaving room to zoom
LAYOUT = (
    "竖版 9:16 构图，主体位于画面上方三分之二，下方三分之一保持干净，用来放字幕。"
    "画面中不要出现任何文字、字母、数字或标志。"
)


class ImageError(Exception):
    pass


def cache_path(prompt, style, cache_dir):
    name = hashlib.sha256(f"{style}|{prompt}|{LAYOUT}".encode()).hexdigest()[:16]
    return Path(cache_dir) / f"{name}.png"


def illustration(prompt, style, cache_dir, run=subprocess.run):
    """Return the picture for one scene, generating it only when it is not cached."""
    path = cache_path(prompt, style, cache_dir)
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        # A prompt file avoids cmd.exe quoting rules: genimg is a .cmd on Windows.
        prompt_file = Path(work) / "request.txt"
        prompt_file.write_text(f"{style}\n{prompt}\n{LAYOUT}", encoding="utf-8")
        raw = Path(work) / "raw.png"
        command = [shutil.which("genimg") or "genimg", "--provider", "codex", "--aspect", "9:16"]
        command += ["--prompt-file", str(prompt_file), "--out", str(raw)]
        try:
            result = run(
                command, capture_output=True, encoding="utf-8", errors="replace", timeout=900
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ImageError(f"genimg 无法运行：{type(exc).__name__}") from None
        if result.returncode or not raw.is_file():
            raise ImageError(f"genimg 生图失败：{(result.stderr or result.stdout).strip()[-400:]}")
        done = Path(work) / "done.png"
        with Image.open(raw) as image:
            ImageOps.fit(image.convert("RGB"), SOURCE_SIZE, Image.Resampling.LANCZOS).save(done)
        os.replace(done, path)
    return path
