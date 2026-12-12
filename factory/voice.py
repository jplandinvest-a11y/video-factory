"""Step 2: the narrator reads each chapter aloud (free Kokoro voice, or ElevenLabs)."""
import os
import re
import time
from pathlib import Path

import requests

from . import kokoro_voice
from .common import log, run

API = "https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128"
CHUNK_CHARS = 4000


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Split on paragraph, then sentence, boundaries so no chunk exceeds the limit."""
    chunks, current = [], ""
    sentences = re.split(r"(?<=[.!?])\s+|\n\s*\n", text)
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if current and len(current) + len(s) + 1 > limit:
            chunks.append(current)
            current = s
        else:
            current = f"{current} {s}".strip()
    if current:
        chunks.append(current)
    return chunks


def _tts(text: str, prev: str, nxt: str, cfg: dict, voice_id: str) -> bytes:
    v = cfg["voice"]
    body = {
        "text": text,
        "model_id": v["model_id"],
        "previous_text": prev[-500:],
        "next_text": nxt[:500],
        "voice_settings": {
            "stability": v["stability"],
            "similarity_boost": v["similarity_boost"],
            "speed": v["speed"],
        },
    }
    headers = {"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}
    for attempt in range(5):
        r = requests.post(API.format(voice=voice_id), json=body, headers=headers, timeout=300)
        if r.status_code == 200:
            return r.content
        if r.status_code in (429, 500, 502, 503) and attempt < 4:
            time.sleep(10 * (attempt + 1))
            continue
        raise RuntimeError(f"ElevenLabs error {r.status_code}: {r.text[:300]}")
    raise RuntimeError("ElevenLabs kept failing")


def narrate(chapter_files: list[Path], out: Path, cfg: dict) -> list[Path]:
    free = cfg["voice"].get("provider", "elevenlabs") == "kokoro"
    voice_id = "" if free else (cfg["voice"]["voice_id"] or os.environ.get("ELEVENLABS_VOICE_ID", ""))
    if not free and not voice_id:
        raise RuntimeError("Set ELEVENLABS_VOICE_ID (a secret) or voice.voice_id in formats/sleep-history.toml")
    audio_dir = out / "audio"
    audio_dir.mkdir(exist_ok=True)
    results = []
    for i, script in enumerate(chapter_files):
        final = audio_dir / f"{script.stem}.mp3"
        if free and not final.exists():
            log(f"Voicing {script.stem} (free voice)")
            kokoro_voice.speak(script.read_text(), final, cfg)
        if not final.exists():
            chunks = split_text(script.read_text())
            log(f"Voicing {script.stem} ({len(chunks)} parts)")
            parts = []
            for j, chunk in enumerate(chunks):
                part = audio_dir / f"{script.stem}_{j:02d}.mp3"
                if not part.exists():
                    prev = chunks[j - 1] if j else ""
                    nxt = chunks[j + 1] if j + 1 < len(chunks) else ""
                    part.write_bytes(_tts(chunk, prev, nxt, cfg, voice_id))
                parts.append(part)
            concat(parts, final)
            for p in parts:
                p.unlink()
        results.append(final)
    return results


def concat(parts: list[Path], target: Path) -> None:
    listing = target.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
         "-c:a", "libmp3lame", "-b:a", "128k", str(target)])
    listing.unlink()
