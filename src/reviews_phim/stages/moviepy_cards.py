"""Optional MoviePy v2 helper for generating stylized title/rating cards or channel watermark overlays."""

from __future__ import annotations

from pathlib import Path

from moviepy import ColorClip, CompositeVideoClip, TextClip, VideoFileClip


def create_rating_card_mp4(
    movie_title: str,
    rating_text: str,
    out_path: Path,
    duration_sec: float = 3.0,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> Path:
    """Render an optional MoviePy v2 end-card showing the review rating."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bg = ColorClip(size=(width, height), color=(14, 18, 28), duration=duration_sec)
    title_clip = TextClip(
        text=f"{movie_title}\n{rating_text}",
        font_size=max(36, int(height * 0.06)),
        color="white",
        size=(int(width * 0.85), None),
        method="caption",
        duration=duration_sec,
    ).with_position("center")

    comp = CompositeVideoClip([bg, title_clip])
    try:
        comp.write_videofile(
            str(out_path),
            fps=fps,
            codec="libx264",
            audio=False,
            logger=None,
        )
    finally:
        comp.close()
        title_clip.close()
        bg.close()
    return out_path


def add_channel_watermark(
    video_path: Path,
    watermark_text: str,
    out_path: Path,
) -> Path:
    """Overlay a subtle corner channel watermark using MoviePy v2."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clip = VideoFileClip(str(video_path))
    badge = TextClip(
        text=watermark_text,
        font_size=max(20, int(clip.h * 0.03)),
        color="white",
        duration=clip.duration,
    ).with_opacity(0.65).with_position((36, 28))

    comp = CompositeVideoClip([clip, badge])
    try:
        comp.write_videofile(
            str(out_path),
            fps=clip.fps or 30,
            codec="libx264",
            audio_codec="aac",
            logger=None,
        )
    finally:
        comp.close()
        badge.close()
        clip.close()
    return out_path

