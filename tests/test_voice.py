import array
import http.client
import io
import tempfile
import unittest
import urllib.error
import wave
from pathlib import Path
from xml.dom import minidom

from storyteller import config, voice

CREDS = config.Speech(key="SECRETKEY", region="southeastasia")


def pcm(seconds=0.5, lead=0.2, tail=0.8, level=8000):
    quiet = lambda s: [0] * int(s * voice.SAMPLE_RATE)
    loud = [level] * int(seconds * voice.SAMPLE_RATE)
    return array.array("h", quiet(lead) + loud + quiet(tail)).tobytes()


def http_error(code):
    return urllib.error.HTTPError("https://x", code, "reason", {}, io.BytesIO(b""))


class FakeAzure:
    def __init__(self, *failures):
        self.failures = list(failures)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        if self.failures:
            raise self.failures.pop(0)
        return io.BytesIO(pcm())


class ConfigTest(unittest.TestCase):
    def load(self, text, environ=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            if text is not None:
                path.write_text(text, encoding="utf-8")
            return config.load_speech(environ or {}, path)

    def test_environment_wins_over_file(self):
        got = self.load(
            "AZURE_SPEECH_KEY=file\nAZURE_SPEECH_REGION=eastasia\n", {"AZURE_SPEECH_KEY": "env"}
        )
        self.assertEqual((got.key, got.region), ("env", "eastasia"))

    def test_region_display_name_is_normalised(self):
        got = self.load("AZURE_SPEECH_KEY=k\nAZURE_SPEECH_REGION=Southeast Asia\n")
        self.assertEqual(got.region, "southeastasia")

    def test_missing_file_or_key(self):
        for text in (None, "AZURE_SPEECH_KEY=\nAZURE_SPEECH_REGION=eastasia\n"):
            with self.assertRaises(config.ConfigError):
                self.load(text)

    def test_key_pasted_as_region_is_not_leaked(self):
        secret = "a1b2c3d4" * 8
        with self.assertRaises(config.ConfigError) as caught:
            self.load(f"AZURE_SPEECH_KEY=k\nAZURE_SPEECH_REGION={secret}\n")
        self.assertNotIn(secret, str(caught.exception))

    def test_malformed_key_is_rejected_without_being_shown(self):
        with self.assertRaises(config.ConfigError) as caught:
            self.load("AZURE_SPEECH_REGION=eastasia\n", {"AZURE_SPEECH_KEY": "abc\ndef"})
        self.assertNotIn("abc", str(caught.exception))

    def test_newline_after_key_is_ignored(self):
        got = self.load("AZURE_SPEECH_REGION=eastasia\n", {"AZURE_SPEECH_KEY": "abc\n"})
        self.assertEqual(got.key, "abc")

    def test_repr_hides_key(self):
        self.assertNotIn("SECRETKEY", repr(CREDS))


class VoiceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.waits = []

    def speak(self, azure, text="你好"):
        return voice.speak(
            text, "zh-CN-XiaoxiaoNeural", "+0%", self.dir, CREDS, opener=azure, sleep=self.waits.append
        )

    def test_ssml_escapes_special_characters(self):
        doc = minidom.parseString(voice.ssml("A & B < C", "zh-CN-XiaoxiaoNeural", "+5%"))
        node = doc.getElementsByTagName("prosody")[0]
        self.assertEqual(node.firstChild.data, "A & B < C")
        self.assertEqual(node.getAttribute("rate"), "+5%")

    def test_silence_is_trimmed(self):
        path = self.speak(FakeAzure())
        with wave.open(str(path)) as wav:
            seconds = wav.getnframes() / wav.getframerate()
        self.assertAlmostEqual(seconds, 0.5 + 2 * voice.KEEP_SILENCE, delta=0.02)

    def test_same_text_is_cached_and_changed_text_is_not(self):
        azure = FakeAzure()
        first = self.speak(azure)
        self.assertEqual(first, self.speak(azure))
        self.assertEqual(len(azure.requests), 1)
        self.assertNotEqual(first, self.speak(azure, "再见"))
        self.assertEqual(len(azure.requests), 2)

    def test_rate_limit_is_retried(self):
        azure = FakeAzure(http_error(429), http.client.IncompleteRead(b""))
        self.assertTrue(self.speak(azure).is_file())
        self.assertEqual(len(self.waits), 2)

    def test_bad_key_is_not_retried_and_leaves_nothing(self):
        azure = FakeAzure(http_error(401))
        with self.assertRaises(voice.VoiceError) as caught:
            self.speak(azure)
        self.assertEqual(len(azure.requests), 1)
        self.assertNotIn("SECRETKEY", str(caught.exception))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_silent_audio_is_an_error(self):
        with self.assertRaises(voice.VoiceError):
            self.speak(lambda request, timeout: io.BytesIO(b"\0" * 4800))


if __name__ == "__main__":
    unittest.main()
