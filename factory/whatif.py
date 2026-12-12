"""The "What If...?" formats (long videos and Shorts): a script in scenes, written as a science explainer
or as a story, voiced with word timings, one AI picture per scene, and bold captions burned into the video."""
import base64
import io
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
import requests
from PIL import Image

from . import kokoro_voice
from .common import duration, log, read_json, run, write_json
from .images import _fit, from_ai
from .render import _ken_burns

FORMAT_RULES = """
Format: this is read aloud by a voice engine. Plain spoken sentences only: no emojis, headings, stage
directions or brackets. Write numbers the way a narrator says them.

Originality: invent your own characters, places and plot. Never reuse another creator's characters,
catchphrases, titles or storylines."""

STYLES = {
    "science": """You write scripts for a YouTube channel of fast, fascinating "What If...?" explainer videos.

Hook: the first two sentences drop the viewer into the situation in the second person ("You wake up and...")
and promise a surprising payoff. Never open with "In this video" or "Welcome back".

Structure: escalate in stages over time (the first minute, the first day, a week later, a year later...).
Every stage reveals a surprising but real fact. Re-hook the viewer about every 30 seconds with a twist or
question ("But that's not the worst part."). End with a satisfying conclusion and one short question for
viewers to answer in the comments.

Accuracy: base everything on real science, real numbers and real history. When something is speculation,
say so ("scientists think", "probably"). Never invent studies, quotes or statistics, and don't push a premise
further than the science allows: viewers check, and mistakes in the comments hurt the channel.

Tone: curious, playful and a little dramatic, never fear-mongering or gory. Suitable for teens and adults.""",

    "story": """You write scripts for a YouTube channel of animated "What If...?" stories.
Each video plays one wild question all the way out as a story about "you", told in the second person.

Hook: the first two sentences show the new rule of the world and why it is bad news for you
("Overnight, everyone gets a superpower. Everyone except you."). Never open with "In this video".

Story arc:
1. The world changes, and the rule is shown immediately and clearly.
2. Clever, specific consequences for everyday life: work, money, school, family, friends.
3. Your low point: you are the underdog, and something important is at stake (rent, a job, someone you love).
4. A discovery or choice that gives you a hidden edge.
5. Rising stakes with a small cast of named side characters: a loyal friend, a rival, a crush or family member.
6. A big climax where your earlier choices pay off.
7. An ending with an emotional payoff or a twist, then one short question for the comments
   ("What power would the world give you?").

Make the world's rules consistent and its consequences surprising and logical. Where it fits naturally,
slip in a short real-world fact (psychology, science, money) to make it feel grounded; never invent statistics.
Re-hook about every 30 seconds with a twist, a cliffhanger line or a reveal.

Tone: warm, funny, exciting and heartfelt. PG: no gore, no sexual content, no cruelty played for laughs.""",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "video_title": {"type": "string"},
        "title_options": {"type": "array", "items": {"type": "string"}},
        "thumbnail_text": {"type": "string"},
        "thumbnail_prompt": {"type": "string"},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "cast": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "look": {"type": "string"}},
                "required": ["name", "look"],
                "additionalProperties": False,
            },
        },
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"narration": {"type": "string"}, "image_prompt": {"type": "string"}},
                "required": ["narration", "image_prompt"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["video_title", "title_options", "thumbnail_text", "thumbnail_prompt",
                 "description", "tags", "cast", "scenes"],
    "additionalProperties": False,
}


# ---------- 1. Script ----------

