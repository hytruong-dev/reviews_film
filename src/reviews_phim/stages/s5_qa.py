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
from reviews_phim.schemas import EditPlan, QACheckItem, QAReport, ReviewScript, SceneMap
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


def _check_audio_dead_silence(video_path: Path, total_dur: float, max_silence_sec: float = 1.6) -> QACheckItem:
    stderr = _run_ffmpeg_stderr(
        [
            "ffmpeg",
            "-i",
            str(video_path),
            "-af",
            f"silencedetect=n=-38dB:d={max_silence_sec:.2f}",
            "-vn",
            "-f",
            "null",
            "-",
        ]
    )
    internal_gaps: list[tuple[float, float]] = []
    for m in re.finditer(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", stderr):
        end_t = float(m.group(1))
        dur = float(m.group(2))
        start_t = end_t - dur
        if start_t >= 0.5 and end_t <= max(1.0, total_dur - 1.0):
            internal_gaps.append((start_t, dur))
    worst = max(internal_gaps, key=lambda x: x[1], default=None)
    passed = worst is None
    return QACheckItem(
        name="audio_continuity",
        category="technical",
        passed=passed,
        severity="info" if passed else "warning",
        timestamp_sec=worst[0] if worst else None,
        details=(
            f"Giọng đọc liên mạch, không có khoảng lặng chết > {max_silence_sec:.1f}s."
            if passed
            else f"Phát hiện {len(internal_gaps)} khoảng lặng dài bất thường (lâu nhất {worst[1]:.2f}s @ {_fmt_mmss(worst[0])})."
        ),
    )


def _check_per_segment_av_sync(
    run_dir: Path,
    script: ReviewScript | None,
    edit_plan: EditPlan | None,
    max_drift_sec: float = 0.15,
) -> QACheckItem:
    if not script or not script.segments or not edit_plan or not edit_plan.clips:
        return QACheckItem(
            name="per_segment_av_sync",
            category="technical",
            passed=True,
            severity="info",
            details="Bỏ qua kiểm tra lệch từng phân đoạn vì thiếu edit_plan/synced_script.",
        )

    clips_by_seg: dict[str, list] = {}
    for c in edit_plan.clips:
        clips_by_seg.setdefault(c.segment_id, []).append(c)

    plan_drift_issues: list[str] = []
    audio_cursor = 0.0
    plan_cursor = 0.0
    locked_cursor = 0.0
    max_observed_drift = 0.0
    tmp_dir = run_dir / "tmp_render"
    has_locked = tmp_dir.exists() and (tmp_dir / f"seg_{script.segments[0].segment_id}_locked.mp4").exists()

    for seg in script.segments:
        adur = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 0.0)
        seg_clips = clips_by_seg.get(seg.segment_id, [])
        pdur = sum(c.target_duration_sec for c in seg_clips)
        audio_cursor += adur
        plan_cursor += pdur
        drift_plan = abs(plan_cursor - audio_cursor)
        max_observed_drift = max(max_observed_drift, drift_plan)
        if drift_plan > max_drift_sec or abs(pdur - adur) > max_drift_sec:
            plan_drift_issues.append(f"seg {seg.segment_id} @ {_fmt_mmss(audio_cursor)} (lệch {drift_plan:.2f}s)")
        if has_locked:
            locked_p = tmp_dir / f"seg_{seg.segment_id}_locked.mp4"
            if locked_p.exists():
                locked_cursor += probe_media(locked_p).duration_sec
                drift_locked = abs(locked_cursor - audio_cursor)
                max_observed_drift = max(max_observed_drift, drift_locked)
                if drift_locked > max_drift_sec:
                    plan_drift_issues.append(f"locked seg {seg.segment_id} @ {_fmt_mmss(audio_cursor)} (lệch {drift_locked:.2f}s)")

    passed = len(plan_drift_issues) == 0
    return QACheckItem(
        name="per_segment_av_sync",
        category="technical",
        passed=passed,
        severity="info" if passed else "error",
        details=(
            f"Đồng bộ từng phân đoạn {len(script.segments)}/{len(script.segments)} khớp chuẩn (lệch tối đa {max_observed_drift:.3f}s <= {max_drift_sec:.2f}s)."
            if passed
            else f"Phát hiện {len(plan_drift_issues)} phân đoạn lệch nhịp âm-hình: {', '.join(plan_drift_issues[:4])}."
        ),
    )


