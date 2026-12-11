"""Download a YouTube video (max 720p) and grab one frame every N seconds.

Usage:
    .venv/bin/python src/frames.py <youtube-url> [--interval 10]

Frames are saved as output/<video_id>/frames/frame_<seconds>s.jpg, so each
file name says where in the video it was taken.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yt_dlp

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ROOT = PROJECT_ROOT / "output"
MAX_HEIGHT = 720


@dataclass
class Frame:
    path: Path
    seconds: float  # position in the video

    @property
    def timestamp(self) -> str:
        """'mm:ss' (or 'h:mm:ss'), same style as the transcript lines."""
        m, s = divmod(int(self.seconds), 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _check_ffmpeg() -> None:
    for exe in ("ffmpeg", "ffprobe"):
        if shutil.which(exe) is None:
            raise RuntimeError(f"{exe} not found. Install it with: brew install ffmpeg")


def _download_video(url: str, out_dir: Path, max_height: int) -> tuple[Path, dict]:
    """Download video only (no audio track needed for frames), capped at max_height."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "format": f"bv*[height<={max_height}]/b[height<={max_height}]",
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info))
    if not path.exists():
        raise RuntimeError("Download failed: no video file produced.")
    return path, info


def _extract(video_path: Path, frames_dir: Path, interval: int) -> list[Frame]:
    # fps=1/interval emits frames at t = 0, interval, 2*interval, ...
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(video_path),
         "-vf", f"fps=1/{interval}",
         "-q:v", "3",
         str(frames_dir / "tmp_%05d.jpg")],
        check=True,
    )
    frames = []
    for i, p in enumerate(sorted(frames_dir.glob("tmp_*.jpg"))):
        seconds = i * interval
        final = p.with_name(f"frame_{seconds:05d}s.jpg")
        p.rename(final)
        frames.append(Frame(final, seconds))
    return frames


def extract_frames(url: str, interval: int = 10, max_height: int = MAX_HEIGHT,
                   out_root: Path = OUTPUT_ROOT) -> list[Frame]:
    """Download the video to a temp folder, save one frame every `interval`
    seconds under out_root/<video_id>/frames/, delete the video, and return
    the frames in time order."""
    if interval < 1:
        raise ValueError("interval must be at least 1 second")
    _check_ffmpeg()

    with tempfile.TemporaryDirectory() as tmp:
        video_path, info = _download_video(url, Path(tmp), max_height)
        frames_dir = out_root / info["id"] / "frames"
        if frames_dir.exists():
            shutil.rmtree(frames_dir)  # clear frames from an earlier run
        frames_dir.mkdir(parents=True)
        return _extract(video_path, frames_dir, interval)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url")
    ap.add_argument("--interval", type=int, default=10, help="seconds between frames")
    args = ap.parse_args()

    frames = extract_frames(args.url, args.interval)
    print(f"{len(frames)} frames saved to {frames[0].path.parent if frames else '-'}")
    shown = frames if len(frames) <= 6 else frames[:3] + [None] + frames[-3:]
    for f in shown:
        print("  ..." if f is None else f"  [{f.timestamp}] {f.path.name}")
