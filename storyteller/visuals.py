"""Draw diagrams, captions, placeholders and the cover with Pillow."""

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .script import item_count, wrap_caption

WIDTH, HEIGHT = 1080, 1920
FONT_FILE = Path("C:/Windows/Fonts/msyhbd.ttc")

NAVY = (3, 24, 52)
PANEL = (16, 48, 88)
ORANGE = (232, 126, 44)
CREAM = (243, 226, 200)
MUTED = (150, 168, 194)

LEFT, RIGHT = 90, 990
CAPTION_TOP = 1300  # diagrams end above this; platform buttons sit below the captions
CAPTION_MIDDLE = 1420
CAPTION_SIZE = 60
MIN_SIZE = 40


class VisualError(Exception):
    pass


@lru_cache
def _font(size):
    try:
        return ImageFont.truetype(str(FONT_FILE), size)
    except OSError:
        raise VisualError(f"找不到字体：{FONT_FILE}") from None


def _fit(text, width, size):
    """The largest font up to `size` that keeps the text inside `width`."""
    while size >= MIN_SIZE:
        font = _font(size)
        if font.getlength(text) <= width:
            return font
        size -= 2
    raise VisualError(f"文字太长，放不下：{text}")


def _box(draw, area, text, size, fill, colour):
    x0, y0, x1, y1 = area
    draw.rounded_rectangle(area, 28, fill=fill)
    font = _fit(text, x1 - x0 - 50, size)
    draw.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=font, fill=colour, anchor="mm")


def _keyword(draw, visual, show):
    font = _fit(visual["title"], RIGHT - LEFT, 170)
    draw.text((WIDTH / 2, 680), visual["title"], font=font, fill=CREAM, anchor="mm")
    draw.rounded_rectangle((WIDTH / 2 - 90, 820, WIDTH / 2 + 90, 832), 6, fill=ORANGE)
    if visual.get("subtitle"):
        font = _fit(visual["subtitle"], RIGHT - LEFT, 64)
        if show:
            draw.text((WIDTH / 2, 920), visual["subtitle"], font=font, fill=MUTED, anchor="mm")


def _breakdown(draw, visual, show):
    items = visual["items"]
    _box(draw, (290, 280, 790, 450), visual["title"], 96, ORANGE, NAVY)
    for i, item in enumerate(items):
        row, column = divmod(i, 2)
        x = LEFT + column * 470
        if i == len(items) - 1 and column == 0:
            x = (WIDTH - 430) // 2  # centre a lone last item
        y = 590 + row * 220
        _fit(item, 380, 68)  # report long text even while it is hidden
        if i < show:
            if row == 0:
                draw.line((WIDTH / 2, 450, WIDTH / 2, 520), fill=MUTED, width=6)
                draw.line((WIDTH / 2, 520, x + 215, 520), fill=MUTED, width=6)
                draw.line((x + 215, 520, x + 215, y), fill=MUTED, width=6)
            _box(draw, (x, y, x + 430, y + 180), item, 68, PANEL, CREAM)


def _compare(draw, visual, show):
    for i, (side, colour) in enumerate((("left", MUTED), ("right", ORANGE))):
        part, top = visual[side], 250 + i * 520
        title_font = _fit(part["title"], 780, 80)
        item_fonts = [_fit(item, 740, 64) for item in part["items"]]
        gap = 300 / len(item_fonts)
        if i >= show:
            continue
        draw.rounded_rectangle((LEFT, top, RIGHT, top + 480), 28, fill=PANEL)
        draw.rounded_rectangle((LEFT, top, LEFT + 16, top + 480), 8, fill=colour)
        draw.text((LEFT + 60, top + 85), part["title"], font=title_font, fill=colour, anchor="lm")
        for n, (item, font) in enumerate(zip(part["items"], item_fonts)):
            y = top + 155 + gap * (n + 0.5)
            draw.ellipse((LEFT + 62, y - 8, LEFT + 78, y + 8), fill=colour)
            draw.text((LEFT + 105, y), item, font=font, fill=CREAM, anchor="lm")


def _steps(draw, visual, show):
    font = _fit(visual["title"], RIGHT - LEFT, 92)
    draw.text((WIDTH / 2, 320), visual["title"], font=font, fill=CREAM, anchor="mm")
    for i, item in enumerate(visual["items"]):
        top = 440 + i * 205
        font = _fit(item, 700, 64)
        if i < show:
            draw.rounded_rectangle((LEFT, top, RIGHT, top + 175), 28, fill=PANEL)
            draw.ellipse((LEFT + 32, top + 37, LEFT + 132, top + 137), fill=ORANGE)
            draw.text((LEFT + 82, top + 87), str(i + 1), font=_font(60), fill=NAVY, anchor="mm")
            draw.text((LEFT + 170, top + 87), item, font=font, fill=CREAM, anchor="lm")


_DRAW = {"keyword": _keyword, "breakdown": _breakdown, "compare": _compare, "steps": _steps}


def diagram(visual, show=None):
    """Draw a diagram with its first `show` parts visible (all by default)."""
    image = Image.new("RGB", (WIDTH, HEIGHT), NAVY)
    _DRAW[visual["type"]](
        ImageDraw.Draw(image), visual, item_count(visual) if show is None else show
    )
    return image


def caption(text):
    """Return the caption strip and the position to paste it at."""
    rows = wrap_caption(text)
    font = _font(CAPTION_SIZE)
    width = int(max(font.getlength(row) for row in rows)) + 56
    height = len(rows) * 84 + 36
    strip = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip)
    draw.rounded_rectangle((0, 0, width - 1, height - 1), 24, fill=(*NAVY, 190))
    for i, row in enumerate(rows):
        draw.text((width / 2, 18 + 42 + i * 84), row, font=font, fill="white", anchor="mm")
    return strip, ((WIDTH - width) // 2, CAPTION_MIDDLE - height // 2)


def placeholder(prompt, size):
    """Stand-in for an illustration in draft videos."""
    image = Image.new("RGB", size, PANEL)
    draw = ImageDraw.Draw(image)
    x, font = size[0] / 2, _font(52)
    draw.text((x, 420), "插画占位", font=_font(80), fill=ORANGE, anchor="mm")
    rows = [prompt[i : i + 15] for i in range(0, min(len(prompt), 135), 15)]
    for i, row in enumerate(rows):
        draw.text((x, 560 + i * 76), row, font=font, fill=MUTED, anchor="mm")
    return image


def cover(picture, title):
    image = ImageOps.fit(picture.convert("RGB"), (WIDTH, HEIGHT))
    shade = Image.new("RGBA", (WIDTH, HEIGHT - 1180), (*NAVY, 215))
    image.paste(shade, (0, 1180), shade)
    draw = ImageDraw.Draw(image)
    draw.text((WIDTH / 2, 1380), title, font=_fit(title, RIGHT - LEFT, 130), fill=CREAM, anchor="mm")
    draw.rounded_rectangle((WIDTH / 2 - 90, 1490, WIDTH / 2 + 90, 1502), 6, fill=ORANGE)
    return image
