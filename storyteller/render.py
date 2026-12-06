"""Turn narration, pictures and diagrams into an MP4.

Frames are drawn in Python and piped to FFmpeg, so every caption and picture
change lands on a frame computed from the exact audio position.
"""

import contextlib
import os
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import script, visuals
from .voice import SAMPLE_RATE

FPS = 30
ZOOM = 0.1
FADE_FRAMES = 8


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class Cue:
    scene: int
    line: int
    start: int  # audio sample where the line starts

    @property
    def frame(self):
        return round(self.start * FPS / SAMPLE_RATE)


def tool(name):
    """Find ffmpeg/ffprobe, including a winget install this shell has not picked up yet."""
    found = shutil.which(name)
    if not found:
        packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
        found = next(packages.glob(f"Gyan.FFmpeg*/*/bin/{name}.exe"), None)
    if not found:
        raise RenderError(f"找不到 {name}，请先安装：winget install Gyan.FFmpeg")
    return str(found)


def timeline(scenes, lengths):
    """Place every line; `lengths` holds each line's audio length in samples."""
    cues, position = [], 0
    for s, scene in enumerate(scenes):
        for n, line in enumerate(scene["lines"]):
            cues.append(Cue(s, n, position))
            pause = script.pause(line["text"], n == len(scene["lines"]) - 1)
            position += lengths[s][n] + round(pause * SAMPLE_RATE)
    position += SAMPLE_RATE // 2  # a short hold at the end
    samples_per_frame = SAMPLE_RATE // FPS
    return cues, -(-position // samples_per_frame) * samples_per_frame


def _read(path):
    with wave.open(str(path)) as wav:
        return wav.readframes(wav.getnframes())


def _write_audio(cues, clips, total, path):
    audio = bytearray(total * 2)
    for cue in cues:
        clip = clips[cue.scene][cue.line]
        audio[cue.start * 2 : cue.start * 2 + len(clip)] = clip
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(audio)


def _zoomed(picture, progress, zoom_in):
    scale = 1 + ZOOM * (progress if zoom_in else 1 - progress)
    width, height = picture.width / scale, picture.height / scale
    x, y = (picture.width - width) / 2, (picture.height - height) / 2
    size = (visuals.WIDTH, visuals.HEIGHT)
    return picture.resize(size, Image.Resampling.BILINEAR, box=(x, y, x + width, y + height))


def frames(scenes, pictures, cues, total_frames):
    """Yield every video frame as raw RGB bytes."""
    scene_start = {}
    for cue in cues:
        scene_start.setdefault(cue.scene, cue.frame)
    previous = None  # last diagram state, for the fade
    for i, cue in enumerate(cues):
        end = cues[i + 1].frame if i + 1 < len(cues) else total_frames
        scene = scenes[cue.scene]
        line = scene["lines"][cue.line]
        strip, position = visuals.caption(line["text"])

        def finish(image):
            image.paste(strip, position, strip)
            return image.tobytes()

        picture = pictures[cue.scene]
        if picture is not None:
            first = scene_start[cue.scene]
            length = scene_start.get(cue.scene + 1, total_frames) - first
            for frame in range(cue.frame, end):
                yield finish(_zoomed(picture, (frame - first) / length, cue.scene % 2 == 0))
            previous = None
            continue

        state = visuals.diagram(scene["visual"], line.get("show"))
        fade = FADE_FRAMES if previous is not None and cue.line > 0 else 0
        for step in range(min(fade, end - cue.frame)):
            yield finish(Image.blend(previous, state, (step + 1) / (fade + 1)))
        still = finish(state.copy())
        for _ in range(cue.frame + fade, end):
            yield still
        previous = state


TO_YUV = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"


def output_args(partial):
    """Encoder settings shared by every video this tool writes."""
    args = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "20"]
    args += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    return args + ["-movflags", "+faststart", "-f", "mp4", str(partial)]


def encode(frame_source, audio, out):
    """Write the MP4, replacing `out` only when FFmpeg succeeds."""
    out = Path(out)
    partial = out.with_suffix(".part")
    command = [tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{visuals.WIDTH}x{visuals.HEIGHT}"]
    command += ["-r", str(FPS), "-i", "-", "-i", str(audio), "-map", "0:v", "-map", "1:a"]
    command += ["-vf", TO_YUV] + output_args(partial)
    try:
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=log)
            try:
                for frame in frame_source:
                    try:
                        process.stdin.write(frame)
                    except OSError:
                        break  # FFmpeg stopped early; its exit code and log say why
            except BaseException:
                process.kill()
                raise
            finally:
                with contextlib.suppress(OSError):
                    process.stdin.close()
                process.wait()
            if process.returncode:
                log.seek(0)
                raise RenderError("FFmpeg 失败：" + log.read().decode("utf-8", "replace")[-1500:])
        os.replace(partial, out)
    finally:
        partial.unlink(missing_ok=True)


def video(scenes, wavs, pictures, out):
    """Render the whole video and return its length in seconds."""
    clips = [[_read(path) for path in row] for row in wavs]
    cues, total = timeline(scenes, [[len(clip) // 2 for clip in row] for row in clips])
    total_frames = total * FPS // SAMPLE_RATE
    with tempfile.TemporaryDirectory() as work:
        audio = Path(work) / "narration.wav"
        _write_audio(cues, clips, total, audio)
        encode(frames(scenes, pictures, cues, total_frames), audio, out)
    return total / SAMPLE_RATE
