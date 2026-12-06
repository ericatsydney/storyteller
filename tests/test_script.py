import copy
import json
import tempfile
import unittest
from pathlib import Path

from storyteller import script

GOOD = {
    "title": "什么是第一性原理",
    "voice": "zh-CN-XiaoxiaoNeural",
    "rate": "+0%",
    "style": "扁平插画",
    "scenes": [
        {
            "visual": {"type": "image", "prompt": "一枚火箭"},
            "lines": [{"text": "火箭为什么这么贵？"}],
            "sources": ["s1"],
        },
        {
            "visual": {"type": "breakdown", "title": "火箭", "items": ["铝", "钛"]},
            "lines": [{"text": "先把它拆开。", "show": 1}, {"text": "再看每一块。"}],
        },
    ],
    "sources": [{"id": "s1", "claim": "材料成本", "url": "https://example.com"}],
    "post": {"title": "第一性原理", "caption": "正文", "hashtags": ["#思维"]},
}


class ValidateTest(unittest.TestCase):
    def problems(self, change):
        data = copy.deepcopy(GOOD)
        change(data)
        return script.validate(data)

    def assertProblem(self, change, *parts):
        found = self.problems(change)
        self.assertTrue(
            any(all(p in item for p in parts) for item in found), f"{parts} not in {found}"
        )

    def test_good_script_has_no_problems(self):
        self.assertEqual(script.validate(GOOD), [])

    def test_line_too_long_names_its_position(self):
        self.assertProblem(
            lambda d: d["scenes"][1]["lines"][0].update(text="字" * 29), "分镜 2", "第 1 句"
        )

    def test_scene_without_lines(self):
        self.assertProblem(lambda d: d["scenes"][0].update(lines=[]), "分镜 1")

    def test_unknown_visual_type(self):
        self.assertProblem(lambda d: d["scenes"][0].update(visual={"type": "video"}), "分镜 1", "video")

    def test_visual_missing_field(self):
        self.assertProblem(lambda d: d["scenes"][0].update(visual={"type": "image"}), "分镜 1", "prompt")

    def test_unknown_source(self):
        self.assertProblem(lambda d: d["scenes"][0].update(sources=["nope"]), "分镜 1", "nope")

    def test_source_without_link(self):
        self.assertProblem(lambda d: d["sources"][0].update(url=""), "s1")

    def test_show_beyond_item_count(self):
        self.assertProblem(
            lambda d: d["scenes"][1]["lines"][0].update(show=3), "分镜 2", "第 1 句", "show"
        )

    def test_post_title_over_20_characters(self):
        self.assertProblem(lambda d: d["post"].update(title="字" * 21), "20")

    def test_bad_hashtags_and_sources(self):
        self.assertProblem(lambda d: d["post"].update(hashtags=None), "hashtags")
        self.assertProblem(lambda d: d.update(sources={"id": "s1"}), "sources")

    def test_wrong_types_are_reported_not_raised(self):
        for bad in ([], {}, {"scenes": "x"}, {"scenes": [1]}, {"scenes": [{"lines": ["a"]}]}):
            self.assertTrue(script.validate(bad), bad)


FOOTAGE = {
    "title": "我的 GP02",
    "voice": "zh-CN-XiaoxiaoNeural",
    "footage": {"path": "clip.mov", "cover_at": 80},
    "scenes": [
        {"at": 0, "lines": [{"text": "第一句。"}]},
        {"at": 12.5, "lines": [{"text": "第二句，"}, {"text": "第三句。"}]},
    ],
    "post": {"title": "GP02", "caption": "正文"},
}


