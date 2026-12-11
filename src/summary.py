"""Summarize a YouTube video with Claude: transcript always, frames and
comment sentiment optional.

Usage:
    .venv/bin/python src/summary.py <youtube-url> [--frames] [--sentiment] [--model claude-opus-5-5]
"""

from __future__ import annotations

import argparse
import base64
import sys
from dataclasses import dataclass
from pathlib import Path

import anthropic
import yt_dlp
from dotenv import load_dotenv
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comments import Comment, get_comments  # noqa: E402
from frames import Frame, extract_frames  # noqa: E402
from transcript import Transcript, get_transcript  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MODEL = "claude-opus-5-5"
# (input, output) dollars per million tokens
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
FRAME_INTERVAL = 10       # seconds between frames, for every video
MAX_IMAGES = 600          # API limit per request for 1M-context models
TRANSCRIPT_BLOCK = 30     # seconds per transcript paragraph when frames are off


# ---------- Output shape Claude must return ----------

class Sentiment(BaseModel):
    positive_pct: int
    negative_pct: int
    neutral_pct: int


class CommentAnalysis(BaseModel):
    sentiment: Sentiment
    praise_themes: list[str]
    criticism_themes: list[str]
    doubts: list[str]
    spam_ignored: int  # comments skipped as spam/ads/bots


class VideoAnalysis(BaseModel):
    summary: list[str]
    flagged_claims: list[str]
    on_screen: list[str] | None          # only when frames were sent
    comments: CommentAnalysis | None     # only when comments were sent
    verdict: str


@dataclass
class Result:
    title: str
    channel: str
    url: str
    analysis: VideoAnalysis
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    frames_sent: int
    comments_sent: int
    notes: list[str]


# ---------- Helpers ----------

