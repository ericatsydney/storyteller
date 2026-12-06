"""Mandarin narration through the Azure Speech REST API, one cached WAV per line."""

import array
import hashlib
import http.client
import os
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

SAMPLE_RATE = 24000
KEEP_SILENCE = 0.04  # seconds kept on each side so words are not clipped
SILENCE_LEVEL = 150
RETRY_WAITS = (5, 15, 30, 60)  # the free tier allows only a few requests a minute


class VoiceError(Exception):
    pass


def ssml(text, voice, rate):
    return (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-CN'>"
        f"<voice name={quoteattr(voice)}><prosody rate={quoteattr(rate)}>"
        f"{escape(text)}</prosody></voice></speak>"
    )


def _trim(pcm):
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])
    loud = [i for i, s in enumerate(samples) if abs(s) > SILENCE_LEVEL]
    if not loud:
        raise VoiceError("Azure 返回了空白音频")
    keep = int(KEEP_SILENCE * SAMPLE_RATE)
    return samples[max(0, loud[0] - keep) : loud[-1] + keep + 1].tobytes()


def _request(text, voice, rate, creds, opener, sleep):
    request = urllib.request.Request(
        f"https://{creds.region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml(text, voice, rate).encode("utf-8"),
        headers={
            "Ocp-Apim-Subscription-Key": creds.key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "raw-24khz-16bit-mono-pcm",
            "User-Agent": "tts-client",
        },
    )
    for wait in (*RETRY_WAITS, None):
        try:
            with opener(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise VoiceError("Azure 拒绝了请求，请检查密钥和区域是否匹配") from None
            if exc.code != 429 and exc.code < 500:
                raise VoiceError(f"Azure 配音失败：HTTP {exc.code}（{text}）") from None
            reason = f"HTTP {exc.code}"
        except (OSError, http.client.HTTPException) as exc:  # timeouts, dropped connections
            reason = type(exc).__name__
        if wait is None:
            raise VoiceError(f"Azure 多次重试仍失败：{reason}")
        sleep(wait)


def speak(text, voice, rate, cache_dir, creds, opener=urllib.request.urlopen, sleep=time.sleep):
    """Return the WAV for one line, calling Azure only when it is not cached."""
    cache_dir = Path(cache_dir)
    name = hashlib.sha256(f"{voice}|{rate}|{text}".encode()).hexdigest()[:16]
    path = cache_dir / f"{name}.wav"
    if path.is_file():
        return path
    pcm = _trim(_request(text, voice, rate, creds, opener, sleep))
    cache_dir.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    with wave.open(str(partial), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)
    os.replace(partial, path)
    return path
