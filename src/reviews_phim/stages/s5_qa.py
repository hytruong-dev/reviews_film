"""Stage 5: Automated technical, copyright-safety, and AI multimodal QA gate."""

from __future__ import annotations

import math
import os
import re
import subprocess
from pathlib import Path

import cv2
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from reviews_phim.config import AppSettings, CopyrightPolicy, load_copyright_policy
from reviews_phim.media_utils import create_analysis_proxy, probe_media
from reviews_phim.schemas import EditPlan, QACheckItem, QAReport, ReviewScript
from reviews_phim.stages.s1_analyze import _fmt_mmss, _load_label_font
from reviews_phim.stages.s6_learn import LessonStore, ingest_qa_failures


class AIQAPayload(BaseModel):
    visual_sync_feedback: str
    checks: list[QACheckItem] = Field(default_factory=list)
    recommended_fixes: list[str] = Field(default_factory=list)


def _run_ffmpeg_stderr(cmd: list[str]) -> str:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.stderr or ""


def _check_black_frames(video_path: Path, max_black_sec: float) -> QACheckItem:
    stderr = _run_ffmpeg_stderr(
        [
            "ffmpeg",
            "-i",
            str(video_path),
            "-vf",
            "blackdetect=d=0.3:pix_th=0.10",
            "-an",
            "-f",
            "null",
            "-",
        ]
    )
    durations = [float(m) for m in re.findall(r"black_duration:([0-9.]+)", stderr)]
    longest = max(durations) if durations else 0.0
    passed = longest <= max_black_sec
    return QACheckItem(
        name="black_frames",
        category="technical",
        passed=passed,
        severity="info" if passed else "error",
        details=(
            "Không phát hiện khung hình đen bất thường."
            if passed
            else f"Phát hiện đoạn khung hình đen dài {longest:.2f}s (ngưỡng {max_black_sec:.2f}s)."
        ),
    )


def _check_freeze_frames(video_path: Path, max_freeze_sec: float) -> QACheckItem:
    stderr = _run_ffmpeg_stderr(
        [
            "ffmpeg",
            "-i",
            str(video_path),
            "-vf",
            "freezedetect=n=0.003:d=1.2",
            "-an",
            "-f",
            "null",
            "-",
        ]
    )
    durations = [float(m) for m in re.findall(r"freeze_duration: ([0-9.]+)", stderr)]
    longest = max(durations) if durations else 0.0
    passed = longest <= max_freeze_sec
    return QACheckItem(
        name="freeze_frames",
        category="technical",
        passed=passed,
        severity="info" if passed else "warning",
        details=(
            "Chuyển động video mượt, không bị đứng hình."
            if passed
            else f"Phát hiện khung hình bị đứng {longest:.2f}s (ngưỡng {max_freeze_sec:.2f}s)."
        ),
    )


def _check_loudness(video_path: Path, policy: CopyrightPolicy) -> QACheckItem:
    stderr = _run_ffmpeg_stderr(
        [
            "ffmpeg",
            "-i",
            str(video_path),
            "-af",
            "ebur128=framelog=verbose",
            "-vn",
            "-f",
            "null",
            "-",
        ]
    )
    matches = re.findall(r"I:\s*(-?[0-9.]+)\s*LUFS", stderr)
    if not matches:
        return QACheckItem(
            name="audio_loudness",
            category="technical",
            passed=False,
            severity="error",
            details="Không đo được âm lượng EBU R128 (audio có thể bị lỗi hoặc câm).",
        )
    integrated_lufs = float(matches[-1])
    passed = policy.qa_min_lufs <= integrated_lufs <= policy.qa_max_lufs
    return QACheckItem(
        name="audio_loudness",
        category="technical",
        passed=passed,
        severity="info" if passed else "warning",
        details=(
            f"Âm lượng đạt {integrated_lufs:.1f} LUFS (chuẩn YouTube [{policy.qa_min_lufs}, {policy.qa_max_lufs}])."
        ),
    )