def _ask(client, cfg: dict, prompt: str) -> dict:
    with client.beta.messages.stream(
        model=cfg["claude"]["model"],
        max_tokens=32000,
        thinking={"type": "adaptive"},
        output_config={"effort": cfg["claude"]["effort"],
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=STYLES[cfg["script"]["style"]] + "\n" + FORMAT_RULES,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined this request: {msg.stop_details}")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Claude ran out of room writing the script.")
    return json.loads("".join(b.text for b in msg.content if b.type == "text"))


def plan(topic: str, out: Path, cfg: dict) -> dict:
    path = out / "outline.json"
    if path.exists():
        return read_json(path)
    v, img = cfg["video"], cfg["images"]
    words = round(v["target_minutes"] * v["words_per_minute"])
    scenes = round(v["target_minutes"] * 60 / v["seconds_per_scene"])
    client = anthropic.Anthropic()
    log(f"Writing '{topic}': about {words} words in {scenes} scenes")
    vertical = v["height"] > v["width"]
    shape = ("a vertical YouTube Short: one tight mini-story with a hook in the first second, no slow build-up"
             if vertical else "a widescreen YouTube video")
    draft = _ask(client, cfg, f"""Write a {v['target_minutes']}-minute video, {shape}: {topic}

Return:
- video_title: the best title (under 70 characters). Keep the "What If" wording, make it irresistible but honest.
- title_options: 5 alternatives.
- thumbnail_text: 2 to 4 punchy words for the thumbnail and the on-screen title bar (for example "WHAT IF?" or "LEVEL ONE FOREVER").
- thumbnail_prompt: one dramatic, simple image idea for the thumbnail: one huge focal subject, clear emotion,
  readable at small size, empty sky or space at the top for the text.
- description: 2 short paragraphs for YouTube (no hashtags, no timestamps).
- tags: 12 YouTube tags.
- cast: every recurring character with a short name ("You", "Maya", "The Rival") and a fixed visual description
  (body, hair, clothes, colours) that stays identical in every picture. "You" always looks like: {img['character']}.
- scenes: about {scenes} scenes, about {words} words of narration in total. Each scene is 1 or 2 sentences
  (roughly {v['seconds_per_scene']} seconds read aloud) plus an image_prompt describing exactly what is on screen
  in that moment: one clear subject, the action, the setting, the camera angle{', composed for a tall vertical frame' if vertical else ''}.
  Refer to characters by their cast names exactly. No words or signs in the images.""")
    data = draft
    if cfg["claude"].get("fact_check"):
        log("Fact-checking the script")
        data = _ask(client, cfg, f"""Here is a draft script as JSON. Act as a careful editor.
Check every real-world factual claim, number and cause-and-effect step. Fix anything wrong or exaggerated,
and soften claims that are only speculation. For a story, also fix plot holes and moments where the world's
own rules are broken. Keep the hook, pacing, scene count, cast and style; change only what is needed.
Return the corrected script in the same structure.

{json.dumps(draft, ensure_ascii=False)}""")
    data["topic"] = topic
    write_json(path, data)
    return data


# ---------- 2. Voice with word timings ----------

TTS = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps?output_format=mp3_44100_128"


def _words(alignment: dict) -> list[list]:
    """Turn ElevenLabs character timings into [word, start, end] items."""
    words, current, start, end = [], "", 0.0, 0.0
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if current:
                words.append([current, start, end])
                current = ""
            continue
        if not current:
            start = s
        current += ch
        end = e
    if current:
        words.append([current, start, end])
    return words


def voice(outline: dict, out: Path, cfg: dict) -> list[tuple[Path, list]]:
    v = cfg["voice"]
    free = v.get("provider", "elevenlabs") == "kokoro"
    voice_id = "" if free else (v["voice_id"] or os.environ.get("ELEVENLABS_VOICE_ID", ""))
    if not free and not voice_id:
        raise RuntimeError("Set voice.voice_id in formats/what-if.toml or the ELEVENLABS_VOICE_ID secret")
    audio_dir = out / "audio"
    audio_dir.mkdir(exist_ok=True)
    scenes = outline["scenes"]
    results = []
    log(f"Voicing {len(scenes)} scenes")
    for i, scene in enumerate(scenes):
        mp3, timing = audio_dir / f"s{i + 1:03d}.mp3", audio_dir / f"s{i + 1:03d}.json"
        if free and not (mp3.exists() and timing.exists()):
            write_json(timing, kokoro_voice.speak(scene["narration"], mp3, cfg))
        if not (mp3.exists() and timing.exists()):
            body = {
                "text": scene["narration"],
                "model_id": v["model_id"],
                "previous_text": " ".join(s["narration"] for s in scenes[max(0, i - 2):i])[-500:],
                "next_text": scenes[i + 1]["narration"][:300] if i + 1 < len(scenes) else "",
                "voice_settings": {"stability": v["stability"], "similarity_boost": v["similarity_boost"],
                                   "speed": v["speed"]},
            }
            for attempt in range(5):
                r = requests.post(TTS.format(voice=voice_id), json=body, timeout=300,
                                  headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]})
                if r.status_code == 200:
                    break
                if r.status_code in (429, 500, 502, 503) and attempt < 4:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise RuntimeError(f"ElevenLabs error {r.status_code}: {r.text[:300]}")
            data = r.json()
            mp3.write_bytes(base64.b64decode(data["audio_base64"]))
            write_json(timing, _words(data["alignment"]))
        results.append((mp3, read_json(timing)))
    return results


# ---------- 3. Pictures ----------

