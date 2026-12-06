"""Azure Speech credentials. They live outside the repo and are never printed."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ENV_FILE = Path.home() / ".config" / "storyteller" / ".env"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Speech:
    key: str = field(repr=False)
    region: str


def load_speech(environ=os.environ, path=ENV_FILE):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip("\"'")
    key = environ.get("AZURE_SPEECH_KEY") or values.get("AZURE_SPEECH_KEY", "")
    region = environ.get("AZURE_SPEECH_REGION") or values.get("AZURE_SPEECH_REGION", "")
    key, region = key.strip(), region.lower().replace(" ", "").strip()
    if not key:
        raise ConfigError(f"缺少 AZURE_SPEECH_KEY，请填写 {path}")
    # An invalid header value would be quoted in full by Python's own error.
    if not re.fullmatch(r"[A-Za-z0-9]+", key):
        raise ConfigError(f"AZURE_SPEECH_KEY 含有多余字符，请重新粘贴到 {path}")
    # The length cap also keeps a key pasted into the wrong line out of the URL.
    if not re.fullmatch(r"[a-z0-9]{4,24}", region):
        raise ConfigError(f"AZURE_SPEECH_REGION 为空或格式不对，请检查 {path}")
    return Speech(key=key, region=region)
