"""Command line: python -m storyteller {doctor,check,build}"""

import argparse
import shutil
import sys
import time
from pathlib import Path

from PIL import Image

from . import config, footage, images, render, script, visuals, voice

DRAFT_SECONDS = 12

ERRORS = (
    config.ConfigError,
    images.ImageError,
    render.RenderError,
    script.ScriptError,
    visuals.VisualError,
    voice.VoiceError,
)


def doctor():
    def genimg():
        if not shutil.which("genimg"):
            raise images.ImageError("找不到 genimg，请运行 ai-env 的 install")

    def font():
        if not visuals.FONT_FILE.is_file():
            raise visuals.VisualError(f"找不到字体：{visuals.FONT_FILE}")

    checks = {
        "ffmpeg": lambda: render.tool("ffmpeg"),
        "genimg": genimg,
        "中文字体": font,
        "Azure 密钥": config.load_speech,
    }
    healthy = True
    for name, probe in checks.items():
        try:
            probe()
            print(f"OK    {name}")
        except ERRORS as exc:
            healthy = False
            print(f"缺少  {name}：{exc}")
    return 0 if healthy else 1


def _check_anchors(data):
    """Problems with scene times against the recording's length (needs ffprobe)."""
    length = footage.probe(data["footage"]["path"])
    scenes, rate = data["scenes"], data.get("rate", "+0%")
    found = []
    for n, scene in enumerate(scenes, 1):
        if scene["at"] >= length:
            found.append(f"分镜 {n}：at {scene['at']} 秒超出录像长度 {length:.1f} 秒")
            continue
        end = scenes[n]["at"] if n < len(scenes) else length
        need = script.scene_seconds(scene["lines"], rate) - script.pause("。", True)
        if scene["at"] + need > end:
            found.append(
                f"分镜 {n}：预计要 {need:.1f} 秒，只有 {end - scene['at']:.1f} 秒，可能念不完"
            )
    return found


def load_checked(video_dir):
    """Load the script, or raise with every problem listed."""
    data = script.load(video_dir)
    problems = script.validate(data)
    if not problems and "footage" in data:
        path = Path(data["footage"]["path"])
        data["footage"]["path"] = str(path if path.is_absolute() else Path(video_dir) / path)
        problems += _check_anchors(data)
    if not problems:
        try:
            visuals.cover(Image.new("RGB", (9, 16)), data["title"])
        except visuals.VisualError as exc:
            problems.append(f"封面标题：{exc}")
        for n, scene in enumerate(data["scenes"], 1):
            if "at" in scene:
                continue
            if scene["visual"]["type"] != "image":
                try:
                    visuals.diagram(scene["visual"])
                except visuals.VisualError as exc:
                    problems.append(f"分镜 {n}：{exc}")
    if problems:
        raise script.ScriptError("稿子需要修改：\n" + "\n".join(f"- {p}" for p in problems))
    return data


def missing_illustrations(data, assets):
    prompts = [
        s["visual"]["prompt"]
        for s in data["scenes"]
        if "visual" in s and s["visual"]["type"] == "image"
    ]
    return sum(
        not images.cache_path(prompt, data["style"], assets).is_file() for prompt in set(prompts)
    )


def describe(scene):
    if "at" in scene:
        return f"录像 {scene['at']} 秒起"
    visual = scene["visual"]
    kind = visual["type"]
    if kind == "image":
        return f"插画：{visual['prompt']}"
    if kind == "keyword":
        return f"大字：{visual['title']}（{visual.get('subtitle', '')}）"
    if kind == "compare":
        sides = [f"{p['title']}（{'、'.join(p['items'])}）" for p in (visual["left"], visual["right"])]
        return f"对比图：{' ↔ '.join(sides)}"
    return f"图解：{visual['title']}（{'、'.join(visual['items'])}）"


def write_readable(data, path):
    """Write script.md, a copy of script.json that is easy to review."""
    links = {s["id"]: s for s in data.get("sources", [])}
    text = f"# {data['title']}\n\n> 由 `check` 自动生成。要改稿请改 `script.json`，或直接告诉 Claude。\n"
    for n, scene in enumerate(data["scenes"], 1):
        text += f"\n## 分镜 {n}\n\n*{describe(scene)}*\n\n"
        text += "".join(f"- {line['text'].replace('\n', '')}\n" for line in scene["lines"])
        if scene.get("sources"):
            text += f"\n来源：{'、'.join(f'[{i}]({links[i]["url"]})' for i in scene['sources'])}\n"
    post = data["post"]
    text += f"\n## 发布文案\n\n**{post['title']}**\n\n{post['caption']}\n\n"
    text += " ".join(post.get("hashtags", [])) + "\n\n## 资料来源\n\n"
    text += "".join(f"- **{s['id']}**：{s.get('claim', '')} {s['url']}\n" for s in links.values())
    path.write_text(text, encoding="utf-8")