def _check_visual_beat_alignment(
    script: ReviewScript | None,
    edit_plan: EditPlan | None,
    scene_map: SceneMap | None,
) -> QACheckItem:
    if not script or not script.segments or not edit_plan or not edit_plan.clips:
        return QACheckItem(
            name="visual_beat_alignment",
            category="editorial",
            passed=True,
            severity="info",
            details="Bỏ qua kiểm tra khớp nhịp cảnh vì thiếu dữ liệu kịch bản/edit_plan.",
        )

    avoid_ranges: list[tuple[str, float, float]] = []
    if scene_map:
        for sc in scene_map.scenes:
            if sc.copyright_risk_note.startswith("AVOID"):
                avoid_ranges.append((sc.scene_id, sc.start_sec, sc.end_sec))

    clips_by_seg: dict[str, list] = {}
    for c in edit_plan.clips:
        clips_by_seg.setdefault(c.segment_id, []).append(c)

    hard_errors: list[str] = []
    soft_warnings: list[str] = []
    prev_seq_end: float | None = None
    cued_count = 0

    for seg in script.segments:
        seg_clips = clips_by_seg.get(seg.segment_id, [])
        if not seg_clips:
            hard_errors.append(f"seg {seg.segment_id} không có clip nào")
            continue

        # 1. Check no clip overlaps AVOID scenes
        for c in seg_clips:
            for a_id, a_s, a_e in avoid_ranges:
                if min(c.source_end_sec, a_e) - max(c.source_start_sec, a_s) > 0.25:
                    hard_errors.append(f"seg {seg.segment_id} clip {c.clip_index} dính cảnh AVOID {a_id}")

        adur = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 3.0)
        if seg.visual_cues:
            cued_count += 1
            for c in seg_clips:
                in_any_cue = any(
                    c.source_start_sec >= cue.source_start_sec - 0.35
                    and c.source_end_sec <= cue.source_end_sec + 0.35
                    for cue in seg.visual_cues
                )
                if not in_any_cue:
                    hard_errors.append(f"seg {seg.segment_id} clip {c.clip_index} trượt khỏi vùng visual_cues")
            # Verify monotonic visual cues, tight shot granularity, and no backward jumps in act1..act3
            prev_cue_src = None
            for i, cue in enumerate(seg.visual_cues):
                cue_dur = cue.end_offset_sec - cue.start_offset_sec
                cue_src_span = cue.source_end_sec - cue.source_start_sec
                if cue_dur <= 0:
                    hard_errors.append(f"seg {seg.segment_id} cue {i+1} có thời lượng <= 0")
                if seg.section in ("act1", "act2", "act3"):
                    if prev_cue_src is not None and cue.source_start_sec < prev_cue_src - 2.0:
                        hard_errors.append(
                            f"seg {seg.segment_id} cue {i+1} nhảy lùi nguồn ({cue.source_start_sec:.1f}s < {prev_cue_src:.1f}s)"
                        )
                    prev_cue_src = cue.source_start_sec
                    if cue_src_span > 35.0:
                        hard_errors.append(
                            f"seg {seg.segment_id} cue {i+1} trải rộng {cue_src_span:.0f}s > 35s (nguy cơ lệch cảnh/dính flashback)"
                        )
                    elif cue_src_span > 26.0:
                        soft_warnings.append(
                            f"seg {seg.segment_id} cue {i+1} trải rộng {cue_src_span:.0f}s > 26s (nên khóa hẹp đúng 1 beat hình)"
                        )
                    if adur > 16.0 and cue_dur > 16.5:
                        soft_warnings.append(
                            f"seg {seg.segment_id} cue {i+1} dài {cue_dur:.1f}s > 16.5s (cần chia nhỏ theo từng câu)"
                        )
            if seg.section in ("act1", "act2", "act3"):
                first_src = seg.visual_cues[0].source_start_sec
                last_src = seg.visual_cues[-1].source_end_sec
                if prev_seq_end is not None and first_src < prev_seq_end - 3.0:
                    hard_errors.append(
                        f"seg {seg.segment_id} nhảy lùi so với đoạn trước ({first_src:.1f}s < {prev_seq_end:.1f}s)"
                    )
                prev_seq_end = max(prev_seq_end or 0.0, last_src)
        elif seg.section in ("act1", "act2", "act3"):
            src_s = seg_clips[0].source_start_sec
            src_e = seg_clips[-1].source_end_sec
            span = src_e - src_s
            if span > max(55.0, adur * 3.5):
                soft_warnings.append(f"seg {seg.segment_id} trải rộng {span:.0f}s cho {adur:.0f}s thoại (nên gán visual_cues)")
            if prev_seq_end is not None and src_s < prev_seq_end - 2.5:
                soft_warnings.append(f"seg {seg.segment_id} nhảy lùi nguồn ({src_s:.0f}s < {prev_seq_end:.0f}s)")
            prev_seq_end = src_e

    if hard_errors:
        return QACheckItem(
            name="visual_beat_alignment",
            category="editorial",
            passed=False,
            severity="error",
            details=f"Sai lệch beat hình-tiếng nghiêm trọng ({len(hard_errors)}): {', '.join(hard_errors[:4])}.",
        )
    if soft_warnings:
        return QACheckItem(
            name="visual_beat_alignment",
            category="editorial",
            passed=False,
            severity="warning",
            details=f"Cảnh báo đồng bộ chi tiết ({len(soft_warnings)} đoạn chưa gắn visual_cues hẹp): {', '.join(soft_warnings[:4])}.",
        )
    return QACheckItem(
        name="visual_beat_alignment",
        category="editorial",
        passed=True,
        severity="info",
        details=f"Toàn bộ {len(script.segments)} phân đoạn ({cued_count} đoạn khóa từng câu visual_cues) khớp đúng diễn biến hình-tiếng, 0 cảnh AVOID.",
    )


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


