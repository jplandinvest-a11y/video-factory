# Faceless YouTube Video Factory: setup

The factory makes one finished video per run, in one of two formats:

| Format | Example | Length | Look |
|---|---|---|---|
| **what-if** (default) | "What If Everyone Got a Superpower Except You?" | ~10 minutes | a story where "you" are the hero, with a recurring cast; a new AI cartoon picture every ~6 seconds and big on-screen captions. Set `style = "science"` for fact-packed explainers instead. |
| **what-if-short** | "What If Your Phone Battery Was Your Life?" | ~45 seconds, vertical | a mini-story with a title bar on top and captions in the middle. Post on the same channel as the long What If videos. |
| **sleep-history** | "A Day in the Life of a Medieval Peasant" | ~3 hours | real paintings plus AI paintings, slow zoom, calm narrator, chapters |

How a run works:

1. **Claude** writes the script. For *what-if*, a second Claude pass then fact-checks it, because viewers
   of these channels are quick to point out science mistakes in the comments.
2. **ElevenLabs** reads it aloud. For *what-if* it also returns the timing of every word, which drives the captions.
3. **Pictures**: AI images in one consistent style (OpenAI image API). *Sleep-history* uses real public-domain
   paintings from Wikimedia Commons first.
4. **ffmpeg** adds slow pan-and-zoom to each picture, times it to the narration, adds captions and joins everything.
5. It makes the thumbnail and description, then **uploads to YouTube as a private video**. You review it and publish in YouTube Studio.

It runs on **GitHub Actions**: free cloud computers that run the factory on a button press or a schedule.
Each format has its own settings (`formats/`), topic list (`topics/`) and record of finished topics (`published/`).

**Use one YouTube channel per format.** A channel that mixes sleep stories and What If videos confuses YouTube's
recommendations. The factory uploads to whichever channel the YouTube connection was made with (Step 2).

---

## Costs (rough)

