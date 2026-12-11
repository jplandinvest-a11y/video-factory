"""Step 1: Claude plans the video and writes the narration, chapter by chapter."""
import json
from pathlib import Path

import anthropic

from .common import log, read_json, write_json

STYLE = """You write narration for a YouTube channel of calm, long history stories that people fall asleep to.

Voice and pace:
- Warm, gentle and unhurried, like a kind narrator reading by a fire. Long flowing sentences, soft transitions.
- Sometimes invite the listener in ("Imagine you are standing in the market of Rome at dawn...").
- No cliffhangers, shocks, gore, loud excitement or calls to action. Violence and hardship are mentioned plainly and gently.

Accuracy:
- Stay true to the historical record. When historians disagree or sources are thin, say so softly
  ("we can't be certain, but it's likely that..."). Never invent quotes, names, dates or numbers.
- Prefer everyday life details: food, work, homes, clothing, sounds, smells, seasons.

Format (this text is read aloud by a voice engine):
- Plain prose paragraphs only. No headings, lists, markdown, stage directions, emojis or brackets.
- Write numbers and years in words where a narrator would say them ("in the year one thousand and sixty-six").
- Avoid abbreviations (write "for example", not "e.g.")."""

OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "video_title": {"type": "string"},
        "title_options": {"type": "array", "items": {"type": "string"}},
        "thumbnail_text": {"type": "string"},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "chapters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "scenes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "search": {"type": "string"},
                                "prompt": {"type": "string"},
                            },
                            "required": ["search", "prompt"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["title", "summary", "scenes"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["video_title", "title_options", "thumbnail_text", "description", "tags", "chapters"],
    "additionalProperties": False,
}


class Writer:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.client = anthropic.Anthropic()

    def _ask(self, system: list, prompt: str, **extra) -> str:
        """One streamed request with server-side refusal fallback; returns the text."""
        with self.client.beta.messages.stream(
            model=self.cfg["claude"]["model"],
            max_tokens=32000,
            thinking={"type": "adaptive"},
            output_config={"effort": self.cfg["claude"]["effort"], **extra.pop("output_config", {})},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=system,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            msg = stream.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"Claude declined this request: {msg.stop_details}")
        if msg.stop_reason == "max_tokens":
            raise RuntimeError("Claude ran out of room; lower chapter_words in formats/sleep-history.toml.")
        return "".join(b.text for b in msg.content if b.type == "text").strip()

    def outline(self, topic: str, out: Path) -> dict:
        path = out / "outline.json"
        if path.exists():
            return read_json(path)
        v = self.cfg["video"]
        n_chapters = max(3, round(v["target_minutes"] * v["words_per_minute"] / v["chapter_words"]))
        scenes = max(2, round(v["chapter_words"] / v["words_per_minute"] * 60 / v["seconds_per_image"]))
        log(f"Planning '{topic}': {n_chapters} chapters, {scenes} pictures each")
        prompt = f"""Plan a {v['target_minutes']}-minute sleep-history video about: {topic}

Return:
- video_title: the best YouTube title (under 70 characters), in the style of sleep-history channels, e.g. "Boring History For Sleep | A Day in the Life of a Medieval Peasant".
- title_options: 5 alternative titles.
- thumbnail_text: 2 to 4 words for the thumbnail.
- description: 2 short calm paragraphs for the YouTube description (no timestamps, no hashtags).
- tags: 12 YouTube tags.
- chapters: exactly {n_chapters} chapters in a gentle, logical order. Each has a title, a 3-4 sentence summary
  of what it covers (no overlap between chapters), and exactly {scenes} scenes in the order they'd appear.
  For each scene: "search" is a short Wikimedia Commons search for a real public-domain painting, map,
  engraving or photo of that subject (use specific names of artworks, places or people when you know them);
  "prompt" is a vivid one-sentence description of the scene for an AI painter if no real artwork fits."""
        text = self._ask(
            [{"type": "text", "text": STYLE}], prompt,
            output_config={"format": {"type": "json_schema", "schema": OUTLINE_SCHEMA}},
        )
        data = json.loads(text)
        data["topic"] = topic
        write_json(path, data)
        return data

    def chapters(self, outline: dict, out: Path) -> list[Path]:
        script_dir = out / "script"
        script_dir.mkdir(exist_ok=True)
        words = self.cfg["video"]["chapter_words"]
        plan = "\n".join(
            f"Chapter {i + 1}: {c['title']} - {c['summary']}" for i, c in enumerate(outline["chapters"])
        )
        # The style guide and full plan stay identical for every chapter, so they are cached.
        system = [
            {"type": "text", "text": STYLE},
            {"type": "text", "text": f"Video: {outline['video_title']}\n\nFull chapter plan:\n{plan}",
             "cache_control": {"type": "ephemeral"}},
        ]
        paths, previous = [], ""
        total = len(outline["chapters"])
        for i, ch in enumerate(outline["chapters"]):
            path = script_dir / f"ch{i + 1:02d}.txt"
            if not path.exists():
                log(f"Writing chapter {i + 1}/{total}: {ch['title']}")
                if i == 0:
                    position = ("This is the opening chapter. Begin with a soft welcome: invite the listener to get "
                                "comfortable, dim the lights and let the story carry them, then ease into the topic.")
                elif i == total - 1:
                    position = "This is the final chapter. End slowly and peacefully, wishing the listener a restful sleep."
                else:
                    position = f"The previous chapter ended with:\n\"...{previous[-1200:]}\"\nContinue smoothly from there."
                text = self._ask(system, (
                    f"Write chapter {i + 1} of {total}: \"{ch['title']}\".\nIt covers: {ch['summary']}\n\n"
                    f"{position}\n\nLength: about {words} words. Do not repeat material from other chapters. "
                    "Reply with the narration only."
                ))
                path.write_text(text)
            previous = path.read_text()
            paths.append(path)
        return paths
