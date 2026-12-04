"""Stage 1: Watch & analyze movie using ffprobe, PySceneDetect, faster-whisper, and Gemini."""

from __future__ import annotations

import math
import os
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field
from scenedetect import ContentDetector, SceneManager, open_video

from reviews_phim.config import AppSettings
from reviews_phim.media_utils import create_analysis_proxy, extract_audio_wav, probe_media, run_cmd
from reviews_phim.schemas import SceneItem, SceneMap


class TranscriptLine(BaseModel):
    start_sec: float
    end_sec: float
    text: str


class SceneEnrichmentItem(BaseModel):
    scene_id: str
    visual_summary: str
    characters: list[str] = Field(default_factory=list)
    emotion: str = "neutral"
    action_intensity: str = "medium"
    copyright_risk_note: str = ""


class MovieEnrichmentPayload(BaseModel):
    overall_plot_summary: str
    themes: list[str] = Field(default_factory=list)
    scenes: list[SceneEnrichmentItem] = Field(default_factory=list)


def _parse_srt_time(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) != 3:
        return 0.0
    h, m, s = float(parts[0]), float(parts[1]), float(parts[2])
    return h * 3600.0 + m * 60.0 + s


def load_srt_transcript(srt_path: Path) -> list[TranscriptLine]:
    """Parse an existing .srt subtitle file into timestamped transcript lines."""
    text = srt_path.read_text(encoding="utf-8", errors="replace")
    blocks = [b.strip() for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    lines: list[TranscriptLine] = []
    for block in blocks:
        rows = block.split("\n")
        if len(rows) < 2 or "-->" not in rows[1]:
            continue
        start_s, end_s = rows[1].split("-->", 1)
        content = " ".join(r.strip() for r in rows[2:] if r.strip())
        if content:
            lines.append(
                TranscriptLine(
                    start_sec=_parse_srt_time(start_s),
                    end_sec=_parse_srt_time(end_s),
                    text=content,
                )
            )
    return lines


def transcribe_with_faster_whisper(
    movie_path: Path,
    work_dir: Path,
    model_size: str = "base",
    compute_type: str = "int8",
) -> list[TranscriptLine]:
    """Transcribe movie dialogue on CPU using SYSTRAN/faster-whisper."""
    from faster_whisper import WhisperModel

    wav_path = extract_audio_wav(movie_path, work_dir / "movie_16k.wav")
    model = WhisperModel(model_size, device="cpu", compute_type=compute_type)
    segments, _ = model.transcribe(str(wav_path), vad_filter=True)
    return [
        TranscriptLine(
            start_sec=float(seg.start),
            end_sec=float(seg.end),
            text=seg.text.strip(),
        )
        for seg in segments
        if seg.text.strip()
    ]


def detect_scenes_and_keyframes(
    movie_path: Path,
    keyframes_dir: Path,
    duration_sec: float,
    threshold: float = 27.0,
) -> list[SceneItem]:
    """Detect shot boundaries via Breakthrough/PySceneDetect and save middle keyframes."""
    keyframes_dir.mkdir(parents=True, exist_ok=True)
    video = open_video(str(movie_path))
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector(threshold=threshold))
    scene_manager.detect_scenes(video)
    scene_list = scene_manager.get_scene_list()

    if not scene_list:
        raw_ranges = [(0.0, duration_sec)]
    else:
        raw_ranges = [(start.seconds, end.seconds) for start, end in scene_list]

    cap = cv2.VideoCapture(str(movie_path))
    items: list[SceneItem] = []
    try:
        for idx, (start_s, end_s) in enumerate(raw_ranges, start=1):
            dur = max(0.1, end_s - start_s)
            mid_s = start_s + dur / 2.0
            scene_id = f"scene_{idx:03d}"
            kf_path = keyframes_dir / f"{scene_id}.jpg"
            cap.set(cv2.CAP_PROP_POS_MSEC, mid_s * 1000.0)
            ok, frame = cap.read()
            if ok and frame is not None:
                cv2.imwrite(str(kf_path), frame)
            items.append(
                SceneItem(
                    scene_id=scene_id,
                    start_sec=round(start_s, 3),
                    end_sec=round(end_s, 3),
                    duration_sec=round(dur, 3),
                    keyframe_path=str(kf_path) if kf_path.exists() else "",
                )
            )
    finally:
        cap.release()
    return items


def _attach_dialogue_to_scenes(scenes: list[SceneItem], transcript: list[TranscriptLine]) -> None:
    for scene in scenes:
        overlapping = [
            line.text
            for line in transcript
            if line.end_sec >= scene.start_sec and line.start_sec <= scene.end_sec
        ]
        scene.dialogue_excerpt = " ".join(overlapping)[:400]


