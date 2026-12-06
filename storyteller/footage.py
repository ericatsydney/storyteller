"""Turn one landscape recording into a vertical video with narration and captions.

Captions are drawn once as transparent PNGs by `visuals.caption`; a single FFmpeg
run then builds the blurred background, lays the captions on at their times and
encodes, so no video frame passes through Python.
"""

import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image

from . import render, script, visuals
from .voice import SAMPLE_RATE

CAPTION_HOLD = 0.5  # seconds a caption stays after its line ends
FADE = 0.5
# The blur works on a small copy, which costs far less CPU than blurring 1080x1920.
LAYOUT = (
    "fps={fps},split[a][b];"
    "[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
    "boxblur=12:2,scale={w}:{h},eq=brightness=-0.12[bg];"
    "[b]scale={w}:-2[fg];"
    "[bg][fg]overlay=(W-w)/2:(H-h)/2"
).format(fps=render.FPS, w=visuals.WIDTH, h=visuals.HEIGHT)


def _run(command):
    result = subprocess.run(command, capture_output=True)
    if result.returncode:
        raise render.RenderError(
            "FFmpeg 失败：" + result.stderr.decode("utf-8", "replace")[-1500:]
        )
    return result.stdout


def probe(path):
    """Length of a recording in seconds."""
    if not Path(path).is_file():
        raise render.RenderError(f"找不到录像：{path}")
    command = [render.tool("ffprobe"), "-v", "error", "-show_entries", "format=duration"]
    command += ["-of", "default=nw=1:nk=1", str(path)]
    try:
        return float(_run(command).decode().strip())
    except (render.RenderError, ValueError):
        raise render.RenderError(f"读不出录像长度：{path}") from None


def anchored_timeline(scenes, lengths, total):
    """Place every line; each scene starts at its `at` second.

    `lengths` holds each line's audio length in samples, `total` the recording's.
    """
    cues = []
    for s, scene in enumerate(scenes):
        position = round(scene["at"] * SAMPLE_RATE)
        last = len(scene["lines"]) - 1
        for n, line in enumerate(scene["lines"]):
            cues.append(render.Cue(s, n, position))
            end = position + lengths[s][n]
            position = end + round(script.pause(line["text"], n == last) * SAMPLE_RATE)
        if s + 1 < len(scenes):
            limit, where = round(scenes[s + 1]["at"] * SAMPLE_RATE), f"分镜 {s + 2} 的开始时间"
        else:
            limit, where = total, "录像结尾"
        if end > limit:
            over = (end - limit) / SAMPLE_RATE
            raise render.RenderError(f"分镜 {s + 1} 念不完：超过{where} {over:.1f} 秒，请删字或调后 at")
    return cues


def caption_windows(cues, lengths, total):
    """(start, end) seconds each caption is shown."""
    windows = []
    for i, cue in enumerate(cues):
        end = cue.start + lengths[cue.scene][cue.line] + round(CAPTION_HOLD * SAMPLE_RATE)
        stop = cues[i + 1].start if i + 1 < len(cues) else total
        windows.append((cue.start / SAMPLE_RATE, min(end, stop) / SAMPLE_RATE))
    return windows


def command(clip, narration, captions, seconds, partial):
    """FFmpeg arguments; `captions` holds (png, (x, y), (start, end)) for each line."""
    args = [render.tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error"]
    args += ["-i", str(clip), "-i", str(narration)]
    for png, _, _ in captions:
        args += ["-i", str(png)]
    graph = f"[0:v]{LAYOUT}[v0]"
    for n, (_, (x, y), (start, end)) in enumerate(captions):
        graph += f";[v{n}][{n + 2}:v]overlay={x}:{y}:enable='between(t,{start:.3f},{end:.3f})'[v{n + 1}]"
    graph += f";[v{len(captions)}]fade=t=in:st=0:d={FADE},"
    graph += f"fade=t=out:st={max(seconds - FADE, 0):.3f}:d={FADE},{render.TO_YUV}[out]"
    args += ["-filter_complex", graph, "-map", "[out]", "-map", "1:a", "-t", f"{seconds:.3f}"]
    return args + render.output_args(partial)


def still(clip, at):
    """One vertical frame at `at` seconds, laid out like the video."""
    args = [render.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-ss", f"{at:.3f}"]
    args += ["-i", str(clip), "-filter_complex", f"[0:v]{LAYOUT}", "-frames:v", "1"]
    args += ["-f", "image2pipe", "-c:v", "png", "-"]
    data = _run(args)
    if not data:
        raise render.RenderError(f"取不到录像第 {at} 秒的画面")
    with Image.open(BytesIO(data)) as image:
        return image.convert("RGB")


def video(data, wavs, out, limit=None):
    """Render the video, or only its first `limit` seconds; return its length."""
    clip = Path(data["footage"]["path"])
    scenes = data["scenes"]
    total = round(probe(clip) * SAMPLE_RATE)
    clips = [[render._read(path) for path in row] for row in wavs]
    lengths = [[len(c) // 2 for c in row] for row in clips]
    cues = anchored_timeline(scenes, lengths, total)  # always check the whole video
    seconds = total / SAMPLE_RATE if limit is None else min(limit, total / SAMPLE_RATE)
    out = Path(out)
    partial = out.with_suffix(".part")
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        narration = work / "narration.wav"
        render._write_audio(cues, clips, total, narration)
        captions = []
        for i, (cue, window) in enumerate(zip(cues, caption_windows(cues, lengths, total))):
            if window[0] >= seconds:
                break
            strip, position = visuals.caption(scenes[cue.scene]["lines"][cue.line]["text"])
            png = work / f"caption{i}.png"
            strip.save(png)
            captions.append((png, position, window))
        try:
            _run(command(clip, narration, captions, seconds, partial))
            partial.replace(out)
        finally:
            partial.unlink(missing_ok=True)
    return seconds