def _ts(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _video_info(url: str) -> dict:
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


def _text_between(t: Transcript, start: float, end: float) -> str:
    return " ".join(s.text for s in t.segments if start <= s.start < end)


def _transcript_blocks(t: Transcript) -> str:
    """Transcript as ~30 s paragraphs, each starting with its timestamp."""
    if not t.segments:
        return "(empty transcript)"
    end = t.segments[-1].start + t.segments[-1].duration
    out, start = [], 0.0
    while start < end:
        text = _text_between(t, start, start + TRANSCRIPT_BLOCK)
        if text:
            out.append(f"[{_ts(start)}] {text}")
        start += TRANSCRIPT_BLOCK
    return "\n".join(out)


def _image_block(path: Path) -> dict:
    data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def _sample(frames: list[Frame], limit: int) -> list[Frame]:
    if len(frames) <= limit:
        return frames
    step = len(frames) / limit
    return [frames[int(i * step)] for i in range(limit)]


def _comments_text(comments: list[Comment]) -> str:
    lines = []
    for c in comments:
        tags = "".join([" [channel owner]" if c.by_uploader else "", " [pinned]" if c.pinned else ""])
        text = c.text.replace("\n", " ")
        lines.append(f"- ({c.likes} likes{tags}) {text}")
    return "\n".join(lines)


INSTRUCTIONS = """You are analysing a YouTube video for someone deciding what it says and whether it is worth trusting.

Fill in the fields as follows:
- summary: the key points in order, as concise bullet points. Include specific numbers, names and claims.
- flagged_claims: claims that sound strong, unverified, promotional or misleading, each with a short reason. Empty list if none.
- on_screen: {on_screen}
- comments: {comments}
- verdict: one or two sentences on what the video is worth to a viewer.

Write in plain English. Base everything on the material provided; do not invent details."""

ON_SCREEN_YES = ("what the frames show that the transcript does not: slides, charts, code, "
                 "products, demos, on-screen text. Cite timestamps like [12:30].")
ON_SCREEN_NO = "null (no frames were provided)."
COMMENTS_YES = ("analyse the viewer comments. Ignore spam, ads, bot-like and off-topic promotional "
                "comments, and count how many you ignored in spam_ignored. Percentages are over the "
                "remaining comments and should add up to 100. Weigh highly liked comments more.")
COMMENTS_NO = "null (no comments were provided)."


# ---------- Main entry point ----------

def summarize(url: str, use_frames: bool = False, use_sentiment: bool = False,
              model: str = DEFAULT_MODEL, progress=print) -> Result:
    """Fetch the pieces, send them to Claude in one request, return the analysis."""
    notes: list[str] = []

    progress("Fetching video info...")
    info = _video_info(url)
    title, channel = info.get("title") or "", info.get("channel") or info.get("uploader") or ""

    progress("Fetching transcript...")
    transcript = get_transcript(url)
    if transcript.is_generated:
        notes.append("Transcript is YouTube's auto-generated captions.")

    frames: list[Frame] = []
    if use_frames:
        progress(f"Downloading video and grabbing a frame every {FRAME_INTERVAL}s...")
        all_frames = extract_frames(url, FRAME_INTERVAL)
        frames = _sample(all_frames, MAX_IMAGES)
        if len(frames) < len(all_frames):
            notes.append(f"Video has {len(all_frames)} frames; sent {len(frames)} evenly spaced "
                         f"frames (the API limit).")

    comments: list[Comment] = []
    if use_sentiment:
        progress("Fetching comments...")
        comments = get_comments(url)
        if not comments:
            notes.append("No comments available (turned off or none yet).")

    # ----- build the message -----
    header = (f"Title: {title}\nChannel: {channel}\nURL: {url}\n"
              f"Length: {_ts(info.get('duration') or 0)}\n\n"
              f"Description:\n{(info.get('description') or '').strip()[:3000]}")
    content: list[dict] = [{"type": "text", "text": header}]

    if frames:
        content.append({"type": "text", "text":
                        "TRANSCRIPT WITH FRAMES: each frame follows the transcript text spoken "
                        "in the seconds up to and around it."})
        bounds = [f.seconds for f in frames] + [float("inf")]
        for i, f in enumerate(frames):
            text = _text_between(transcript, f.seconds, bounds[i + 1])
            content.append({"type": "text", "text": f"[{f.timestamp}] {text or '(no speech)'}"})
            content.append(_image_block(f.path))
    else:
        content.append({"type": "text", "text": "TRANSCRIPT:\n" + _transcript_blocks(transcript)})

    if use_sentiment:
        content.append({"type": "text", "text":
                        f"VIEWER COMMENTS ({len(comments)}, YouTube 'top' order):\n"
                        + (_comments_text(comments) or "(none)")})

    content.append({"type": "text", "text": INSTRUCTIONS.format(
        on_screen=ON_SCREEN_YES if frames else ON_SCREEN_NO,
        comments=COMMENTS_YES if comments else COMMENTS_NO,
    )})

    # ----- call Claude -----
    progress(f"Asking {model}...")
    client = anthropic.Anthropic()
    response = client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        output_config={"effort": "medium"},
        # If a safety check declines the request, the API retries on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": content}],
        output_format=VideoAnalysis,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined to analyse this video.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Claude's answer was cut off (hit max_tokens).")
    analysis = response.parsed_output
    if analysis is None:
        raise RuntimeError("Claude's reply did not match the expected format.")

    u = response.usage
    in_price, out_price = PRICES.get(response.model, PRICES.get(model, (0, 0)))
    cost = u.input_tokens * in_price / 1e6 + u.output_tokens * out_price / 1e6
    return Result(title, channel, url, analysis, response.model, u.input_tokens,
                  u.output_tokens, cost, len(frames), len(comments), notes)


# ---------- Command line ----------

def _print(r: Result) -> None:
    a = r.analysis
    print(f"\n=== {r.title} ({r.channel}) ===\n")
    print("SUMMARY")
    for b in a.summary:
        print(f"  - {b}")
    if a.flagged_claims:
        print("\nFLAGGED CLAIMS")
        for b in a.flagged_claims:
            print(f"  - {b}")
    if a.on_screen:
        print("\nON SCREEN")
        for b in a.on_screen:
            print(f"  - {b}")
    if a.comments:
        c, s = a.comments, a.comments.sentiment
        print(f"\nCOMMENTS: {s.positive_pct}% positive / {s.negative_pct}% negative / "
              f"{s.neutral_pct}% neutral ({c.spam_ignored} spam ignored)")
        for label, items in (("Praise", c.praise_themes), ("Criticism", c.criticism_themes),
                             ("Doubts", c.doubts)):
            if items:
                print(f"  {label}:")
                for b in items:
                    print(f"    - {b}")
    print(f"\nVERDICT\n  {a.verdict}")
    for n in r.notes:
        print(f"\nNote: {n}")
    print(f"\n[{r.model} | {r.frames_sent} frames, {r.comments_sent} comments | "
          f"{r.input_tokens:,} in / {r.output_tokens:,} out tokens | about ${r.cost_usd:.3f}]")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url")
    ap.add_argument("--frames", action="store_true", help="include video frames")
    ap.add_argument("--sentiment", action="store_true", help="include comment sentiment")
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=list(PRICES))
    args = ap.parse_args()
    try:
        _print(summarize(args.url, args.frames, args.sentiment, args.model))
    except anthropic.APIConnectionError as e:
        sys.exit(f"Could not reach the Claude API: {e}")
    except anthropic.APIStatusError as e:
        sys.exit(f"Claude API error {e.status_code}: {e.message}")