class FootageValidateTest(unittest.TestCase):
    def problems(self, change):
        data = copy.deepcopy(FOOTAGE)
        change(data)
        return script.validate(data)

    def assertProblem(self, change, *parts):
        found = self.problems(change)
        self.assertTrue(
            any(all(p in item for p in parts) for item in found), f"{parts} not in {found}"
        )

    def test_good_footage_script_needs_no_style_or_visual(self):
        self.assertEqual(script.validate(FOOTAGE), [])

    def test_style_still_required_without_footage(self):
        data = copy.deepcopy(GOOD)
        del data["style"]
        self.assertIn("缺少 style", script.validate(data))

    def test_missing_path(self):
        self.assertProblem(lambda d: d["footage"].pop("path"), "footage", "path")

    def test_footage_must_be_an_object(self):
        self.assertProblem(lambda d: d.update(footage="clip.mov"), "footage")

    def test_cover_at_must_be_a_number(self):
        self.assertProblem(lambda d: d["footage"].update(cover_at="80"), "cover_at")
        self.assertProblem(lambda d: d["footage"].update(cover_at=True), "cover_at")
        self.assertProblem(lambda d: d["footage"].update(cover_at=-1), "cover_at")

    def test_scene_needs_at(self):
        self.assertProblem(lambda d: d["scenes"][1].pop("at"), "分镜 2", "at")

    def test_at_must_increase(self):
        self.assertProblem(lambda d: d["scenes"][1].update(at=0), "分镜 2", "at")

    def test_at_must_not_be_negative(self):
        self.assertProblem(lambda d: d["scenes"][0].update(at=-1), "分镜 1", "at")

    def test_at_must_be_a_number(self):
        self.assertProblem(lambda d: d["scenes"][1].update(at="12"), "分镜 2", "at")

    def test_visual_not_allowed_with_footage(self):
        self.assertProblem(
            lambda d: d["scenes"][0].update(visual={"type": "image", "prompt": "x"}),
            "分镜 1",
            "visual",
        )

    def test_at_not_allowed_without_footage(self):
        data = copy.deepcopy(GOOD)
        data["scenes"][0]["at"] = 0
        self.assertTrue(any("at" in p for p in script.validate(data)))


class SceneSecondsTest(unittest.TestCase):
    def test_counts_characters_and_pauses(self):
        lines = [{"text": "一二三四五。"}, {"text": "六七八九十"}]
        # 11 characters (punctuation counts) at 4.7 per second, 0.3 s after the full stop, 0.5 s at the end
        self.assertAlmostEqual(script.scene_seconds(lines, "+0%"), 11 / 4.7 + 0.3 + 0.5)

    def test_faster_rate_is_shorter(self):
        lines = [{"text": "一二三四五六七八九十"}]
        self.assertLess(script.scene_seconds(lines, "+10%"), script.scene_seconds(lines, "+0%"))


class LoadTest(unittest.TestCase):
    def test_load_reports_broken_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "script.json").write_text("{oops", encoding="utf-8")
            with self.assertRaises(script.ScriptError):
                script.load(Path(tmp))

    def test_load_reads_chinese(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "script.json").write_text(
                json.dumps(GOOD, ensure_ascii=False), encoding="utf-8"
            )
            self.assertEqual(script.load(Path(tmp))["title"], "什么是第一性原理")


class WrapTest(unittest.TestCase):
    def test_short_text_is_one_row_without_trailing_stop(self):
        self.assertEqual(script.wrap_caption("先把它拆开。"), ["先把它拆开"])

    def test_question_mark_is_kept(self):
        self.assertEqual(script.wrap_caption("为什么？"), ["为什么？"])

    def test_breaks_after_punctuation(self):
        self.assertEqual(
            script.wrap_caption("因为他没有先问别人，而是先问自己。"),
            ["因为他没有先问别人", "而是先问自己"],
        )

    def test_never_splits_latin_words_or_numbers(self):
        for row in script.wrap_caption("他在二零零二年创办了SpaceX这家公司"):
            self.assertLessEqual(len(row), 14)
        self.assertTrue(
            any("SpaceX" in r for r in script.wrap_caption("他在二零零二年创办了SpaceX这家公司"))
        )

    def test_manual_break(self):
        self.assertEqual(script.wrap_caption("把问题拆开\n再重新组合"), ["把问题拆开", "再重新组合"])

    def test_too_long_raises(self):
        with self.assertRaises(ValueError):
            script.wrap_caption("字" * 29)


class EstimateTest(unittest.TestCase):
    def test_470_characters_take_about_100_seconds(self):
        data = copy.deepcopy(GOOD)
        data["scenes"] = [{"lines": [{"text": "字" * 10}] * 47}]
        self.assertAlmostEqual(script.estimate_seconds(data), 100, delta=1)


if __name__ == "__main__":
    unittest.main()
