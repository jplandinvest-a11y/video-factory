"""Free narrator voice: Kokoro (open-source, Apache 2.0 licence, fine for monetized videos).

It runs on the GitHub computer itself, so there is no account, key or bill.
The model files (about 350 MB) download once and are then cached.
"""
import re
import subprocess
import urllib.request
from pathlib import Path

import numpy as np

from .common import log

MODELS = Path(__file__).resolve().parent.parent / "models"
RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
SENTENCE_PAUSE = 0.28  # seconds of silence between sentences
_model = None


def _load():
    global _model
    if _model is None:
        MODELS.mkdir(exist_ok=True)
        for name in FILES:
            path = MODELS / name
            if not path.exists() or path.stat().st_size < 1_000_000:
                log(f"Downloading free voice model {name}")
                urllib.request.urlretrieve(RELEASE + name, path)
        from kokoro_onnx import Kokoro
        _model = Kokoro(str(MODELS / FILES[0]), str(MODELS / FILES[1]))
    return _model


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", " ".join(text.split()))
    return [p for p in parts if p.strip()]


def speak(text: str, mp3: Path, cfg: dict) -> list[list]:
    """Read text aloud into mp3; return [word, start, end] timings for on-screen captions."""
    v = cfg["voice"]
    model = _load()
    pieces, words, t, rate = [], [], 0.0, 24000
    for sentence in sentences(text):
        audio, rate = model.create(sentence, voice=v.get("kokoro_voice", "am_michael"),
                                   speed=float(v.get("speed", 1.0)), lang=v.get("kokoro_lang", "en-us"))
        dur = len(audio) / rate
        # Kokoro gives no word timings, so spread the sentence's time over its words by length.
        tokens = sentence.split()
        weights = [len(w) + 2 for w in tokens]
        total, pos = sum(weights), t
        for w, wt in zip(tokens, weights):
            step = dur * wt / total
            words.append([w, round(pos, 3), round(pos + step, 3)])
            pos += step
        pieces += [audio, np.zeros(int(SENTENCE_PAUSE * rate), dtype=np.float32)]
        t += dur + SENTENCE_PAUSE
    pcm = (np.clip(np.concatenate(pieces), -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-",
                    "-c:a", "libmp3lame", "-b:a", "128k", str(mp3)], input=pcm, check=True)
    return words
