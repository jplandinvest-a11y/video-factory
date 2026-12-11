"""Step 4: slow pan-and-zoom over each picture, timed to the narration, then mix the audio."""
from pathlib import Path

from .common import duration, log, run


def _ken_burns(image: Path, seconds: float, target: Path, cfg: dict, index: int) -> None:
    v = cfg["video"]
    fps, w, h = v["fps"], v["width"], v["height"]
    frames = max(1, round(seconds * fps))
    # Alternate gentle zoom-in and zoom-out so it never feels repetitive.
    if index % 2 == 0:
        zoom = f"1+0.12*on/{frames}"
    else:
        zoom = f"1.12-0.12*on/{frames}"
    vf = (
        f"scale={w * 2}:{h * 2},"                         # upscale first so the zoom is smooth
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps},"
        "format=yuv420p"
    )
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(image), "-vf", vf, "-frames:v", str(frames),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-r", str(fps), str(target)])


def render(chapter_audio: list[Path], chapter_images: list[list[Path]], out: Path, cfg: dict) -> tuple[Path, list[float]]:
    work = out / "render"
    work.mkdir(exist_ok=True)
    pause = cfg["video"]["pause_between_chapters"]

    # Audio: chapters joined with a short silence between them.
    silence = work / "silence.mp3"
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", str(pause),
         "-c:a", "libmp3lame", "-b:a", "128k", str(silence)])
    starts, t, audio_list = [], 0.0, []
    lengths = []
    for a in chapter_audio:
        starts.append(t)
        length = duration(a) + pause
        lengths.append(length)
        t += length
        audio_list += [a, silence]
    narration = work / "narration.m4a"
    listing = work / "audio.txt"
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in audio_list))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-ac", "2",
         "-c:a", "aac", "-b:a", "128k", str(narration)])

    # Video: each chapter's pictures share that chapter's running time.
    clips, n = [], 0
    for ci, (length, images) in enumerate(zip(lengths, chapter_images)):
        each = length / len(images)
        for image in images:
            clip = work / f"{image.stem}.mp4"
            if not clip.exists():
                _ken_burns(image, each, clip, cfg, n)
            clips.append(clip)
            n += 1
        log(f"Rendered pictures for chapter {ci + 1}/{len(lengths)}")
    vlist = work / "video.txt"
    vlist.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))

    final = out / "video.mp4"
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(vlist), "-i", str(narration)]
    music = cfg["video"].get("music_file")
    if music:
        cmd += ["-stream_loop", "-1", "-i", music, "-filter_complex",
                f"[2:a]volume={cfg['video']['music_volume_db']}dB[m];[1:a][m]amix=inputs=2:duration=first[a]",
                "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    else:
        cmd += ["-map", "0:v", "-map", "1:a", "-c:a", "copy"]
    cmd += ["-c:v", "copy", "-shortest", "-movflags", "+faststart", str(final)]
    log("Joining everything into the final video")
    run(cmd)
    return final, starts