def _fmt_mmss(sec: float) -> str:
    sec = max(0.0, sec)
    mins = int(sec // 60)
    rem = int(sec % 60)
    return f"{mins:02d}:{rem:02d}"


def _load_label_font(size: int = 18) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def build_storyboard_sheets(
    scenes: list[SceneItem],
    out_dir: Path,
    cols: int = 4,
    rows: int = 4,
    thumb_w: int = 480,
    thumb_h: int = 270,
) -> list[Path]:
    """Stitch scene keyframes into labeled grid sheets so Antigravity can inspect the movie via read_file."""
    if not scenes:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    per_sheet = max(1, cols * rows)
    header_h = 30
    cell_h = thumb_h + header_h
    font = _load_label_font(16)
    sheet_paths: list[Path] = []

    for sheet_idx in range(math.ceil(len(scenes) / per_sheet)):
        batch = scenes[sheet_idx * per_sheet : (sheet_idx + 1) * per_sheet]
        actual_rows = math.ceil(len(batch) / cols)
        canvas = Image.new("RGB", (cols * thumb_w, actual_rows * cell_h), (18, 20, 26))
        draw = ImageDraw.Draw(canvas)

        for pos, scene in enumerate(batch):
            r, c = divmod(pos, cols)
            x0 = c * thumb_w
            y0 = r * cell_h
            draw.rectangle([x0, y0, x0 + thumb_w - 1, y0 + header_h], fill=(28, 32, 44))
            label = f"{scene.scene_id} | {_fmt_mmss(scene.start_sec)}-{_fmt_mmss(scene.end_sec)}"
            draw.text((x0 + 8, y0 + 6), label, fill=(245, 245, 245), font=font)

            if scene.keyframe_path and Path(scene.keyframe_path).exists():
                try:
                    with Image.open(scene.keyframe_path) as kf:
                        thumb = kf.convert("RGB").resize((thumb_w, thumb_h))
                        canvas.paste(thumb, (x0, y0 + header_h))
                except Exception:
                    pass

        sheet_path = out_dir / f"sheet_{sheet_idx + 1:03d}.jpg"
        canvas.save(sheet_path, format="JPEG", quality=88)
        sheet_paths.append(sheet_path)

    return sheet_paths


def _save_transcript_txt(transcript: list[TranscriptLine], out_path: Path) -> str:
    if not transcript:
        return ""
    lines = [
        f"[{_fmt_mmss(t.start_sec)} -> {_fmt_mmss(t.end_sec)}] {t.text}"
        for t in transcript
    ]
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return str(out_path.resolve())


def _enrich_scenes_with_gemini(
    movie_path: Path,
    scenes: list[SceneItem],
    work_dir: Path,
    settings: AppSettings,
) -> tuple[str, list[str]]:
    from reviews_phim.llm.gemini_client import GeminiClient

    client = GeminiClient(
        api_key=settings.gemini_api_key,
        default_model=settings.gemini_vision_model,
    )
    proxy_path = create_analysis_proxy(
        movie_path,
        work_dir / "analysis_proxy.mp4",
        max_height=480,
        fps=2,
    )
    scene_manifest = "\n".join(
        f"- {s.scene_id}: {s.start_sec:.1f}s -> {s.end_sec:.1f}s | dialogue: {s.dialogue_excerpt or '(none)'}"
        for s in scenes[:120]
    )
    prompt = (
        "Bạn là chuyên gia phân tích điện ảnh. Hãy xem video proxy đính kèm và đối chiếu với danh sách "
        "cảnh bên dưới để mô tả chi tiết từng cảnh bằng tiếng Việt (hành động chính, nhân vật, cảm xúc, "
        "mức độ hành động low/medium/high, và cảnh báo bản quyền nếu cảnh có âm nhạc/logo nổi bật).\n\n"
        f"Danh sách cảnh:\n{scene_manifest}"
    )
    payload = client.analyze_video_structured(
        video_path=proxy_path,
        prompt=prompt,
        schema_cls=MovieEnrichmentPayload,
        model=settings.gemini_vision_model,
    )

    by_id = {item.scene_id: item for item in payload.scenes}
    for scene in scenes:
        enriched = by_id.get(scene.scene_id)
        if enriched:
            scene.visual_summary = enriched.visual_summary
            scene.characters = enriched.characters
            scene.emotion = enriched.emotion
            intensity = enriched.action_intensity.lower().strip()
            scene.action_intensity = intensity if intensity in {"low", "medium", "high"} else "medium"
            scene.copyright_risk_note = enriched.copyright_risk_note

    return payload.overall_plot_summary, payload.themes


def extract_interval_scenes_ffmpeg(
    movie_path: Path,
    keyframes_dir: Path,
    duration_sec: float,
    interval_sec: float = 30.0,
    thumb_w: int = 640,
    thumb_h: int = 360,
) -> list[SceneItem]:
    """Sample scenes at fixed intervals via fast FFmpeg input seeking (ideal for 1h+ episodes)."""
    keyframes_dir.mkdir(parents=True, exist_ok=True)
    step = max(2.0, interval_sec)
    items: list[SceneItem] = []
    start_s = 0.0
    idx = 0
    while start_s < duration_sec - 0.1:
        idx += 1
        end_s = min(duration_sec, start_s + step)
        dur = max(0.1, end_s - start_s)
        mid_s = min(max(0.1, start_s + dur / 2.0), max(0.1, duration_sec - 0.1))
        scene_id = f"scene_{idx:03d}"
        kf_path = keyframes_dir / f"{scene_id}.jpg"
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{mid_s:.3f}",
                "-i",
                str(movie_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale={thumb_w}:{thumb_h}",
                "-q:v",
                "3",
                str(kf_path),
            ]
        )
        items.append(
            SceneItem(
                scene_id=scene_id,
                start_sec=round(start_s, 3),
                end_sec=round(end_s, 3),
                duration_sec=round(dur, 3),
                keyframe_path=str(kf_path) if kf_path.exists() else "",
            )
        )
        start_s = end_s
    return items


