# YouTube Watcher

Paste a YouTube URL and get one summary from Claude, built from:

1. **The transcript** (always)
2. **Video frames**, one every 10 seconds, so Claude can see slides, charts, code and demos that the transcript misses (optional)
3. **Comment sentiment**: positive/negative/neutral split, praise, criticism and recurring doubts, with spam ignored (optional)

It runs locally as a small Streamlit app. Everything goes to Claude in a single API call.

## What you get

- **Summary**: the key points as bullet points
- **Flagged claims**: statements that sound strong, unverified or promotional, with reasons
- **On screen** (with frames): what the video shows that isn't said aloud, with timestamps
- **Comment sentiment** (with comments): the split, praise, criticism, doubts, and how many spam comments were ignored
- **Verdict**: one or two sentences on what the video is worth
- The token count and cost of each run

## Requirements

- macOS or Linux with Python 3.10 or later (tested on macOS with Python 3.13)
- [ffmpeg](https://ffmpeg.org/), only needed for frames (`brew install ffmpeg`)
- A [Claude API key](https://platform.claude.com/) with credits. The API is billed separately from a Claude.ai subscription.

Run it on your own computer. YouTube often blocks requests from cloud servers.

## Setup

```bash
git clone <this repo's URL>
cd Youtube-Watcher
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env   # your key; .env is gitignored
.venv/bin/python src/check_api.py           # optional: confirms the key works (costs < $0.001)
```

## Run

```bash
.venv/bin/streamlit run app.py
```

Your browser opens at `http://localhost:8501`. Paste a URL, tick **Include video frames** and/or **Include comment sentiment** if you want them, choose a model and click **Summarize**.

On a Mac you can also double-click `YouTube Watcher.command` to start it. Close that Terminal window to stop the app.

From the command line, without the UI:

```bash
.venv/bin/python src/summary.py "https://www.youtube.com/watch?v=..." [--frames] [--sentiment] [--model claude-sonnet-5-5]
```

## Cost

Approximate cost for a 40-minute video on Claude Opus 5.5 (the default):

| Options | Cost |
|---|---|
| Transcript only | ~$0.15 |
| + comment sentiment | ~$0.20 |
| + frames (240 frames at 720p) | ~$1.20 |

Sonnet 5.5 costs about half as much and Haiku 5.5 a small fraction. The app shows the real cost after each run.

## How it works

```
URL ─┬─ transcript.py  captions via youtube-transcript-api
     ├─ frames.py      (optional) yt-dlp downloads ≤720p video, ffmpeg saves 1 frame / 10 s
     ├─ comments.py    (optional) yt-dlp fetches up to 500 top comments, no API key
     └─ summary.py     one Claude request: transcript with each frame placed at its
                       timestamp + comments → structured result
app.py                 Streamlit UI
```

| File | What it does |
|---|---|
| `src/transcript.py` | Fetches captions: manual captions first, then auto-generated, then any language translated to English |
| `src/frames.py` | Downloads the video (no audio, 720p max) to a temp folder, saves `output/<video_id>/frames/frame_<seconds>s.jpg`, then deletes the video |
| `src/comments.py` | Top-level comments with like counts, in YouTube's "top" order |
| `src/summary.py` | Builds the request, calls Claude with a structured-output schema, reports tokens and cost |
| `src/check_api.py` | Sends one tiny request to check your API key |
| `app.py` | The Streamlit UI |

## Limitations

- **Videos need captions.** Videos without any captions aren't supported yet.
- **Long videos with frames:** the API allows up to 600 images per request, which covers 100 minutes at one frame every 10 seconds. Longer videos get 600 evenly spaced frames.
- **yt-dlp reads YouTube's public pages.** If YouTube changes them, frames or comments can stop working until yt-dlp is updated: `.venv/bin/pip install -U yt-dlp`.
- Built for personal use. Respect YouTube's terms and the rights of video creators.

## License

[MIT](LICENSE)
