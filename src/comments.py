"""Fetch a YouTube video's top comments with yt-dlp (no API key needed).

Usage:
    .venv/bin/python src/comments.py <youtube-url> [--max 500]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

import yt_dlp

MAX_COMMENTS = 500


@dataclass
class Comment:
    text: str
    likes: int
    author: str
    by_uploader: bool  # written by the video's channel
    pinned: bool


def get_comments(url: str, max_comments: int = MAX_COMMENTS) -> list[Comment]:
    """Top-level comments in YouTube's 'top' order (no replies).

    Returns [] if the video has comments turned off or has none.
    """
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "getcomments": True,
        "extractor_args": {"youtube": {
            # total, top-level threads, replies
            "max_comments": [str(max_comments), "all", "0"],
            "comment_sort": ["top"],
        }},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    out = []
    for c in info.get("comments") or []:
        if c.get("parent", "root") != "root":
            continue  # skip any replies that slip through
        text = (c.get("text") or "").strip()
        if text:
            out.append(Comment(
                text=text,
                likes=c.get("like_count") or 0,
                author=c.get("author") or "",
                by_uploader=bool(c.get("author_is_uploader")),
                pinned=bool(c.get("is_pinned")),
            ))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url")
    ap.add_argument("--max", type=int, default=MAX_COMMENTS)
    args = ap.parse_args()

    comments = get_comments(args.url, args.max)
    print(f"{len(comments)} comments fetched")
    for c in comments[:10]:
        tag = " [uploader]" if c.by_uploader else ""
        print(f"  {c.likes:>5} likes{tag} | {c.text[:100].replace(chr(10), ' ')}")
