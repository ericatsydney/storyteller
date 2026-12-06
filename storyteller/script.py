"""Load and check script.json. Nothing here uses the network."""

import json
import re
from pathlib import Path

ROW_CHARS = 14
CHARS_PER_SECOND = 4.7  # measured on the Xiaoxiao voice, punctuation included
TARGET_SECONDS = (105, 135)
POST_TITLE_LIMIT = 20  # Xiaohongshu

PUNCTUATION = "，。！？；：、,.!?;:”’）》…"
DROPPED_AT_ROW_END = "，。；、：,;"

# visual type -> required fields
VISUALS = {
    "image": {"prompt": str},
    "keyword": {"title": str},
    "breakdown": {"title": str, "items": list},
    "compare": {"left": dict, "right": dict},
    "steps": {"title": str, "items": list},
}
MAX_ITEMS = {"breakdown": 6, "steps": 4}


class ScriptError(Exception):
    pass


def load(video_dir):
    path = Path(video_dir) / "script.json"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ScriptError(f"找不到稿子：{path}") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ScriptError(f"{path} 格式有误：{exc}") from None


def _rows_fit(rows):
    return all(0 < len(row) <= ROW_CHARS for row in rows)


def wrap_caption(text):
    """Split one caption into at most two rows, or raise ValueError."""

    def clean(row):
        return row.strip().rstrip(DROPPED_AT_ROW_END)

    if "\n" in text:
        rows = [clean(row) for row in text.split("\n")]
        if len(rows) == 2 and _rows_fit(rows):
            return rows
        raise ValueError("手动换行后每行须为 1–14 个字，且最多两行")

    whole = clean(text)
    if _rows_fit([whole]):
        return [whole]

    best = None
    for i in range(1, len(whole)):
        before, after = whole[i - 1], whole[i]
        if after in PUNCTUATION or re.fullmatch(r"[A-Za-z0-9.%]{2}", before + after):
            continue
        rows = [clean(whole[:i]), clean(whole[i:])]
        if _rows_fit(rows):
            score = (before not in PUNCTUATION, abs(len(rows[0]) - len(rows[1])))
            if best is None or score < best[0]:
                best = (score, rows)
    if best is None:
        raise ValueError("字幕放不进两行（每行最多 14 个字），请拆成两句")
    return best[1]


def item_count(visual):
    """How many parts of a diagram can be revealed one by one."""
    kind = visual["type"]
    if kind == "keyword":
        return 1 if visual.get("subtitle") else 0
    if kind == "compare":
        return 2
    return len(visual.get("items", []))


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _check_visual(visual):
    if not isinstance(visual, dict) or visual.get("type") not in VISUALS:
        kind = visual.get("type") if isinstance(visual, dict) else visual
        return [f"未知画面类型 {kind!r}"]
    kind = visual["type"]
    found = []
    for name, expected in VISUALS[kind].items():
        if not isinstance(visual.get(name), expected) or not visual[name]:
            found.append(f"{kind} 画面缺少 {name}")
    if found:
        return found
    if kind in MAX_ITEMS:
        items = visual["items"]
        if len(items) > MAX_ITEMS[kind] or not all(_text(i) for i in items):
            found.append(f"{kind} 的 items 须为 1–{MAX_ITEMS[kind]} 条文字")
    if kind == "compare":
        for side in ("left", "right"):
            part = visual[side]
            items = part.get("items")
            if not _text(part.get("title")) or not isinstance(items, list) or not items:
                found.append(f"compare 的 {side} 需要 title 和 items")
            elif len(items) > 4 or not all(_text(i) for i in items):
                found.append(f"compare 的 {side}.items 须为 1–4 条文字")
    return found


def _check_line(line, visual_ok, visual):
    if not isinstance(line, dict) or not _text(line.get("text")):
        return ["缺少 text"]
    found = []
    try:
        wrap_caption(line["text"])
    except ValueError as exc:
        found.append(str(exc))
    if "say" in line and not _text(line["say"]):
        found.append("say 不能为空")
    if "show" in line and visual_ok:
        show, most = line["show"], item_count(visual)
        if type(show) is not int or not 0 <= show <= most:
            found.append(f"show 须为 0–{most} 的整数")
    return found


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _check_footage(footage):
    if not isinstance(footage, dict):
        return ["footage 须为对象，至少包含 path"]
    found = []
    if not _text(footage.get("path")):
        found.append("footage 缺少 path")
    if "cover_at" in footage and not _number(footage["cover_at"]):
        found.append("footage.cover_at 须为不小于 0 的秒数")
    return found


