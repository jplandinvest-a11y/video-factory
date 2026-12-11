"""Make one sleep-history video from start to finish.

    python run.py                      # next topic from topics.txt
    python run.py --topic "Life in Ancient Rome"
    python run.py --no-upload          # make the video but don't upload it
    python run.py --test               # quick 1-minute dry run with no API keys
"""
import argparse
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from factory.common import OUTPUT, ROOT, load_config, log, run, slugify, write_json

TOPICS = ROOT / "topics.txt"
DONE = ROOT / "published.txt"


def next_topic() -> str:
    done = set(DONE.read_text().splitlines()) if DONE.exists() else set()
    for line in TOPICS.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in done:
            return line
    raise SystemExit("No unused topics left in topics.txt - add more.")


def fake_assets(out: Path, cfg: dict):
    """Placeholder script, silent audio and coloured pictures, to test rendering for free."""
    outline = {
        "topic": "Test", "video_title": "Test Video | History for Sleep", "title_options": [],
        "thumbnail_text": "Test Video", "description": "A test run of the video factory.", "tags": ["test"],
        "chapters": [{"title": f"Chapter {i}", "summary": "", "scenes": [{"search": "", "prompt": ""}] * 2}
                     for i in range(1, 4)],
    }
    write_json(out / "outline.json", outline)
    (out / "audio").mkdir(exist_ok=True)
    (out / "images").mkdir(exist_ok=True)
    audio, images = [], []
    for ci in range(3):
        a = out / "audio" / f"ch{ci + 1:02d}.mp3"
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-t", "18",
             "-af", "volume=0.05", "-c:a", "libmp3lame", str(a)])
        audio.append(a)
        row = []
        for si in range(2):
            p = out / "images" / f"ch{ci + 1:02d}_{si + 1:02d}.jpg"
            img = Image.new("RGB", (cfg["video"]["width"], cfg["video"]["height"]),
                            tuple(random.randint(40, 160) for _ in range(3)))
            ImageDraw.Draw(img).ellipse((760, 340, 1160, 740), outline="white", width=12)
            img.save(p)
            row.append(p)
        images.append(row)
    return outline, audio, images


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic")
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    cfg = load_config()

    from factory.publish import description, thumbnail
    from factory.render import render

    if args.test:
        out = OUTPUT / "test"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        outline, audio, images = fake_assets(out, cfg)
    else:
        from factory.images import make_images
        from factory.voice import narrate
        from factory.writer import Writer

        topic = args.topic or next_topic()
        out = OUTPUT / slugify(topic)
        out.mkdir(parents=True, exist_ok=True)   # re-running resumes where it stopped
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
    with open(DONE, "a") as f:
        f.write(outline["topic"] + "\n")
    (out / "youtube_id.txt").write_text(video_id)


if __name__ == "__main__":
    main()