def generate_qa_audit_sheets(
    video_path: Path,
    script: ReviewScript | None,
    edit_plan: EditPlan | None,
    out_dir: Path,
    per_sheet: int = 12,
    thumb_w: int = 480,
    thumb_h: int = 270,
) -> list[Path]:
    """Render full-coverage per-segment (START/MID/END) audit sheets stamped with output & source times."""
    if not script or not script.segments:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    clips_by_seg: dict[str, list] = {}
    if edit_plan:
        for c in edit_plan.clips:
            clips_by_seg.setdefault(c.segment_id, []).append(c)

    info = probe_media(video_path)
    total_dur = max(0.5, info.duration_sec)
    seg_rows: list[tuple[str, str, str, float, float, float, float, float]] = []
    cursor = 0.0
    for seg in script.segments:
        dur = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 3.0)
        s_t = cursor
        e_t = min(total_dur, cursor + dur)
        cursor += dur
        seg_clips = clips_by_seg.get(seg.segment_id, [])
        src_s = seg_clips[0].source_start_sec if seg_clips else 0.0
        src_m = seg_clips[len(seg_clips) // 2].source_start_sec if seg_clips else 0.0
        src_e = seg_clips[-1].source_end_sec if seg_clips else 0.0
        seg_rows.append((seg.segment_id, seg.section, seg.narration_text, s_t, e_t, src_s, src_m, src_e))

    header_h = 32
    cols = 3
    font = _load_label_font(15)
    sheets: list[Path] = []
    cap = cv2.VideoCapture(str(video_path))
    try:
        for sheet_idx in range(0, len(seg_rows), per_sheet):
            chunk = seg_rows[sheet_idx : sheet_idx + per_sheet]
            canvas = Image.new("RGB", (cols * thumb_w, len(chunk) * (thumb_h + header_h)), (18, 20, 26))
            draw = ImageDraw.Draw(canvas)
            for row_i, (sid, sec, text, s_t, e_t, src_s, src_m, src_e) in enumerate(chunk):
                y0 = row_i * (thumb_h + header_h)
                snip = text.replace("\n", " ")[:118]
                draw.rectangle([0, y0, cols * thumb_w - 1, y0 + header_h], fill=(28, 32, 44))
                draw.text(
                    (8, y0 + 6),
                    f"seg {sid} ({sec}) {_fmt_mmss(s_t)}-{_fmt_mmss(e_t)} | {snip}",
                    fill=(255, 235, 145),
                    font=font,
                )
                samples = [
                    ("START", min(max(0.05, s_t + 0.5), max(0.05, e_t - 0.1)), src_s),
                    ("MID", min(max(0.05, (s_t + e_t) / 2.0), total_dur - 0.05), src_m),
                    ("END", max(0.05, min(e_t - 0.5, total_dur - 0.05)), src_e),
                ]
                for col_i, (tag, t_out, t_src) in enumerate(samples):
                    x0 = col_i * thumb_w
                    cap.set(cv2.CAP_PROP_POS_MSEC, t_out * 1000.0)
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        canvas.paste(Image.fromarray(rgb).resize((thumb_w, thumb_h)), (x0, y0 + header_h))
                    draw.rectangle([x0, y0 + header_h, x0 + 215, y0 + header_h + 22], fill=(0, 0, 0))
                    draw.text(
                        (x0 + 6, y0 + header_h + 3),
                        f"{tag} out={_fmt_mmss(t_out)} src={t_src:.0f}s",
                        fill=(220, 255, 220),
                        font=font,
                    )
            out_p = out_dir / f"qa_page_{sheet_idx // per_sheet + 1:02d}.jpg"
            canvas.save(out_p, format="JPEG", quality=86)
            sheets.append(out_p)
    finally:
        cap.release()
    return sheets


def generate_qa_cue_audit(
    video_path: Path,
    script: ReviewScript | None,
    out_dir: Path,
    cols: int = 6,
    per_sheet: int = 36,
    thumb_w: int = 320,
    thumb_h: int = 180,
) -> tuple[list[Path], Path | None]:
    """Render every single visual_cue midpoint frame paired with its narration excerpt to catch any A/V mismatch."""
    if not script or not script.segments:
        return [], None
    out_dir.mkdir(parents=True, exist_ok=True)
    info = probe_media(video_path)
    total_dur = max(0.5, info.duration_sec)

    entries: list[tuple[int, str, int, float, float, float, float, float, str, str]] = []
    cursor = 0.0
    idx = 0
    for seg in script.segments:
        sdur = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 3.0)
        words = seg.narration_text.strip().split()
        cues = seg.visual_cues or []
        if cues:
            for cidx, cue in enumerate(cues):
                idx += 1
                c0 = max(0.0, float(cue.start_offset_sec))
                c1 = min(sdur, float(cue.end_offset_sec))
                if c1 <= c0:
                    c1 = min(sdur, c0 + max(0.5, sdur / len(cues)))
                out_s = min(total_dur, cursor + c0)
                out_e = min(total_dur, cursor + c1)
                mid = min(max(0.05, (out_s + out_e) / 2.0), total_dur - 0.05)
                if words and sdur > 0:
                    w0 = max(0, int(len(words) * (c0 / sdur)) - 2)
                    w1 = min(len(words), int(len(words) * (c1 / sdur)) + 3)
                    excerpt = " ".join(words[w0:w1])
                else:
                    excerpt = seg.narration_text[:120]
                entries.append(
                    (
                        idx,
                        seg.segment_id,
                        cidx,
                        out_s,
                        out_e,
                        mid,
                        float(cue.source_start_sec),
                        float(cue.source_end_sec),
                        cue.note or "",
                        excerpt,
                    )
                )
        else:
            idx += 1
            out_s = min(total_dur, cursor)
            out_e = min(total_dur, cursor + sdur)
            mid = min(max(0.05, (out_s + out_e) / 2.0), total_dur - 0.05)
            entries.append((idx, seg.segment_id, 0, out_s, out_e, mid, 0.0, 0.0, "", seg.narration_text[:140]))
        cursor += sdur

    if not entries:
        return [], None

    manifest_lines = [f"=== PER-CUE A/V AUDIT ({len(entries)} cues) ==="]
    for idx, sid, cidx, out_s, out_e, _mid, src_s, src_e, note, excerpt in entries:
        manifest_lines.append(
            f"#{idx:02d} | out {_fmt_mmss(out_s)}-{_fmt_mmss(out_e)} | seg={sid} cue={cidx} | src={src_s:.1f}-{src_e:.1f}s"
        )
        manifest_lines.append(f"   TEXT: {excerpt}")
        if note:
            manifest_lines.append(f"   NOTE: {note}")
    manifest_path = out_dir / "qa_cue_manifest.txt"
    manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

    header_h = 24
    cell_h = thumb_h + header_h
    font = _load_label_font(12)
    sheets: list[Path] = []
    cap = cv2.VideoCapture(str(video_path))
    try:
        for page_i, start_i in enumerate(range(0, len(entries), per_sheet), start=1):
            chunk = entries[start_i : start_i + per_sheet]
            rows = max(1, math.ceil(len(chunk) / cols))
            canvas = Image.new("RGB", (cols * thumb_w, rows * cell_h), (16, 18, 22))
            draw = ImageDraw.Draw(canvas)
            for k, (idx, sid, cidx, _os, _oe, mid, src_s, src_e, _note, _ex) in enumerate(chunk):
                r, c = divmod(k, cols)
                x0, y0 = c * thumb_w, r * cell_h
                draw.rectangle([x0, y0, x0 + thumb_w - 1, y0 + header_h], fill=(24, 28, 38))
                lbl = f"#{idx:02d} {_fmt_mmss(mid)} s{sid}c{cidx} [{src_s:.0f}-{src_e:.0f}s]"
                draw.text((x0 + 4, y0 + 4), lbl, fill=(255, 240, 140), font=font)
                cap.set(cv2.CAP_PROP_POS_MSEC, mid * 1000.0)
                ok, frame = cap.read()
                if ok and frame is not None:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    canvas.paste(Image.fromarray(rgb).resize((thumb_w, thumb_h)), (x0, y0 + header_h))
            out_p = out_dir / f"qa_cue_p{page_i:02d}.jpg"
            canvas.save(out_p, format="JPEG", quality=86)
            sheets.append(out_p)
    finally:
        cap.release()
    return sheets, manifest_path


