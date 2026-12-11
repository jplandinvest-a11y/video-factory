"""Step 5: thumbnail, description, and upload to YouTube as a private video."""
import os
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from .common import log, read_json, timestamp

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def thumbnail(image: Path, text: str, target: Path, top: bool = False) -> Path:
    img = Image.open(image).convert("RGB").resize((1280, 720))
    if not top:
        img = ImageEnhance.Brightness(img).enhance(0.6)
    draw = ImageDraw.Draw(img)
    fonts = FONT_PATHS[::-1] if top else FONT_PATHS   # bold sans for "What If", serif for history
    font_path = next((p for p in fonts if Path(p).exists()), None)
    size = 120
    while True:
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size)
        box = draw.multiline_textbbox((0, 0), text.upper(), font=font, align="center")
        if box[2] - box[0] < 1150 or size < 50:
            break
        size -= 8
    x = (1280 - (box[2] - box[0])) / 2
    y = 40 - box[1] if top else 720 - box[3] - 50
    fill = (255, 255, 255) if top else (255, 236, 190)
    draw.multiline_text((x, y), text.upper(), font=font, fill=fill, align="center",
                        stroke_width=8 if top else 6, stroke_fill=(10, 10, 10))
    img.save(target, quality=90)
    return target


def description(outline: dict, starts: list[float], out: Path, cfg: dict) -> str:
    lines = [outline["description"].strip()]
    if outline.get("chapters"):
        lines += ["", "Chapters:"]
        for start, ch in zip(starts, outline["chapters"]):
            lines.append(f"{timestamp(start)} {ch['title']}")
    credits = read_json(out / "credits.json") if (out / "credits.json").exists() else {}
    art = [c for c in credits.values() if not c.get("ai")]
    lines += ["", "Narration is AI-generated, from a script researched and written with AI assistance."]
    if not credits:
        lines.append("Illustrations are AI-generated.")
    elif any(c.get("ai") for c in credits.values()):
        lines.append("Some illustrations are AI-generated paintings.")
    if cfg["video"].get("music_credit"):
        lines += ["", "Music:", cfg["video"]["music_credit"].strip()]
    if cfg["video"]["height"] > cfg["video"]["width"]:
        lines += ["", "#shorts #whatif"]
    if art:
        lines += ["", "Public-domain artwork via Wikimedia Commons:"]
        seen = set()
        for c in art:
            if c["url"] not in seen:
                seen.add(c["url"])
                lines.append(f"- {c['title']} ({c['url']})")
    text = "\n".join(lines)
    return text[:4900]  # YouTube's limit is 5,000 characters


def _access_token() -> str:
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YOUTUBE_CLIENT_ID"],
        "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
        "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def upload(video: Path, thumb: Path, outline: dict, desc: str, cfg: dict) -> str:
    y = cfg["youtube"]
    token = _access_token()
    size = video.stat().st_size
    tags = list(dict.fromkeys(outline["tags"] + y["default_tags"]))
    meta = {
        "snippet": {"title": outline["video_title"][:100], "description": desc,
                    "tags": tags, "categoryId": y["category_id"]},
        "status": {"privacyStatus": y["privacy"], "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": y["contains_synthetic_media"]},
    }
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        json=meta, timeout=60,
        headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(size)},
    )
    r.raise_for_status()
    session = r.headers["Location"]

    chunk = 64 * 1024 * 1024
    sent = 0
    with open(video, "rb") as f:
        while sent < size:
            f.seek(sent)
            data = f.read(chunk)
            end = sent + len(data) - 1
            r = requests.put(session, data=data, timeout=600, headers={
                "Authorization": f"Bearer {token}", "Content-Range": f"bytes {sent}-{end}/{size}"})
            if r.status_code == 308:
                rng = r.headers.get("Range")
                sent = int(rng.split("-")[1]) + 1 if rng else 0
                log(f"Uploaded {sent * 100 // size}%")
            elif r.status_code in (200, 201):
                sent = size
            else:
                raise RuntimeError(f"Upload failed {r.status_code}: {r.text[:300]}")
    video_id = r.json()["id"]
    log(f"Uploaded: https://youtu.be/{video_id} ({y['privacy']})")

    with open(thumb, "rb") as f:
        t = requests.post(
            f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}",
            data=f.read(), timeout=60,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"})
    if t.status_code != 200:
        log(f"Thumbnail not set ({t.status_code}). Custom thumbnails need a phone-verified channel; "
            "add it in YouTube Studio for now.")
    return video_id
