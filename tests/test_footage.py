import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from storyteller import footage, render, voice
from tests.test_render import tone

RATE = voice.SAMPLE_RATE


def scenes():
    return [
        {"at": 0, "lines": [{"text": "第一句。"}, {"text": "第二句"}]},
        {"at": 2, "lines": [{"text": "第三句"}]},
    ]


class AnchoredTimelineTest(unittest.TestCase):
    def test_scenes_start_at_their_anchor(self):
        cues = footage.anchored_timeline(scenes(), [[RATE // 2, RATE // 2], [RATE]], 4 * RATE)
        starts = [cue.start / RATE for cue in cues]
        # second line follows the first after its 0.3 s pause; third waits for at=2
        self.assertEqual(starts, [0, 0.8, 2])
        self.assertEqual([(c.scene, c.line) for c in cues], [(0, 0), (0, 1), (1, 0)])

    def test_overrunning_the_next_anchor_names_the_scene(self):
        with self.assertRaisesRegex(render.RenderError, r"分镜 1.*0\.3 秒"):
            footage.anchored_timeline(scenes(), [[RATE, RATE], [RATE]], 4 * RATE)

    def test_overrunning_the_footage_names_the_scene(self):
        with self.assertRaisesRegex(render.RenderError, r"分镜 2.*录像"):
            footage.anchored_timeline(scenes(), [[RATE // 2, RATE // 2], [2 * RATE]], 3 * RATE)


class CaptionWindowsTest(unittest.TestCase):
    def test_caption_stays_until_next_line_or_half_a_second_after(self):
        cues = footage.anchored_timeline(scenes(), [[RATE // 2, RATE // 2], [RATE]], 4 * RATE)
        windows = footage.caption_windows(cues, [[RATE // 2, RATE // 2], [RATE]], 4 * RATE)
        self.assertEqual(windows, [(0, 0.8), (0.8, 1.8), (2, 3.5)])

    def test_last_caption_ends_with_the_video(self):
        cues = footage.anchored_timeline(scenes(), [[RATE // 2, RATE // 2], [RATE]], 3 * RATE)
        windows = footage.caption_windows(cues, [[RATE // 2, RATE // 2], [RATE]], 3 * RATE)
        self.assertEqual(windows[-1], (2, 3))


class CommandTest(unittest.TestCase):
    def build(self, seconds):
        captions = [(Path("c0.png"), (40, 1300), (0, 0.8)), (Path("c1.png"), (60, 1320), (2, 3.5))]
        return footage.command(Path("clip.mov"), Path("voice.wav"), captions, seconds, Path("o.part"))

    def test_captions_are_timed_and_source_sound_is_dropped(self):
        args = self.build(4)
        graph = args[args.index("-filter_complex") + 1]
        self.assertIn("overlay=40:1300:enable='between(t,0.000,0.800)'", graph)
        self.assertIn("overlay=60:1320:enable='between(t,2.000,3.500)'", graph)
        self.assertIn("fade=t=out:st=3.500:d=0.5", graph)
        maps = [args[i + 1] for i, a in enumerate(args) if a == "-map"]
        self.assertEqual(maps, ["[out]", "1:a"])
        self.assertEqual(args[args.index("-t") + 1], "4.000")


class VideoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.clip = self.dir / "clip.mp4"
        subprocess.run(
            [render.tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
             "testsrc=size=1920x1080:rate=30000/1001:duration=3", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=3", "-c:v", "libx264", "-preset", "ultrafast",
             "-c:a", "aac", "-shortest", str(self.clip)],
            check=True,
        )

    def streams(self, path):
        probe = subprocess.run(
            [render.tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(path)],
            capture_output=True,
            check=True,
        )
        return json.loads(probe.stdout)["streams"]

    def test_probe_reads_the_length(self):
        self.assertAlmostEqual(footage.probe(self.clip), 3, delta=0.05)

    def test_probe_of_a_missing_file(self):
        with self.assertRaisesRegex(render.RenderError, "录像"):
            footage.probe(self.dir / "missing.mov")

    def test_vertical_video_with_narration_only(self):
        data = {"footage": {"path": str(self.clip)}, "scenes": scenes()}
        wavs = [[tone(self.dir / "a.wav", 0.5)] * 2, [tone(self.dir / "b.wav", 0.6)]]
        out = self.dir / "final.mp4"
        seconds = footage.video(data, wavs, out)

        streams = self.streams(out)
        self.assertEqual([s["codec_type"] for s in streams], ["video", "audio"])
        picture = streams[0]
        self.assertEqual((picture["width"], picture["height"]), (1080, 1920))
        self.assertEqual(picture["r_frame_rate"], "30/1")
        self.assertAlmostEqual(float(picture["duration"]), 3, delta=0.1)
        self.assertAlmostEqual(seconds, 3, delta=0.1)
        self.assertFalse(out.with_suffix(".part").exists())

    def test_draft_is_cut_short(self):
        data = {"footage": {"path": str(self.clip)}, "scenes": scenes()}
        wavs = [[tone(self.dir / "a.wav", 0.5)] * 2, [tone(self.dir / "b.wav", 0.6)]]
        seconds = footage.video(data, wavs, self.dir / "draft.mp4", limit=1.5)
        self.assertAlmostEqual(seconds, 1.5)
        duration = float(self.streams(self.dir / "draft.mp4")[0]["duration"])
        self.assertAlmostEqual(duration, 1.5, delta=0.1)

    def test_still_is_vertical(self):
        image = footage.still(self.clip, 1)
        self.assertEqual(image.size, (1080, 1920))


if __name__ == "__main__":
    unittest.main()