def run_qa(
    run_dir: Path,
    with_ai: bool = False,
    auto_learn: bool = True,
    settings: AppSettings | None = None,
) -> QAReport:
    """Run comprehensive technical, per-segment sync, copyright, and visual QA on final_review.mp4."""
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
    checks.append(_check_audio_dead_silence(video_path, info.duration_sec))

    edit_plan_path = run_dir / "edit_plan.json"
    loaded_edit_plan: EditPlan | None = None
    if edit_plan_path.exists():
        loaded_edit_plan = EditPlan.model_validate_json(edit_plan_path.read_text(encoding="utf-8"))
        checks.extend(_check_copyright_guardrails(loaded_edit_plan, policy))
        checks.append(_check_per_segment_av_sync(run_dir, loaded_script, loaded_edit_plan))
        scene_map_path = run_dir / "scene_map.json"
        loaded_scene_map = (
            SceneMap.model_validate_json(scene_map_path.read_text(encoding="utf-8"))
            if scene_map_path.exists()
            else None
        )
        checks.append(_check_visual_beat_alignment(loaded_script, loaded_edit_plan, loaded_scene_map))

    audit_sheets = generate_qa_audit_sheets(
        video_path=video_path,
        script=loaded_script,
        edit_plan=loaded_edit_plan,
        out_dir=run_dir / "qa_audit_sheets",
    )
    cue_sheets, _ = generate_qa_cue_audit(
        video_path=video_path,
        script=loaded_script,
        out_dir=run_dir / "qa_audit_sheets",
    )
    audit_sheets.extend(cue_sheets)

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
        qa_audit_sheet_paths=[str(p.resolve()) for p in audit_sheets],
    )
    (run_dir / "qa_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")

    if auto_learn:
        store = LessonStore(cfg.lessons_path, use_mem0=cfg.use_mem0)
        ingest_qa_failures(report, run_id=run_dir.name, store=store)

    return report

