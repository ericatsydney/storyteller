import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image

from storyteller import render, voice


def tone(path, seconds):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(voice.SAMPLE_RATE)
        wav.writeframes(b"\x00\x10" * int(seconds * voice.SAMPLE_RATE))
    return path


class TimelineTest(unittest.TestCase):
    def test_no_drift_over_many_lines(self):
        scenes = [{"lines": [{"text": "一句，"}] * 10} for _ in range(5)]
        lengths = [[24000 + 137 * (s * 10 + n) for n in range(10)] for s in range(5)]
        cues, total = render.timeline(scenes, lengths)
        self.assertEqual(len(cues), 50)
        for cue in cues:
            exact = cue.start / voice.SAMPLE_RATE * render.FPS
            self.assertLessEqual(abs(cue.frame - exact), 0.5)
        self.assertGreater(total, cues[-1].start + lengths[-1][-1])

    def test_lines_never_overlap(self):
        scenes = [{"lines": [{"text": "一。"}, {"text": "二，"}]}, {"lines": [{"text": "三？"}]}]
        cues, _ = render.timeline(scenes, [[1000, 2000], [3000]])
        self.assertGreater(cues[1].start, cues[0].start + 1000)
        self.assertGreater(cues[2].start, cues[1].start + 2000)


class VideoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_short_video_has_the_right_format(self):
        scenes = [
            {"visual": {"type": "image", "prompt": "x"}, "lines": [{"text": "第一句。"}]},
            {
                "visual": {"type": "steps", "title": "练习", "items": ["一", "二"]},
                "lines": [{"text": "第二句，", "show": 1}, {"text": "第三句。"}],
            },
        ]
        wavs = [[tone(self.dir / "a.wav", 0.6)], [tone(self.dir / "b.wav", 0.5)] * 2]
        pictures = [Image.new("RGB", (1188, 2112), "teal"), None]
        out = self.dir / "final.mp4"
        seconds = render.video(scenes, wavs, pictures, out)

        probe = subprocess.run(
            [render.tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(out)],
            capture_output=True,
            check=True,
        )
        streams = {s["codec_type"]: s for s in json.loads(probe.stdout)["streams"]}
        picture, sound = streams["video"], streams["audio"]
        self.assertEqual((picture["width"], picture["height"]), (1080, 1920))
        self.assertEqual((picture["codec_name"], sound["codec_name"]), ("h264", "aac"))
        self.assertEqual(picture["r_frame_rate"], "30/1")
        self.assertAlmostEqual(float(picture["duration"]), seconds, delta=0.05)
        self.assertAlmostEqual(float(picture["duration"]), float(sound["duration"]), delta=0.1)
        self.assertEqual({p.name for p in self.dir.iterdir()}, {"a.wav", "b.wav", "final.mp4"})

    def test_error_while_drawing_is_raised_and_does_not_hang(self):
        def broken():
            yield b"\0" * (1080 * 1920 * 3)
            raise OSError("drawing failed")

        with self.assertRaisesRegex(OSError, "drawing failed"):
            render.encode(broken(), tone(self.dir / "a.wav", 0.5), self.dir / "final.mp4")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["a.wav"])

    def test_ffmpeg_failure_keeps_the_previous_video(self):
        out = self.dir / "final.mp4"
        out.write_bytes(b"previous")
        frames = (b"\0" * (1080 * 1920 * 3) for _ in range(5))
        with self.assertRaises(render.RenderError):
            render.encode(frames, self.dir / "missing.wav", out)
        self.assertEqual(out.read_bytes(), b"previous")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["final.mp4"])


if __name__ == "__main__":
    unittest.main()