def _check_anchor(scene, previous):
    """Problems with a footage scene's `at`, given the previous scene's `at`."""
    if "visual" in scene:
        return ["录像稿的分镜不能有 visual"]
    at = scene.get("at")
    if not _number(at):
        return ["at 须为不小于 0 的秒数"]
    if previous is not None and at <= previous:
        return [f"at 须大于上一个分镜的 {previous} 秒"]
    return []


def validate(data):
    """Return every problem found, each with its position."""
    if not isinstance(data, dict):
        return ["稿子最外层须为对象"]
    has_footage = "footage" in data
    required = ("title", "voice") if has_footage else ("title", "voice", "style")
    found = [f"缺少 {name}" for name in required if not _text(data.get(name))]
    if has_footage:
        found += _check_footage(data["footage"])
    if not re.fullmatch(r"[+-]\d{1,2}%", str(data.get("rate", "+0%"))):
        found.append("rate 须为 +5% 或 -5% 这样的格式")

    sources = data.get("sources", [])
    if not isinstance(sources, list):
        found.append("sources 须为列表")
        sources = []
    known = set()
    for source in sources:
        if not isinstance(source, dict) or not _text(source.get("id")):
            found.append("有来源缺少 id")
            continue
        known.add(source["id"])
        if not re.match(r"https?://", str(source.get("url", ""))):
            found.append(f"来源 {source['id']} 缺少链接")

    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return found + ["scenes 须为非空列表"]
    previous_at = None
    for n, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            found.append(f"分镜 {n}：格式有误")
            continue
        visual = scene.get("visual")
        if has_footage:
            visual_problems = _check_anchor(scene, previous_at)
            if _number(scene.get("at")):
                previous_at = scene["at"]
        else:
            visual_problems = _check_visual(visual)
            if "at" in scene:
                visual_problems.append("只有录像稿（有 footage）的分镜才能写 at")
        found += [f"分镜 {n}：{p}" for p in visual_problems]
        lines = scene.get("lines")
        if not isinstance(lines, list) or not lines:
            found.append(f"分镜 {n}：没有台词")
            continue
        for m, line in enumerate(lines, 1):
            found += [
                f"分镜 {n} 第 {m} 句：{p}" for p in _check_line(line, not visual_problems, visual)
            ]
        refs = scene.get("sources", [])
        for ref in refs if isinstance(refs, list) else [refs]:
            if ref not in known:
                found.append(f"分镜 {n}：来源 {ref} 不存在")

    post = data.get("post")
    if not isinstance(post, dict) or not _text(post.get("title")) or not _text(post.get("caption")):
        found.append("post 需要 title 和 caption")
    elif len(post["title"]) > POST_TITLE_LIMIT:
        found.append(f"发布标题有 {len(post['title'])} 个字，最多 {POST_TITLE_LIMIT} 个")
    if isinstance(post, dict):
        tags = post.get("hashtags", [])
        if not isinstance(tags, list) or not all(_text(tag) for tag in tags):
            found.append("post.hashtags 须为文字列表")
    return found


def pause(text, last_in_scene):
    """Seconds of silence after a line."""
    if last_in_scene:
        return 0.5
    return 0.3 if text.rstrip()[-1] in "。？！?!…" else 0.12


def _speed(rate):
    return 1 + int(str(rate).rstrip("%")) / 100


def scene_seconds(lines, rate):
    """Estimated length of one scene, pauses included."""
    seconds = 0.0
    for n, line in enumerate(lines):
        seconds += len(line["text"].replace("\n", "")) / CHARS_PER_SECOND / _speed(rate)
        seconds += pause(line["text"], n == len(lines) - 1)
    return seconds


def character_count(data):
    return sum(len(line["text"].replace("\n", "")) for s in data["scenes"] for line in s["lines"])


def estimate_seconds(data):
    return character_count(data) / CHARS_PER_SECOND / _speed(data.get("rate", "+0%"))