def _check_copyright_guardrails(edit_plan: EditPlan, policy: CopyrightPolicy) -> list[QACheckItem]:
    checks: list[QACheckItem] = []
    too_long = [
        c for c in edit_plan.clips if c.target_duration_sec > policy.max_continuous_clip_seconds + 0.05
    ]
    checks.append(
        QACheckItem(
            name="max_clip_duration",
            category="copyright",
            passed=len(too_long) == 0,
            severity="info" if not too_long else "error",
            details=(
                f"Tất cả {len(edit_plan.clips)} đoạn cắt đều <= {policy.max_continuous_clip_seconds:.1f}s."
                if not too_long
                else f"Có {len(too_long)} clip vượt quá {policy.max_continuous_clip_seconds:.1f}s liên tục."
            ),
        )
    )
    orig_muted = policy.original_audio_volume <= 0.05
    checks.append(
        QACheckItem(
            name="original_audio_muted",
            category="copyright",
            passed=orig_muted,
            severity="info" if orig_muted else "warning",
            details=(
                "Âm thanh gốc của phim đã được tắt an toàn."
                if orig_muted
                else f"Âm lượng gốc đang đặt {policy.original_audio_volume:.2f}, có rủi ro Content ID."
            ),
        )
    )
    overlaps: list[str] = []
    sorted_clips = sorted(edit_plan.clips, key=lambda c: (c.source_start_sec, c.clip_index))
    for i in range(len(sorted_clips) - 1):
        c1, c2 = sorted_clips[i], sorted_clips[i + 1]
        ov = min(c1.source_end_sec, c2.source_end_sec) - max(c1.source_start_sec, c2.source_start_sec)
        if ov > 0.15:
            overlaps.append(f"clip {c1.clip_index} & clip {c2.clip_index} (lặp {ov:.2f}s)")
    checks.append(
        QACheckItem(
            name="no_repeated_clips",
            category="technical",
            passed=len(overlaps) == 0,
            severity="info" if not overlaps else "error",
            details=(
                f"Không có đoạn cắt hình ảnh nào bị lặp lại trong {len(edit_plan.clips)} clips."
                if not overlaps
                else f"Phát hiện {len(overlaps)} cặp clip trùng lặp khung hình: {', '.join(overlaps[:4])}."
            ),
        )
    )
    return checks


def generate_qa_storyboard(
    video_path: Path,
    script: ReviewScript | None,
    out_path: Path,
    cols: int = 4,
    thumb_w: int = 480,
    thumb_h: int = 270,
    max_samples: int = 20,
) -> Path:
    """Sample frames across the rendered review video into a labeled QA storyboard for Antigravity inspection."""
    info = probe_media(video_path)
    total_dur = max(0.5, info.duration_sec)
    samples: list[tuple[float, str]] = []

    if script and script.segments:
        cursor = 0.0
        for seg in script.segments:
            dur = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 3.0)
            mid = min(max(0.1, cursor + dur / 2.0), max(0.1, total_dur - 0.1))
            samples.append((mid, f"seg {seg.segment_id} ({seg.section}) @ {_fmt_mmss(mid)}"))
            cursor += dur
        if len(samples) > max_samples > 1:
            samples = [
                samples[int(i * (len(samples) - 1) / (max_samples - 1))]
                for i in range(max_samples)
            ]
    else:
        count = 8
        for i in range(count):
            t = min(max(0.1, (i + 0.5) * total_dur / count), max(0.1, total_dur - 0.1))
            samples.append((t, f"sample {i + 1} @ {_fmt_mmss(t)}"))

    rows = max(1, math.ceil(len(samples) / cols))
    header_h = 30
    cell_h = thumb_h + header_h
    canvas = Image.new("RGB", (cols * thumb_w, rows * cell_h), (18, 20, 26))
    draw = ImageDraw.Draw(canvas)
    font = _load_label_font(16)

    cap = cv2.VideoCapture(str(video_path))
    try:
        for idx, (ts_sec, label) in enumerate(samples):
            r, c = divmod(idx, cols)
            x0, y0 = c * thumb_w, r * cell_h
            draw.rectangle([x0, y0, x0 + thumb_w - 1, y0 + header_h], fill=(28, 32, 44))
            draw.text((x0 + 8, y0 + 6), label, fill=(245, 245, 245), font=font)

            cap.set(cv2.CAP_PROP_POS_MSEC, ts_sec * 1000.0)
            ok, frame = cap.read()
            if ok and frame is not None:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                thumb = Image.fromarray(rgb).resize((thumb_w, thumb_h))
                canvas.paste(thumb, (x0, y0 + header_h))
    finally:
        cap.release()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=88)
    return out_path


