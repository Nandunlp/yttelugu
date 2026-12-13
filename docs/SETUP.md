# TELUGU DEVOTEE: complete setup and daily use

## The pipeline

```
 DAILY (automatic, 08:00 IST)              YOU (once per episode)                 APPROVAL
 ┌────────────────────────────┐   ┌──────────────────────────────────┐   ┌─────────────────────┐
 │ 1 Script + SEO + metadata  │   │ 3 Make 60 pictures/clips         │   │ 5 You watch private │
 │   (Gemini)                 │──▶│   (Flow / Wan2.1 / any tool)     │──▶│   video, click      │
 │ 2 Telugu voices per        │   │   named S01 ... S60              │   │   Approve, then set │
 │   character (Parler-TTS)   │   │ 4 Run "Build Video and Upload"   │   │   Public in Studio  │
 └────────────────────────────┘   └──────────────────────────────────┘   └─────────────────────┘
```

Steps 1-2 are fully automatic. Step 3 (the pictures) is the one thing this repo cannot create for free
on its own; use the prompts it writes for you (`output/production_manifest.csv`, the Flow prompt pack).

## One-time setup

1. **Gemini key**: https://aistudio.google.com/apikey, then repo secret `GEMINI_API_KEY`.
2. **Hugging Face token** (read access), then repo secret `HF_TOKEN`. Accept the terms of
   `ai4bharat/indic-parler-tts` on huggingface.co once.
3. **YouTube**: follow `docs/YOUTUBE_UPLOAD_SETUP.md` (secrets `YT_CLIENT_ID`, `YT_CLIENT_SECRET`,
   `YT_REFRESH_TOKEN`, plus the `youtube-publish` approval environment).
4. **Switch the daily schedule on**: Settings > Secrets and variables > Actions > **Variables** >
   New variable `DAILY_ENABLED` = `true`. (Optional variable `GEMINI_MODEL` if you want another model name.)

## What runs when

| Workflow | When | Does |
|---|---|---|
| `scheduled-daily.yml` | Daily 02:30 UTC (needs `DAILY_ENABLED=true`) or manual | Next episode from `episodes/queue.json` becomes script + SEO + metadata, saved in `episodes/epNN/` |
| `audio-after-script.yml` | After the script workflow | Telugu voice for every scene, a different voice per character (`skills/yt-script/voices.json`) |
| `build-and-upload.yml` | Manual | Builds the MP4 + Telugu captions, then (optionally) uploads to YouTube as Private after your approval |
| `daily.yml` | Manual | The original one-off episode generator (unchanged) |

## Making the episode

1. Open `episodes/epNN/production_manifest.csv` (or download the artifact). Each scene has an image prompt and
   a motion prompt. Generate one picture or clip per scene in your tool.
2. Name them `S01.png` (or `.mp4`) to `S60`. Put them in a ZIP and give the workflow a direct link
   (a GitHub Release asset works well), or put them in `assets/scenes/`. Do not commit big files.
   Stills get a slow zoom automatically; video clips are trimmed or held to the scene length.
3. Actions > **TELUGU DEVOTEE Build Video and Upload to YouTube** > Run workflow. Download the
   `telugu-devotee-final-episode` artifact and **watch it fully**. Then approve the `upload` job.
4. The video arrives in YouTube Studio as **Private**. Check it, then set Public yourself.

Optional: put `assets/music.mp3` (music you have the rights to) and it is mixed in quietly.

## Running locally instead

```bash
python3 scripts/generate_episode.py                  # needs GEMINI_API_KEY and the EPISODE_* env vars
python3 scripts/prepare_youtube_metadata.py
python3 scripts/build_episode_video.py               # needs ffmpeg, output/audio/, assets/
python3 scripts/upload_to_youtube.py --dry-run       # shows what would be uploaded
python3 -m unittest discover -s tests -t .
```

## Things to know

- **Outlines**: `episodes/queue.json` holds Episodes 2 to 6. Check each outline against Valmiki Ramayanam
  before it runs; add more at the end of the file.
- **Quota**: if Gemini returns a 429, the run saves what it has and the next run resumes it.
- **Audio time**: Parler-TTS on a free CPU runner is slow (an episode can take hours; the limit is 6h per run).
  If it times out, re-run; finished scenes are kept only within a run, so consider the Kaggle GPU notebook for speed.
- **Voices**: AI voices can mispronounce Telugu. Listen to a sample before trusting a whole episode.
- **Disclosure**: uploads are marked as AI-generated content. Keep that on.
- **Never commit** API keys, tokens or large videos.