def analyze_movie(
    movie_path: Path,
    run_dir: Path,
    movie_title: str | None = None,
    srt_path: Path | None = None,
    skip_asr: bool = False,
    offline: bool = False,
    use_gemini_api: bool = False,
    scene_threshold: float = 27.0,
    interval_sec: float | None = None,
    settings: AppSettings | None = None,
) -> SceneMap:
    """Run Stage 1 end-to-end and write scene_map.json, storyboards, and dialogue transcript into run_dir."""
    cfg = settings or AppSettings()
    run_dir.mkdir(parents=True, exist_ok=True)
    keyframes_dir = run_dir / "keyframes"

    info = probe_media(movie_path)
    if not info.has_video:
        raise ValueError(f"Input file has no video stream: {movie_path}")

    use_interval = interval_sec is not None and interval_sec > 0
    if use_interval:
        assert interval_sec is not None
        scenes = extract_interval_scenes_ffmpeg(
            movie_path=movie_path,
            keyframes_dir=keyframes_dir,
            duration_sec=info.duration_sec,
            interval_sec=interval_sec,
            thumb_w=640,
            thumb_h=360,
        )
    else:
        scenes = detect_scenes_and_keyframes(
            movie_path=movie_path,
            keyframes_dir=keyframes_dir,
            duration_sec=info.duration_sec,
            threshold=scene_threshold,
        )

    transcript: list[TranscriptLine] = []
    auto_srt = srt_path or movie_path.with_suffix(".srt")
    if auto_srt.exists():
        transcript = load_srt_transcript(auto_srt)
    elif not skip_asr and info.has_audio:
        try:
            transcript = transcribe_with_faster_whisper(
                movie_path=movie_path,
                work_dir=run_dir / "tmp",
                model_size=cfg.whisper_model_size,
                compute_type=cfg.whisper_compute_type,
            )
        except Exception:
            transcript = []

    _attach_dialogue_to_scenes(scenes, transcript)
    transcript_file = _save_transcript_txt(transcript, run_dir / "dialogue_transcript.txt")
    storyboard_sheets = build_storyboard_sheets(
        scenes,
        run_dir / "storyboards",
        thumb_w=640 if use_interval else 480,
        thumb_h=360 if use_interval else 270,
    )

    resolved_title = movie_title or movie_path.stem.replace("_", " ").replace("-", " ").strip()
    overall_plot = ""
    themes: list[str] = []

    api_key = (cfg.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if use_gemini_api and not offline and api_key:
        overall_plot, themes = _enrich_scenes_with_gemini(
            movie_path=movie_path,
            scenes=scenes,
            work_dir=run_dir / "tmp",
            settings=cfg,
        )
    else:
        for idx, s in enumerate(scenes, start=1):
            if not s.visual_summary:
                s.visual_summary = (
                    f"Phân cảnh {idx} ({s.start_sec:.1f}s - {s.end_sec:.1f}s)"
                    + (f" với thoại: {s.dialogue_excerpt}" if s.dialogue_excerpt else "")
                )
        overall_plot = (
            f"Bản đồ phân tích gồm {len(scenes)} phân cảnh trích xuất từ phim '{resolved_title}' "
            f"(thời lượng {info.duration_sec:.1f}s)."
        )
        themes = ["drama", "review"]

    scene_map = SceneMap(
        movie_title=resolved_title,
        movie_path=str(movie_path.resolve()),
        duration_sec=round(info.duration_sec, 3),
        fps=round(info.fps, 3),
        width=info.width,
        height=info.height,
        scenes=scenes,
        overall_plot_summary=overall_plot,
        themes=themes,
        storyboard_paths=[str(p.resolve()) for p in storyboard_sheets],
        transcript_path=transcript_file,
    )
    (run_dir / "scene_map.json").write_text(
        scene_map.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return scene_map

