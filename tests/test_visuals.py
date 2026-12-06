import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from storyteller import images, visuals

DIAGRAMS = [
    {"type": "keyword", "title": "第一性原理", "subtitle": "从最基本的事实开始"},
    {"type": "breakdown", "title": "火箭", "items": ["航空级铝合金", "钛", "铜", "碳纤维", "燃料", "人工"]},
    {
        "type": "compare",
        "left": {"title": "类比思考", "items": ["别人怎么做", "我改一点点"]},
        "right": {"title": "第一性原理", "items": ["事实是什么", "从头推导"]},
    },
    {"type": "steps", "title": "三步练习", "items": ["写下你的假设", "找出真正的事实", "重新组合", "动手试"]},
]


def drawn_box(image):
    return ImageChops.difference(image, Image.new("RGB", image.size, visuals.NAVY)).getbbox()


class DiagramTest(unittest.TestCase):
    def test_every_diagram_stays_inside_the_safe_area(self):
        for visual in DIAGRAMS:
            with self.subTest(visual["type"]):
                image = visuals.diagram(visual)
                self.assertEqual(image.size, (1080, 1920))
                left, top, right, bottom = drawn_box(image)
                self.assertGreaterEqual(left, 60)
                self.assertLessEqual(right, 1020)
                self.assertGreaterEqual(top, 200)
                self.assertLessEqual(bottom, visuals.CAPTION_TOP)

    def test_show_reveals_items_one_by_one(self):
        for visual in DIAGRAMS:
            with self.subTest(visual["type"]):
                none = visuals.diagram(visual, 0)
                one = visuals.diagram(visual, 1)
                self.assertIsNotNone(ImageChops.difference(none, one).getbbox())

    def test_text_that_cannot_fit_is_an_error(self):
        with self.assertRaises(visuals.VisualError):
            visuals.diagram({"type": "breakdown", "title": "火箭", "items": ["很长" * 20]})


class CaptionTest(unittest.TestCase):
    def test_two_full_rows_fit_on_screen(self):
        strip, (x, y) = visuals.caption("字" * 28)
        self.assertGreaterEqual(x, 60)
        self.assertLessEqual(x + strip.width, 1020)
        self.assertGreaterEqual(y, visuals.CAPTION_TOP)
        self.assertLessEqual(y + strip.height, 1560)


class CoverTest(unittest.TestCase):
    def test_cover_size(self):
        base = Image.new("RGB", (1188, 2112), "white")
        self.assertEqual(visuals.cover(base, "什么是第一性原理").size, (1080, 1920))


class FakeGenimg:
    def __init__(self, size=(941, 1672), code=0):
        self.size, self.code, self.calls = size, code, []

    def __call__(self, command, **kwargs):
        prompt = Path(command[command.index("--prompt-file") + 1]).read_text(encoding="utf-8")
        self.calls.append((command, prompt))
        if self.code == 0:
            Image.new("RGB", self.size, "red").save(command[command.index("--out") + 1])
        return subprocess.CompletedProcess(command, self.code, "", "quota used up")


class IllustrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_command_and_cache(self):
        run = FakeGenimg()
        first = images.illustration("火箭", "扁平插画", self.dir, run=run)
        self.assertEqual(first, images.illustration("火箭", "扁平插画", self.dir, run=run))
        self.assertEqual(len(run.calls), 1)
        command, prompt = run.calls[0]
        self.assertEqual(command[command.index("--provider") + 1], "codex")
        self.assertEqual(command[command.index("--aspect") + 1], "9:16")
        self.assertIn("火箭", prompt)
        self.assertIn("扁平插画", prompt)

    def test_square_image_is_cropped(self):
        path = images.illustration("火箭", "x", self.dir, run=FakeGenimg((1000, 1000)))
        with Image.open(path) as image:
            self.assertEqual(image.size, images.SOURCE_SIZE)

    def test_failure_leaves_no_files(self):
        with self.assertRaises(images.ImageError) as caught:
            images.illustration("火箭", "x", self.dir, run=FakeGenimg(code=1))
        self.assertIn("quota used up", str(caught.exception))
        self.assertEqual(list(self.dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
