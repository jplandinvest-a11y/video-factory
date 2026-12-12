"""Make one video from start to finish.

    python run.py                                   # next "What If" topic
    python run.py --format what-if-short            # next vertical Short
    python run.py --format sleep-history            # next sleep-history topic
    python run.py --topic "What If You Never Slept Again?"
    python run.py --no-upload                       # make the video but don't upload it
    python run.py --test                            # free dry run with placeholders, no API keys
"""
import argparse
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from factory.common import FORMATS, OUTPUT, ROOT, load_config, log, run, slugify, write_json


def next_topic(fmt: str) -> str:
    done_file = ROOT / "published" / f"{fmt}.txt"
    done = set(done_file.read_text().splitlines()) if done_file.exists() else set()
    for line in (ROOT / "topics" / f"{fmt}.txt").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in done:
            return line
    raise SystemExit(f"No unused topics left in topics/{fmt}.txt - add more.")


# ---------- free test mode ----------

def _fake_image(path: Path, cfg: dict) -> Path:
    img = Image.new("RGB", (cfg["video"]["width"], cfg["video"]["height"]),
                    tuple(random.randint(40, 160) for _ in range(3)))
    ImageDraw.Draw(img).ellipse((760, 340, 1160, 740), outline="white", width=12)
    img.save(path)
    return path


def _fake_audio(path: Path, seconds: float) -> Path:
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-t", str(seconds),
         "-af", "volume=0.05", "-c:a", "libmp3lame", str(path)])
    return path


def fake_sleep(out: Path, cfg: dict):
    outline = {"topic": "Test", "video_title": "Test Video | History for Sleep", "thumbnail_text": "Test Video",
               "description": "A test run of the video factory.", "tags": ["test"],
               "chapters": [{"title": f"Chapter {i}", "summary": "", "scenes": [{}] * 2} for i in range(1, 4)]}
    for d in ("audio", "images"):
        (out / d).mkdir()
    audio = [_fake_audio(out / "audio" / f"ch{c}.mp3", 18) for c in range(1, 4)]
    images = [[_fake_image(out / "images" / f"ch{c}_{s}.jpg", cfg) for s in (1, 2)] for c in range(1, 4)]
    return outline, audio, images


def fake_whatif(out: Path, cfg: dict):
    lines = ["You wake up one morning and something is very wrong.",
             "Your bed feels tiny and your feet hang off the end.",
             "Overnight, you have grown two whole feet taller.",
             "At first it feels amazing. You can see over everyone in the crowd.",
             "But your heart is already working harder than ever before.",
             "So would you want to be this tall? Tell us in the comments."]
    outline = {"topic": "Test", "video_title": "What If You Were 2 Feet Taller? (test)", "thumbnail_text": "WHAT IF?",
               "description": "A test run of the What If format.", "tags": ["test"],
               "scenes": [{"narration": n, "image_prompt": ""} for n in lines]}
    for d in ("audio", "images"):
        (out / d).mkdir()
    if cfg["voice"].get("provider") == "kokoro":   # the free voice costs nothing, so the test uses it for real
        from factory import whatif
        voiced = whatif.voice(outline, out, cfg)
        lines = []
    else:
        voiced = []
    for i, text in enumerate(lines):
        words = text.split()
        step = 3.5 / len(words)
        timing = [[w, k * step, (k + 0.8) * step] for k, w in enumerate(words)]
        voiced.append((_fake_audio(out / "audio" / f"s{i:03d}.mp3", 4), timing))
    if cfg["video"]["height"] > cfg["video"]["width"]:
        outline["thumbnail_text"] = "Two Feet Taller"
    images = [_fake_image(out / "images" / f"s{i:03d}.jpg", cfg) for i in range(len(outline["scenes"]))]
    return outline, voiced, images, _fake_image(out / "images" / "thumbnail_base.jpg", cfg)


# ---------- main ----------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--format", choices=FORMATS, default="what-if")
    parser.add_argument("--topic")
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    fmt = args.format
    cfg = load_config(fmt)

    from factory.publish import description, thumbnail

    if args.test:
        out = OUTPUT / f"test-{fmt}"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
    else:
        topic = args.topic or next_topic(fmt)
        out = OUTPUT / fmt / slugify(topic)
        out.mkdir(parents=True, exist_ok=True)   # re-running resumes where it stopped

    if fmt.startswith("what-if"):
        from factory import whatif
        if args.test:
            outline, voiced, images, thumb_base = fake_whatif(out, cfg)
        else:
            outline = whatif.plan(topic, out, cfg)
            voiced = whatif.voice(outline, out, cfg)
            images, thumb_base = whatif.pictures(outline, out, cfg)
        video = whatif.render(voiced, images, out, cfg, title=outline["thumbnail_text"])
        thumb = thumbnail(thumb_base, outline["thumbnail_text"], out / "thumbnail.jpg", top=True)
        starts = []
    else:
        from factory.render import render
        if args.test:
            outline, audio, images = fake_sleep(out, cfg)
        else:
            from factory.images import make_images
            from factory.voice import narrate
            from factory.writer import Writer
            writer = Writer(cfg)
            outline = writer.outline(topic, out)
            scripts = writer.chapters(outline, out)
            audio = narrate(scripts, out, cfg)
            images = make_images(outline, out, cfg)
        video, starts = render(audio, images, out, cfg)
        thumb = thumbnail(images[0][0], outline["thumbnail_text"], out / "thumbnail.jpg")

    desc = description(outline, starts, out, cfg)
    (out / "description.txt").write_text(f"{outline['video_title']}\n\n{desc}\n")
    log(f"Video ready: {video}")

    if args.test or args.no_upload:
        return
    from factory.publish import upload
    video_id = upload(video, thumb, outline, desc, cfg)
    with open(ROOT / "published" / f"{fmt}.txt", "a") as f:
        f.write(outline["topic"] + "\n")
    (out / "youtube_id.txt").write_text(video_id)


if __name__ == "__main__":
    main()