def check(video_dir):
    data = load_checked(video_dir)
    write_readable(data, video_dir / "script.md")
    seconds = script.estimate_seconds(data)
    print(f"稿子没有问题：{script.character_count(data)} 字，预计 {seconds:.0f} 秒")
    if "footage" in data:
        return 0
    low, high = script.TARGET_SECONDS
    if not low <= seconds <= high:
        print(f"注意：目标时长是 {low}–{high} 秒")
    print(f"待生成插画：{missing_illustrations(data, video_dir / 'assets')} 张")
    return 0


def write_post(data, path):
    post = data["post"]
    text = f"# {post['title']}\n\n{post['caption']}\n\n{' '.join(post.get('hashtags', []))}\n"
    links = [f"- {s.get('claim', s['id'])}：{s['url']}" for s in data.get("sources", [])]
    if links:
        text += "\n## 资料来源（自用，不必发布）\n\n" + "\n".join(links) + "\n"
    text += "\n发布时记得勾选“AI 生成内容”声明。\n"
    path.write_text(text, encoding="utf-8")


def build(video_dir, draft):
    data = load_checked(video_dir)
    creds = config.load_speech()
    render.tool("ffmpeg")
    assets = video_dir / "assets"

    print("配音……", flush=True)
    wavs = [
        [
            voice.speak(
                line.get("say") or line["text"].replace("\n", ""),
                data["voice"],
                data.get("rate", "+0%"),
                assets,
                creds,
            )
            for line in scene["lines"]
        ]
        for scene in data["scenes"]
    ]

    if "footage" in data:
        return build_footage(data, wavs, video_dir, draft)

    pictures = []
    for n, scene in enumerate(data["scenes"], 1):
        visual = scene["visual"]
        if visual["type"] != "image":
            pictures.append(None)
        elif draft:
            pictures.append(visuals.placeholder(visual["prompt"], images.SOURCE_SIZE))
        else:
            print(f"插画：分镜 {n}……", flush=True)
            try:
                path = images.illustration(visual["prompt"], data["style"], assets)
            except images.ImageError as exc:
                raise images.ImageError(f"分镜 {n}：{exc}") from None
            with Image.open(path) as image:
                pictures.append(image.convert("RGB"))

    print("合成视频……", flush=True)
    out = video_dir / ("draft.mp4" if draft else "final.mp4")
    seconds = render.video(data["scenes"], wavs, pictures, out)
    if not draft:
        first = next((p for p in pictures if p is not None), None)
        if first is None:
            first = Image.new("RGB", images.SOURCE_SIZE, visuals.NAVY)
        visuals.cover(first, data["title"]).save(video_dir / "cover.png")
        write_post(data, video_dir / "post.md")
    print(f"完成：{out}（{seconds:.1f} 秒）")
    return 0


def build_footage(data, wavs, video_dir, draft):
    print("合成视频……", flush=True)
    out = video_dir / ("draft.mp4" if draft else "final.mp4")
    began = time.monotonic()
    seconds = footage.video(data, wavs, out, limit=DRAFT_SECONDS if draft else None)
    took = time.monotonic() - began
    if draft:
        whole = footage.probe(data["footage"]["path"])
        print(f"合成用时 {took:.0f} 秒；整片 {whole:.0f} 秒，估计要 {took * whole / seconds / 60:.1f} 分钟")
    else:
        picture = footage.still(data["footage"]["path"], data["footage"].get("cover_at", 0))
        visuals.cover(picture, data["title"]).save(video_dir / "cover.png")
        write_post(data, video_dir / "post.md")
    print(f"完成：{out}（{seconds:.1f} 秒）")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="storyteller")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="检查需要的工具")
    commands.add_parser("check", help="检查稿子，不联网").add_argument("video", type=Path)
    builder = commands.add_parser("build", help="生成视频")
    builder.add_argument("video", type=Path)
    builder.add_argument("--draft", action="store_true", help="用占位图代替插画")
    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            return doctor()
        if args.command == "check":
            return check(args.video)
        return build(args.video, args.draft)
    except ERRORS as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
