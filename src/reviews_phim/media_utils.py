"""FFmpeg and ffprobe subprocess helpers."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class MediaInfo:
    duration_sec: float
    fps: float
    width: int
    height: int
    has_audio: bool
    has_video: bool


def run_cmd(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run an external CLI command and raise a descriptive error on failure."""
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        cmd_str = " ".join(cmd)
        raise RuntimeError(
            f"Command failed (exit {proc.returncode}): {cmd_str}\nSTDERR:\n{proc.stderr[-1500:]}"
        )
    return proc


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        den = float(den_s)
        return float(num_s) / den if den else 30.0
    return float(rate_str)


def probe_media(path: Path) -> MediaInfo:
    """Inspect video/audio streams and duration via ffprobe."""
    if not path.exists():
        raise FileNotFoundError(f"Media file not found: {path}")

    proc = run_cmd(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = float(fmt.get("duration") or 0.0)
    if duration <= 0.0 and video_stream:
        duration = float(video_stream.get("duration") or 0.0)
    if duration <= 0.0 and audio_stream:
        duration = float(audio_stream.get("duration") or 0.0)

    fps = _parse_fps(video_stream.get("avg_frame_rate")) if video_stream else 0.0
    width = int(video_stream.get("width") or 0) if video_stream else 0
    height = int(video_stream.get("height") or 0) if video_stream else 0

    return MediaInfo(
        duration_sec=duration,
        fps=fps,
        width=width,
        height=height,
        has_audio=audio_stream is not None,
        has_video=video_stream is not None,
    )


def extract_audio_wav(
    media_path: Path,
    output_wav: Path,
    sample_rate: int = 16000,
    mono: bool = True,
) -> Path:
    """Extract PCM WAV audio from a media file using FFmpeg."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    channels = "1" if mono else "2"
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(media_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            str(sample_rate),
            "-ac",
            channels,
            str(output_wav),
        ]
    )
    return output_wav


def create_analysis_proxy(
    movie_path: Path,
    output_mp4: Path,
    start_sec: float | None = None,
    duration_sec: float | None = None,
    max_height: int = 480,
    fps: int = 2,
) -> Path:
    """Create a lightweight video proxy for fast, low-cost Gemini video understanding."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y"]
    if start_sec is not None:
        cmd.extend(["-ss", f"{start_sec:.3f}"])
    cmd.extend(["-i", str(movie_path)])
    if duration_sec is not None:
        cmd.extend(["-t", f"{duration_sec:.3f}"])
    cmd.extend(
        [
            "-vf",
            f"fps={fps},scale=-2:{max_height}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-c:a",
            "aac",
            "-b:a",
            "64k",
            str(output_mp4),
        ]
    )
    run_cmd(cmd)
    return output_mp4


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg libass/subtitles filter arguments on Windows."""
    posix = path.resolve().as_posix()
    return posix.replace(":", "\\:")