def pictures(outline: dict, out: Path, cfg: dict) -> tuple[list[Path], Path]:
    img_dir = out / "images"
    img_dir.mkdir(exist_ok=True)
    w, h = cfg["video"]["width"], cfg["video"]["height"]
    cast = outline.get("cast", [])

    def with_cast(prompt: str) -> str:
        looks = [f"{c['name']}: {c['look']}" for c in cast if c["name"].lower() in prompt.lower()]
        return prompt + (". Characters (draw exactly like this): " + "; ".join(looks) if looks else "")

    jobs = [(img_dir / f"s{i + 1:03d}.jpg", with_cast(s["image_prompt"])) for i, s in enumerate(outline["scenes"])]
    thumb = img_dir / "thumbnail_base.jpg"
    jobs.append((thumb, with_cast(outline["thumbnail_prompt"]) + ". YouTube thumbnail, bold and simple, huge focal subject"))

    def work(job):
        path, prompt = job
        if not path.exists():
            _fit(Image.open(io.BytesIO(from_ai(prompt, cfg))), w, h).save(path, quality=92)

    log(f"Drawing {len(jobs)} pictures")
    with ThreadPoolExecutor(cfg["images"]["parallel"]) as pool:
        list(pool.map(work, jobs))
    return [j[0] for j in jobs[:-1]], thumb


# ---------- 4. Video ----------

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,{size},&H00FFFFFF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,1,7,3,2,90,90,{margin},1
Style: Title,DejaVu Sans,{title_size},&H00FFFFFF,&H000000FF,&H00141414,&H00141414,-1,0,0,0,100,100,1,0,3,22,0,8,60,60,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ass_time(t: float) -> str:
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs % 360000 // 6000:02d}:{cs % 6000 // 100:02d}.{cs % 100:02d}"


def captions(scene_words: list[list], starts: list[float], cfg: dict, title: str = "") -> str:
    """Three words at a time, in capitals, timed to the voice."""
    groups = []
    for words, offset in zip(scene_words, starts):
        for i in range(0, len(words), 3):
            chunk = words[i:i + 3]
            text = " ".join(wd[0] for wd in chunk).upper().replace("{", "(").replace("}", ")")
            groups.append([offset + chunk[0][1], offset + chunk[-1][2], text])
    lines = []
    for i, (start, end, text) in enumerate(groups):
        nxt = groups[i + 1][0] if i + 1 < len(groups) else end + 0.5
        end = min(max(end + 0.25, start + 0.3), nxt)
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{text}")
    v = cfg["video"]
    vertical = v["height"] > v["width"]
    if title and v.get("title_bar"):
        # Title bar at the top for the whole Short: first half of the words yellow, the rest white.
        words = title.upper().split()
        half = max(1, len(words) // 2)
        text = "{\\c&H00D7FF&}" + " ".join(words[:half]) + "\\N{\\c&HFFFFFF&}" + " ".join(words[half:])
        end = (groups[-1][1] if groups else 0) + 1
        lines.insert(0, f"Dialogue: 1,0:00:00.00,{_ass_time(end)},Title,,0,0,0,,{text}")
    header = ASS_HEADER.format(w=v["width"], h=v["height"], size=84 if vertical else 92,
                               margin=round(v["height"] * 0.33) if vertical else 110, title_size=96)
    return header + "\n".join(lines) + "\n"


def render(voiced: list[tuple[Path, list]], images: list[Path], out: Path, cfg: dict, title: str = "") -> Path:
    work = out / "render"
    work.mkdir(exist_ok=True)
    starts, t = [], 0.0
    for mp3, _ in voiced:
        starts.append(t)
        t += duration(mp3)

    audio_list = work / "audio.txt"
    audio_list.write_text("".join(f"file '{m.resolve()}'\n" for m, _ in voiced))
    narration = work / "narration.m4a"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(audio_list), "-ac", "2",
         "-c:a", "aac", "-b:a", "160k", str(narration)])

    clips = []
    for i, ((mp3, _), image) in enumerate(zip(voiced, images)):
        clip = work / f"{image.stem}.mp4"
        if not clip.exists():
            _ken_burns(image, duration(mp3), clip, cfg, i)
        clips.append(clip)
    log(f"Rendered {len(clips)} scenes")
    video_list = work / "video.txt"
    video_list.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))

    v = cfg["video"]
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "video.txt", "-i", "narration.m4a"]
    if v.get("music_file"):
        music = Path(v["music_file"])
        music = music if music.is_absolute() else (Path(__file__).resolve().parent.parent / music)
        cmd += ["-stream_loop", "-1", "-i", str(music), "-filter_complex",
                f"[2:a]volume={v['music_volume_db']}dB[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "[a]"]
    else:
        cmd += ["-map", "1:a"]
    cmd += ["-map", "0:v", "-c:a", "aac", "-b:a", "160k"]
    if v.get("captions", True):
        (work / "captions.ass").write_text(captions([w for _, w in voiced], starts, cfg, title))
        cmd += ["-vf", "subtitles=captions.ass", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
    else:
        cmd += ["-c:v", "copy"]
    final = out / "video.mp4"
    cmd += ["-shortest", "-movflags", "+faststart", str(final.resolve())]
    log("Adding captions and joining the final video")
    run(cmd, cwd=work)
    return final
