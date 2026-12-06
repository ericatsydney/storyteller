import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from storyteller import __main__ as cli
from storyteller import config, footage, images, render
from tests.test_render import tone
from tests.test_script import FOOTAGE, GOOD


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.wav = tone(self.dir / "voice.wav", 0.3)
        picture = self.dir / "picture.png"
        Image.new("RGB", images.SOURCE_SIZE, "teal").save(picture)

        self.speak = self.patch(cli.voice, "speak", return_value=self.wav)
        self.draw = self.patch(cli.images, "illustration", return_value=picture)
        self.patch(cli.config, "load_speech", return_value=config.Speech("k", "eastasia"))
        self.write(GOOD)

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def write(self, data):
        (self.dir / "script.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main([*args, str(self.dir)])
        return code, out.getvalue()

    def test_check_reports_length_without_spending_anything(self):
        code, out = self.run_cli("check")
        self.assertEqual(code, 0, out)
        self.assertIn("预计", out)
        self.speak.assert_not_called()
        self.draw.assert_not_called()

    def test_check_writes_a_readable_copy_of_the_script(self):
        self.run_cli("check")
        text = (self.dir / "script.md").read_text(encoding="utf-8")
        for part in ("火箭为什么这么贵？", "一枚火箭", "铝、钛", "https://example.com"):
            self.assertIn(part, text)

    def test_check_finds_diagram_text_that_does_not_fit(self):
        data = copy.deepcopy(GOOD)
        data["scenes"][1]["visual"]["items"] = ["很长" * 20]
        self.write(data)
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("分镜 2", out)

    def test_check_finds_a_title_too_long_for_the_cover(self):
        self.write({**GOOD, "title": "字" * 25})
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("封面", out)

    def test_build_stops_before_spending_on_a_bad_script(self):
        data = copy.deepcopy(GOOD)
        data["scenes"][0]["lines"] = []
        self.write(data)
        code, _ = self.run_cli("build")
        self.assertEqual(code, 1)
        self.speak.assert_not_called()
        self.draw.assert_not_called()

    def test_draft_makes_a_video_without_illustrations(self):
        code, out = self.run_cli("build", "--draft")
        self.assertEqual(code, 0, out)
        self.draw.assert_not_called()
        self.assertTrue((self.dir / "draft.mp4").is_file())
        self.assertFalse((self.dir / "final.mp4").exists())

    def test_build_writes_video_cover_and_post(self):
        code, out = self.run_cli("build")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.draw.call_count, 1)
        for name in ("final.mp4", "cover.png", "post.md"):
            self.assertTrue((self.dir / name).is_file(), name)
        self.assertIn("#思维", (self.dir / "post.md").read_text(encoding="utf-8"))

    def test_say_is_spoken_instead_of_text(self):
        data = copy.deepcopy(GOOD)
        data["scenes"][0]["lines"][0]["say"] = "读音"
        self.write(data)
        self.run_cli("build", "--draft")
        self.assertEqual(self.speak.call_args_list[0].args[0], "读音")

    def test_illustration_failure_names_the_scene(self):
        self.draw.side_effect = images.ImageError("额度用完")
        code, out = self.run_cli("build")
        self.assertEqual(code, 1)
        self.assertIn("分镜 1", out)



class FootageCliTest(CliTest):
    def setUp(self):
        super().setUp()
        self.write(FOOTAGE)
        self.probe = self.patch(cli.footage, "probe", return_value=83.0)
        self.still = self.patch(
            cli.footage, "still", return_value=Image.new("RGB", (1080, 1920), "grey")
        )

        def fake_video(data, wavs, out, limit=None):
            Path(out).write_bytes(b"video")
            return limit or 83.0

        self.video = self.patch(cli.footage, "video", side_effect=fake_video)

    def test_check_reports_length_without_spending_anything(self):
        code, out = self.run_cli("check")
        self.assertEqual(code, 0, out)
        self.assertNotIn("目标时长", out)
        self.assertNotIn("插画", out)
        self.speak.assert_not_called()

    def test_check_writes_a_readable_copy_of_the_script(self):
        self.run_cli("check")
        text = (self.dir / "script.md").read_text(encoding="utf-8")
        for part in ("录像 12.5 秒起", "第一句。", "第二句，"):
            self.assertIn(part, text)

    def test_relative_footage_path_is_inside_the_video_folder(self):
        self.run_cli("check")
        self.assertEqual(Path(self.probe.call_args.args[0]), self.dir / "clip.mov")

    def test_check_finds_a_scene_past_the_end_of_the_footage(self):
        self.probe.return_value = 10.0
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("分镜 2", out)

    def test_check_finds_a_scene_too_long_for_its_slot(self):
        data = copy.deepcopy(FOOTAGE)
        data["scenes"][0]["lines"] = [{"text": "一二三四五六七八九十，"}] * 8
        self.write(data)
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("分镜 1", out)

    def test_missing_footage_is_reported(self):
        self.probe.side_effect = render.RenderError("找不到录像：clip.mov")
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("找不到录像", out)

    def test_check_finds_a_title_too_long_for_the_cover(self):
        self.write({**FOOTAGE, "title": "字" * 25})
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("封面", out)

    def test_check_finds_diagram_text_that_does_not_fit(self):
        self.skipTest("录像稿没有图解")

    def test_build_stops_before_spending_on_a_bad_script(self):
        data = copy.deepcopy(FOOTAGE)
        data["scenes"][0]["lines"] = []
        self.write(data)
        code, _ = self.run_cli("build")
        self.assertEqual(code, 1)
        self.speak.assert_not_called()

    def test_draft_makes_a_video_without_illustrations(self):
        code, out = self.run_cli("build", "--draft")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.video.call_args.kwargs["limit"], cli.DRAFT_SECONDS)
        self.assertTrue((self.dir / "draft.mp4").is_file())
        self.assertIn("整片", out)
        self.draw.assert_not_called()

    def test_build_writes_video_cover_and_post(self):
        code, out = self.run_cli("build")
        self.assertEqual(code, 0, out)
        self.draw.assert_not_called()
        self.assertIsNone(self.video.call_args.kwargs["limit"])
        self.assertEqual(self.still.call_args.args[1], 80)
        for name in ("final.mp4", "cover.png", "post.md"):
            self.assertTrue((self.dir / name).is_file(), name)

    def test_say_is_spoken_instead_of_text(self):
        data = copy.deepcopy(FOOTAGE)
        data["scenes"][0]["lines"][0]["say"] = "读音"
        self.write(data)
        self.run_cli("build", "--draft")
        self.assertEqual(self.speak.call_args_list[0].args[0], "读音")

    def test_illustration_failure_names_the_scene(self):
        self.skipTest("录像稿没有插画")


if __name__ == "__main__":
    unittest.main()
