# Sleep-History Video Factory: setup

The factory makes one long, calm history video per run:

1. **Claude** plans the video (title, chapters, picture ideas) and writes the narration chapter by chapter.
2. **ElevenLabs** reads it aloud.
3. **Pictures**: real public-domain paintings and maps from Wikimedia Commons where one fits,
   otherwise an AI painting in a consistent oil-painting style (OpenAI image API).
4. **ffmpeg** adds a slow pan-and-zoom to each picture, times it to the narration, and joins everything.
5. It makes a thumbnail and a description with chapter timestamps and art credits, then **uploads to
   YouTube as a private video**. You review it and publish in YouTube Studio.

It runs on **GitHub Actions**: free cloud computers that run the factory on a button press or a schedule.

---

## Costs per 3-hour video (rough)

| Item | Cost |
|---|---|
| Claude script (~25,000 words) | about $1-3 |
| ElevenLabs voice (~150,000 characters) | about a third of the Pro plan ($99/month, 500k credits). The `eleven_flash_v2_5` model uses half the credits. |
| AI pictures (only where no real artwork fits, about 85 pictures in total) | about $1-5 |
| GitHub Actions | free on a public repository |

A 6-hour video costs about double. Start with 3 hours (`target_minutes = 180` in `config.toml`).

---

## Step 1: Accounts and keys

Add each key in GitHub: **repository → Settings → Secrets and variables → Actions → New repository secret**.
Never paste keys into chat or into files.

| Secret name | Where to get it |
|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys (add a few dollars of credit) |
| `ELEVENLABS_API_KEY` | elevenlabs.io → profile → API Keys |
| `ELEVENLABS_VOICE_ID` | elevenlabs.io → Voices → pick a calm, deep narrator voice → copy its Voice ID |
| `OPENAI_API_KEY` | platform.openai.com → API keys (add a few dollars of credit) |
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
2. Type a topic or leave it empty to use the next line of `topics.txt`. Untick *Upload* for the first run.
3. It takes about 1-2 hours. Download the results from the run page and watch parts of the video.

If a run fails part-way, click **Re-run jobs**: it continues from the finished script, audio and pictures.

## Step 4: Put it on autopilot

When you're happy with a couple of videos, open `.github/workflows/make-video.yml` and remove the `#` from the
two `schedule` lines (twice a week by default). Add topics to `topics.txt` whenever you like.

---

## Staying monetizable

YouTube's rules on "inauthentic" content demonetize channels that pump out mass-produced, repetitive videos. Protect the channel:

- **Watch at least the start and a few random spots** of every video before publishing. Fix anything wrong.
- Keep topics varied and specific, and keep the narrator voice and art style consistent so the channel feels like a show.
- The factory sets YouTube's *altered or synthetic content* flag and notes AI narration in the description. Keep both.
- Use only music you have the rights to (YouTube Audio Library is free). Add a track as `assets/music.mp3` and set `music_file` in `config.toml`.

## Settings (`config.toml`)

- `target_minutes`: video length
- `seconds_per_image`: how often the picture changes
- `voice.speed`, `voice.stability`: narration feel
- `images.ai_style`: the look of AI pictures
- `youtube.privacy`: `private` (recommended), `unlisted` or `public`

Try the whole pipeline for free, with no keys: `python run.py --test` (makes a 1-minute placeholder video).