The factory starts on the **free setup**: a free open-source voice (Kokoro) and free pictures (Flux on
Cloudflare's free daily allowance). Both licences allow monetized videos. The only cost is Claude.

| | What If Short (45 s) | What If (10 min) | Sleep history (3 hours) |
|---|---|---|---|
| Claude script | about $0.10-0.30 | about $0.50-1.50 | about $1-3 |
| Voice (free Kokoro) | $0 | $0 | $0 |
| Pictures (free Cloudflare) | $0, ~10 pictures | $0, ~100 pictures (may take 2 days of free allowance) | $0 |
| GitHub Actions | free on a public repository | free on a public repository | free on a public repository |
| **Per video** | **about $0.20** | **about $1** | **about $2** |

**Upgrading later**, once the channel earns: set `provider = "elevenlabs"` under `[voice]` (more expressive voice,
from $22/month) and/or `provider = "openai"` under `[images]` (about $4-7 per long video) in the format's file.

The What If formats are far cheaper, so they're the better place to start. A good rhythm: one long What If video
a week plus a Short most days. Long videos of 8 minutes or more can show mid-video ads, which pays more per view.

**Music:** free Creative Commons tracks (for example Kevin MacLeod at incompetech.com, or the YouTube Audio Library)
work well. Put a track in `assets/`, set `music_file`, and paste the credit the licence asks for into `music_credit`.

---

## Step 1: Accounts and keys

Add each key in GitHub: **repository → Settings → Secrets and variables → Actions → New repository secret**.
Never paste keys into chat or into files.

| Secret name | Where to get it |
|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys (add a few dollars of credit) |
| `CLOUDFLARE_ACCOUNT_ID` | dash.cloudflare.com → sign up free → **Account ID** is shown on the right of the account home page (or under **Workers & Pages**). Not secret, but store it here anyway. |
| `CLOUDFLARE_API_TOKEN` | dash.cloudflare.com → profile icon → **My Profile → API Tokens → Create Token** → template **Workers AI** → Create. Copy it straight into GitHub. |
| *(only if you upgrade)* `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` | elevenlabs.io → profile → API Keys; Voices → copy a Voice ID |
| *(only if you upgrade)* `OPENAI_API_KEY` | platform.openai.com → API keys |
| `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` | Step 2 below |

## Step 2: Connect YouTube (one time, about 15 minutes)

1. Create the YouTube channel and **verify it with your phone number** (youtube.com/verify).
   This unlocks custom thumbnails and videos longer than 15 minutes.
2. Go to **console.cloud.google.com** → create a project (e.g. "video-factory").
3. **APIs & Services → Library** → enable **YouTube Data API v3**.
4. **APIs & Services → OAuth consent screen**: choose *External*, fill in the app name and your email,
   add yourself as a test user, then click **Publish app** so it shows *In production*.
   (If it stays in *Testing*, the connection expires every 7 days.)
5. **APIs & Services → Credentials → Create credentials → OAuth client ID** → *Web application*.
   Under *Authorized redirect URIs* add `https://developers.google.com/oauthplayground`.
   Copy the **Client ID** and **Client secret** into the two GitHub secrets.
6. Open **developers.google.com/oauthplayground** → gear icon → tick *Use your own OAuth credentials* →
   paste the Client ID and secret.
   In the left box type `https://www.googleapis.com/auth/youtube.upload` → *Authorize APIs* →
   sign in with the channel's Google account (click *Advanced → continue* on the "unverified app" warning; it is your own app).
   Click *Exchange authorization code for tokens* and copy the **Refresh token** into `YOUTUBE_REFRESH_TOKEN`.

### Important: YouTube's API audit

YouTube keeps every video uploaded by a new, unaudited API project **locked to private**, so it can't be made public.
To unlock public videos, submit the free **YouTube API Services audit** form
(search "YouTube API Services Audit and Quota Extension Form"). Approval takes days to weeks.

Until then, run the factory with **Upload** unticked. It saves the finished video for 7 days under the run's
*Artifacts*; download it and upload it yourself in YouTube Studio.

## Step 3: First run

1. GitHub → your repository → **Actions → Make video → Run workflow**.
2. Pick the format, type a topic or leave it empty to use the next line of its topic list, and untick *Upload* for the first run.
3. A What If video takes about 10-20 minutes; a sleep-history video about 1-2 hours.
   Download the results from the run page and watch the video.

If a run fails part-way, click **Re-run jobs**: it continues from the finished script, audio and pictures.

## Step 4: Put it on autopilot

When you're happy with a couple of videos, open `.github/workflows/make-video.yml` and remove the `#` from the
three `schedule` lines: a Short every weekday morning and a long video every Saturday, all uploaded as private
for you to review. **Changing the voice:** in `formats/what-if.toml`, set `kokoro_voice` (try am_michael,
am_fenrir, am_puck, af_heart, af_bella, bm_george). Add topics to `topics/what-if.txt` whenever you like.

---

## Staying monetizable

YouTube's rules on "inauthentic" content demonetize channels that pump out mass-produced, repetitive videos. Protect the channel:

- **Watch at least the start and a few random spots** of every video before publishing. Fix anything wrong.
- Keep topics varied and specific, and keep the narrator voice, art style and recurring character
  (`character` in `formats/what-if.toml`) consistent so the channel feels like a show.
- Use your own style and character. Don't copy another channel's characters, art or titles word for word.
- The factory sets YouTube's *altered or synthetic content* flag and notes AI narration in the description. Keep both.
- Use only music you have the rights to (YouTube Audio Library is free). Add a track as `assets/music.mp3` and set `music_file` in the format's settings file.

## Settings (`formats/what-if.toml` and `formats/sleep-history.toml`)

- `target_minutes`: video length
- `seconds_per_scene` / `seconds_per_image`: how often the picture changes
- `captions`: on-screen words (What If)
- `voice.voice_id`, `voice.speed`, `voice.stability`: narrator and feel
- `images.ai_style`, `images.character`: the look of the pictures and the recurring main character
- `youtube.privacy`: `private` (recommended), `unlisted` or `public`

Try the pipeline for free, with no keys: `python run.py --test` (What If) or
`python run.py --test --format sleep-history`. Both make short placeholder videos.