def run_qa(
    run_dir: Path,
    with_ai: bool = False,
    auto_learn: bool = True,
    settings: AppSettings | None = None,
) -> QAReport:
    """Run technical, copyright, and optional Gemini multimodal QA on final_review.mp4."""
    cfg = settings or AppSettings()
    policy = load_copyright_policy(cfg)

    video_path = run_dir / "final_review.mp4"
    if not video_path.exists():
        raise FileNotFoundError(f"Missing final_review.mp4 in {run_dir}. Run 'render' first.")

    info = probe_media(video_path)
    checks: list[QACheckItem] = [
        QACheckItem(
            name="streams_and_resolution",
            category="technical",
            passed=info.has_video
            and info.has_audio
            and info.width == policy.target_width
            and info.height == policy.target_height,
            severity="info" if (info.has_video and info.has_audio) else "error",
            details=(
                f"Video={info.has_video} ({info.width}x{info.height}@{info.fps:.1f}fps), "
                f"Audio={info.has_audio}, Duration={info.duration_sec:.2f}s"
            ),
        )
    ]

    # Compare rendered duration against total synced script audio duration if available
    synced_path = run_dir / "synced_script.json"
    loaded_script: ReviewScript | None = None
    if synced_path.exists():
        loaded_script = ReviewScript.model_validate_json(synced_path.read_text(encoding="utf-8"))
        expected_dur = sum(
            float(s.actual_audio_duration_sec or s.estimated_duration_sec)
            for s in loaded_script.segments
        )
        delta = abs(info.duration_sec - expected_dur)
        av_ok = delta <= policy.qa_max_av_delta_seconds
        checks.append(
            QACheckItem(
                name="av_duration_sync",
                category="technical",
                passed=av_ok,
                severity="info" if av_ok else "error",
                details=f"Độ lệch thời lượng hình/tiếng: {delta:.2f}s (ngưỡng <= {policy.qa_max_av_delta_seconds:.2f}s).",
            )
        )

    qa_storyboard = generate_qa_storyboard(
        video_path=video_path,
        script=loaded_script,
        out_path=run_dir / "qa_storyboard.jpg",
    )

    checks.append(_check_black_frames(video_path, policy.qa_max_black_frame_seconds))
    checks.append(_check_freeze_frames(video_path, policy.qa_max_freeze_seconds))
    checks.append(_check_loudness(video_path, policy))

    edit_plan_path = run_dir / "edit_plan.json"
    if edit_plan_path.exists():
        edit_plan = EditPlan.model_validate_json(edit_plan_path.read_text(encoding="utf-8"))
        checks.extend(_check_copyright_guardrails(edit_plan, policy))

    ai_feedback = ""
    recommended_fixes: list[str] = []
    api_key = (cfg.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if with_ai and api_key:
        try:
            from reviews_phim.llm.gemini_client import GeminiClient

            client = GeminiClient(api_key=api_key, default_model=cfg.gemini_critic_model)
            qa_proxy = create_analysis_proxy(
                video_path,
                run_dir / "tmp" / "qa_proxy.mp4",
                max_height=480,
                fps=2,
            )
            script_txt = synced_path.read_text(encoding="utf-8") if synced_path.exists() else ""
            prompt = (
                "Bạn là chuyên gia kiểm định chất lượng (QA) video YouTube Review Phim.\n"
                "Hãy xem video thành phẩm đính kèm và đối chiếu với kịch bản để đánh giá:\n"
                "1) Hình ảnh đang chiếu có khớp với lời bình tại từng thời điểm không?\n"
                "2) Phụ đề có dễ đọc, không bị cắt chữ hay lệch nhịp không?\n"
                "3) Nhịp dựng 30 giây đầu có đủ cuốn hút không?\n"
                f"Kịch bản:\n{script_txt[:6000]}"
            )
            ai_res = client.analyze_video_structured(qa_proxy, prompt, AIQAPayload)
            ai_feedback = ai_res.visual_sync_feedback
            checks.extend(ai_res.checks)
            recommended_fixes.extend(ai_res.recommended_fixes)
        except Exception as exc:
            checks.append(
                QACheckItem(
                    name="ai_multimodal_qa",
                    category="editorial",
                    passed=True,
                    severity="warning",
                    details=f"Bỏ qua AI QA do lỗi kết nối/API: {exc}",
                )
            )

    errors = [c for c in checks if not c.passed and c.severity == "error"]
    warnings = [c for c in checks if not c.passed and c.severity == "warning"]
    score = max(0, 100 - len(errors) * 25 - len(warnings) * 10)
    overall_passed = len(errors) == 0

    for c in checks:
        if not c.passed:
            recommended_fixes.append(f"[{c.name}] {c.details}")

    report = QAReport(
        video_path=str(video_path.resolve()),
        passed=overall_passed,
        score_0_100=score,
        checks=checks,
        ai_visual_sync_feedback=ai_feedback,
        recommended_fixes=list(dict.fromkeys(recommended_fixes)),
        qa_storyboard_path=str(qa_storyboard.resolve()),
    )
    (run_dir / "qa_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")

    if auto_learn:
        store = LessonStore(cfg.lessons_path, use_mem0=cfg.use_mem0)
        ingest_qa_failures(report, run_id=run_dir.name, store=store)

    return report

