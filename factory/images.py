"""Step 3: one picture per scene. Real public-domain art first, AI painting if none fits."""
import base64
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image

from .common import log, read_json, write_json

COMMONS = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "SleepHistoryVideoFactory/1.0 (personal educational video project)"}
PD_LICENSES = ("public domain", "pd", "cc0")


def _fit(img: Image.Image, w: int, h: int) -> Image.Image:
    """Crop to the video's shape and size, keeping the centre."""
    img = img.convert("RGB")
    scale = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def from_commons(query: str, min_width: int) -> tuple[bytes, dict] | None:
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 10,
        "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 2400,
    }
    r = requests.get(COMMONS, params=params, headers=UA, timeout=30)
    r.raise_for_status()
    pages = sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        license_name = meta.get("LicenseShortName", {}).get("value", "").lower()
        if not license_name.startswith(PD_LICENSES) or info.get("width", 0) < min_width:
            continue
        w, h = info.get("width", 1), info.get("height", 1)
        if not 1.0 <= w / h <= 2.4:          # skip tall portraits that would crop badly
            continue
        img = requests.get(info.get("thumburl") or info["url"], headers=UA, timeout=60)
        img.raise_for_status()
        credit = {
            "title": page["title"].removeprefix("File:"),
            "artist": meta.get("Artist", {}).get("value", "Unknown"),
            "license": meta.get("LicenseShortName", {}).get("value", ""),
            "url": info.get("descriptionurl", ""),
        }
        return img.content, credit
    return None


CLOUDFLARE = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"


def from_cloudflare(prompt: str, cfg: dict) -> bytes:
    """Free pictures: Flux (Apache 2.0, fine for monetized videos) on Cloudflare's free daily allowance."""
    c = cfg["images"]
    url = CLOUDFLARE.format(account=os.environ["CLOUDFLARE_ACCOUNT_ID"],
                            model=c.get("cf_model", "@cf/black-forest-labs/flux-1-schnell"))
    body = {"prompt": f"{prompt}. Style: {c['ai_style']}"[:2000], "steps": int(c.get("cf_steps", 4))}
    headers = {"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}
    for attempt in range(5):
        r = requests.post(url, json=body, headers=headers, timeout=180)
        if r.status_code == 200 and r.json().get("result", {}).get("image"):
            return base64.b64decode(r.json()["result"]["image"])
        if "allocation" in r.text.lower() or "neurons" in r.text.lower():
            raise RuntimeError("Cloudflare's free picture allowance for today is used up. The pictures made so far "
                               "are saved: run the video again tomorrow and it carries on where it stopped.")
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 4:
            time.sleep(10 * (attempt + 1))
            continue
        raise RuntimeError(f"Cloudflare picture error {r.status_code}: {r.text[:300]}")
    raise RuntimeError("Cloudflare pictures kept failing")


def from_ai(prompt: str, cfg: dict) -> bytes:
    c = cfg["images"]
    if c.get("provider", "openai") == "cloudflare":
        return from_cloudflare(prompt, cfg)
    body = {"model": c["ai_model"], "prompt": f"{prompt}. Style: {c['ai_style']}",
            "size": c.get("size", "1536x1024"), "quality": c["ai_quality"], "n": 1}
    headers = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
    for attempt in range(4):
        r = requests.post("https://api.openai.com/v1/images/generations", json=body, headers=headers, timeout=300)
        if r.status_code == 200:
            return base64.b64decode(r.json()["data"][0]["b64_json"])
        if r.status_code in (429, 500, 502, 503) and attempt < 3:
            time.sleep(15 * (attempt + 1))
            continue
        raise RuntimeError(f"Image API error {r.status_code}: {r.text[:300]}")
    raise RuntimeError("Image API kept failing")


def make_images(outline: dict, out: Path, cfg: dict) -> list[list[Path]]:
    img_dir = out / "images"
    img_dir.mkdir(exist_ok=True)
    credits_path = out / "credits.json"
    credits = read_json(credits_path) if credits_path.exists() else {}
    w, h = cfg["video"]["width"], cfg["video"]["height"]

    jobs = []
    for ci, ch in enumerate(outline["chapters"]):
        for si, scene in enumerate(ch["scenes"]):
            jobs.append((img_dir / f"ch{ci + 1:02d}_{si + 1:02d}.jpg", scene))

    def work(job):
        path, scene = job
        if path.exists():
            return
        data, credit = None, None
        if cfg["images"]["public_domain_first"]:
            try:
                found = from_commons(scene["search"], min_width=1200)
                if found:
                    data, credit = found
            except Exception as e:  # a failed search just falls back to AI
                log(f"Commons search failed for '{scene['search']}': {e}")
        if data is None:
            data = from_ai(scene["prompt"], cfg)
            credit = {"ai": True}
        _fit(Image.open(io.BytesIO(data)), w, h).save(path, quality=92)
        credits[path.name] = credit

    log(f"Gathering {len(jobs)} pictures")
    with ThreadPoolExecutor(cfg["images"]["parallel"]) as pool:
        list(pool.map(work, jobs))
    write_json(credits_path, credits)

    per_chapter = []
    for ci, ch in enumerate(outline["chapters"]):
        per_chapter.append([img_dir / f"ch{ci + 1:02d}_{si + 1:02d}.jpg" for si in range(len(ch["scenes"]))])
    return per_chapter
