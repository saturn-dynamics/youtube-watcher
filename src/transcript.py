"""Fetch a YouTube video's transcript.

Usage:
    .venv/bin/python src/transcript.py <youtube-url-or-id>
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import CouldNotRetrieveTranscript

PREFERRED_LANGUAGES = ["en", "en-US", "en-GB"]
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@dataclass
class Segment:
    start: float  # seconds
    duration: float  # seconds
    text: str


@dataclass
class Transcript:
    video_id: str
    language: str
    language_code: str
    is_generated: bool  # True = YouTube auto-captions
    segments: list[Segment]

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments)

    def timestamped(self) -> str:
        """Transcript as '[mm:ss] text' lines, handy for lining up with frames."""
        return "\n".join(f"[{_fmt(s.start)}] {s.text}" for s in self.segments)


def _fmt(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def extract_video_id(url_or_id: str) -> str:
    """Return the 11-character video ID from any common YouTube URL form."""
    s = url_or_id.strip()
    if _ID_RE.match(s):
        return s

    u = urlparse(s if "://" in s else "https://" + s)
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = u.path.lstrip("/").split("/")[0]
    elif host.endswith("youtube.com") or host == "youtube-nocookie.com":
        if u.path == "/watch":
            candidate = parse_qs(u.query).get("v", [None])[0]
        else:
            parts = u.path.strip("/").split("/")
            if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
                candidate = parts[1]

    if candidate and _ID_RE.match(candidate):
        return candidate
    raise ValueError(f"Could not find a YouTube video ID in: {url_or_id!r}")


def get_transcript(url_or_id: str, languages: list[str] | None = None) -> Transcript:
    """Fetch the best available transcript.

    Order: manual captions in a preferred language, then auto-generated ones
    in a preferred language, then whatever exists (translated to English if
    YouTube allows it, otherwise the original language).
    """
    video_id = extract_video_id(url_or_id)
    languages = languages or PREFERRED_LANGUAGES
    api = YouTubeTranscriptApi()
    available = api.list(video_id)

    chosen = None
    for finder in (available.find_manually_created_transcript,
                   available.find_generated_transcript):
        try:
            chosen = finder(languages)
            break
        except CouldNotRetrieveTranscript:
            pass

    if chosen is None:
        first = next(iter(available))  # any language at all
        chosen = first.translate("en") if first.is_translatable else first

    fetched = chosen.fetch()
    segments = [Segment(s.start, s.duration, s.text.replace("\n", " ").strip())
                for s in fetched.snippets if s.text.strip()]
    return Transcript(
        video_id=video_id,
        language=chosen.language,
        language_code=chosen.language_code,
        is_generated=chosen.is_generated,
        segments=segments,
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        t = get_transcript(sys.argv[1])
    except CouldNotRetrieveTranscript as e:
        sys.exit(f"No transcript available: {e}")
    kind = "auto-generated" if t.is_generated else "manual"
    print(f"Video {t.video_id} | {t.language} ({t.language_code}, {kind}) | "
          f"{len(t.segments)} segments, {len(t.text.split())} words")
    if t.segments:
        print(f"Length covered: {_fmt(t.segments[-1].start + t.segments[-1].duration)}\n")
    print(t.timestamped())
