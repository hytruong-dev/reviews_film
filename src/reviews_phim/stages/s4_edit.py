"""Stage 4: Copyright-safe sub-clipping, Vietnamese subtitle rendering, and FFmpeg assembly."""

from __future__ import annotations

import concurrent.futures
import math
from pathlib import Path

from reviews_phim.config import AppSettings, CopyrightPolicy, load_copyright_policy
from reviews_phim.media_utils import escape_ffmpeg_filter_path, probe_media, run_cmd
from reviews_phim.schemas import EditClip, EditPlan, ReviewScript, SceneItem, SceneMap


def _free_intervals(
    start_sec: float,
    end_sec: float,
    used_intervals: list[tuple[float, float]],
    min_len: float = 0.25,
) -> list[tuple[float, float]]:
    """Return contiguous sub-intervals within [start_sec, end_sec] not yet used by earlier clips."""
    avail: list[tuple[float, float]] = [(start_sec, end_sec)]
    for u_start, u_end in used_intervals:
        next_avail: list[tuple[float, float]] = []
        for a_start, a_end in avail:
            if u_end <= a_start or u_start >= a_end:
                next_avail.append((a_start, a_end))
            else:
                if u_start - a_start >= min_len:
                    next_avail.append((a_start, u_start))
                if a_end - u_end >= min_len:
                    next_avail.append((u_end, a_end))
        avail = next_avail
    return [(s, e) for s, e in avail if e - s >= min_len]


def _allocate_counts_across_capacities(capacities: list[int], needed: int) -> list[int]:
    """Allocate `needed` clips across blocks proportionally to each block's non-overlapping capacity."""
    counts = [0] * len(capacities)
    total_cap = sum(capacities)
    if total_cap <= 0 or needed <= 0:
        return counts

    # Distribute proportionally via Hamilton (largest-remainder) method, capped by capacity
    assigned = 0
    remainders: list[tuple[float, int]] = []
    for i, cap in enumerate(capacities):
        exact = needed * (cap / total_cap)
        base = min(cap, int(math.floor(exact)))
        counts[i] = base
        assigned += base
        remainders.append((exact - base, i))

    remainders.sort(key=lambda x: (-x[0], x[1]))
    while assigned < needed:
        progressed = False
        for _, i in remainders:
            if counts[i] < capacities[i]:
                counts[i] += 1
                assigned += 1
                progressed = True
                if assigned >= needed:
                    break
        if not progressed:
            break
    return counts


def build_copyright_safe_edit_plan(
    script: ReviewScript,
    scene_map: SceneMap,
    policy: CopyrightPolicy,
    output_path: Path,
    bgm_path: Path | None = None,
) -> EditPlan:
    """Split every narration segment into unique, non-overlapping visual sub-clips <= max_continuous_clip_seconds."""
    if not scene_map.scenes:
        raise ValueError("SceneMap contains no scenes.")

    scenes_by_id: dict[str, SceneItem] = {s.scene_id: s for s in scene_map.scenes}
    scene_index_by_id: dict[str, int] = {s.scene_id: i for i, s in enumerate(scene_map.scenes)}
    all_scenes = scene_map.scenes
    max_clip = max(0.5, policy.max_continuous_clip_seconds)
    min_clip = max(0.3, min(policy.min_clip_seconds, max_clip))

    clips: list[EditClip] = []
    used_intervals: list[tuple[float, float]] = []
    clip_idx = 0

    for seg_idx, seg in enumerate(script.segments):
        target_total = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 3.0)
        target_total = max(0.4, target_total)

        candidate_scenes = [
            scenes_by_id[sid]
            for sid in seg.target_scene_ids
            if sid in scenes_by_id and not scenes_by_id[sid].copyright_risk_note.startswith("AVOID")
        ]
        if not candidate_scenes:
            non_avoid = [s for s in all_scenes if not s.copyright_risk_note.startswith("AVOID")]
            fallback_pool = non_avoid or all_scenes
            candidate_scenes = [fallback_pool[seg_idx % len(fallback_pool)]]

        effective_max_target = max(0.5, max_clip / max(1.0, policy.speed_factor))

        # Path 1: Beat-locked visual_cues (sub-second phrase-to-shot synchronization)
        if seg.visual_cues:
            raw_cue_durs = [max(0.25, c.end_offset_sec - c.start_offset_sec) for c in seg.visual_cues]
            raw_sum = max(0.1, sum(raw_cue_durs))
            scale_t = target_total / raw_sum
            for c_idx, cue in enumerate(seg.visual_cues):
                cue_target_dur = raw_cue_durs[c_idx] * scale_t
                k_sub = max(1, math.ceil(cue_target_dur / effective_max_target))
                sub_dur = cue_target_dur / k_sub
                if k_sub > 1 and sub_dur < min_clip and cue_target_dur >= min_clip:
                    k_sub = max(1, int(cue_target_dur // min_clip))
                    if cue_target_dur / k_sub > effective_max_target:
                        k_sub = math.ceil(cue_target_dur / effective_max_target)
                    sub_dur = cue_target_dur / k_sub

                src_needed = min(max_clip, sub_dur * policy.speed_factor)
                c_s = float(cue.source_start_sec)
                c_e = max(c_s + 0.3, float(cue.source_end_sec))
                free_blocks = _free_intervals(c_s, c_e, used_intervals, min_len=min(0.25, src_needed))
                caps = [int((be - bs) // src_needed) for bs, be in free_blocks]

                cue_ranges: list[tuple[float, float]] = []
                if sum(caps) >= k_sub:
                    counts = _allocate_counts_across_capacities(caps, k_sub)
                    for (bs, be), k in zip(free_blocks, counts):
                        if k <= 0:
                            continue
                        surplus = max(0.0, (be - bs) - k * src_needed)
                        if k == 1:
                            # Anchor right at the cue start so visuals hit immediately on the spoken beat
                            offset = min(0.10, surplus * 0.08)
                            s_t = bs + offset
                            cue_ranges.append((s_t, min(be, s_t + src_needed)))
                        else:
                            # Span cleanly from bs (0.0s leading delay) through be - src_needed
                            step = surplus / max(1, k - 1)
                            for j in range(k):
                                s_t = min(be - src_needed, bs + j * (src_needed + step))
                                cue_ranges.append((s_t, min(be, s_t + src_needed)))
                else:
                    # Keep strictly inside the cue's intended source shot without spilling to unrelated scenes
                    avail = max(0.3, c_e - c_s)
                    if avail >= k_sub * 0.35:
                        each_src = min(src_needed, avail / k_sub)
                        for j in range(k_sub):
                            s_t = c_s + j * each_src
                            e_t = min(c_e, s_t + min(src_needed, max(0.25, each_src)))
                            cue_ranges.append((s_t, e_t))
                    else:
                        cue_ranges.append((c_s, min(c_e, c_s + src_needed)))
                        while len(cue_ranges) < k_sub:
                            cue_ranges.append((c_s, min(c_e, c_s + src_needed)))

                for src_start, src_end in cue_ranges:
                    s_round = round(src_start, 3)
                    e_round = round(src_end, 3)
                    if e_round - s_round < 0.25:
                        e_round = round(s_round + max(0.25, src_end - src_start), 3)
                    used_intervals.append((s_round, e_round))
                    clip_idx += 1
                    clips.append(
                        EditClip(
                            clip_index=clip_idx,
                            segment_id=seg.segment_id,
                            source_start_sec=s_round,
                            source_end_sec=e_round,
                            target_duration_sec=round(sub_dur, 3),
                            zoom_factor=policy.zoom_factor,
                            speed_factor=policy.speed_factor,
                            subtitle_text=seg.narration_text,
                        )
                    )
            continue

        num_subclips = max(1, math.ceil(target_total / effective_max_target))
        sub_dur = target_total / num_subclips
        if num_subclips > 1 and sub_dur < min_clip and target_total >= min_clip:
            num_subclips = max(1, int(target_total // min_clip))
            if target_total / num_subclips > effective_max_target:
                num_subclips = math.ceil(target_total / effective_max_target)
            sub_dur = target_total / num_subclips

        src_needed = min(max_clip, sub_dur * policy.speed_factor)
        min_slice = min(0.25, src_needed)

        def _collect_blocks(pool: list[SceneItem]) -> list[tuple[float, float]]:
            raw: list[tuple[float, float]] = []
            for sc in pool:
                raw.extend(_free_intervals(sc.start_sec, sc.end_sec, used_intervals, min_len=min_slice))
            # Merge touching intervals (within 0.05s) so cuts can flow across adjacent scenes
            merged: list[tuple[float, float]] = []
            for bs, be in raw:
                if merged and abs(bs - merged[-1][1]) <= 0.05:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], be))
                else:
                    merged.append((bs, be))
            return merged

        blocks = _collect_blocks(candidate_scenes)
        capacities = [int((be - bs) // src_needed) for bs, be in blocks]

        # Expand to nearest non-AVOID neighboring scenes if candidate_scenes lack enough unused footage
        if sum(capacities) < num_subclips:
            expanded = list(candidate_scenes)
            seen_ids = {s.scene_id for s in expanded}
            anchor_indices = [scene_index_by_id[s.scene_id] for s in candidate_scenes if s.scene_id in scene_index_by_id]
            center = anchor_indices[-1] if anchor_indices else 0
            neighbors = sorted(
                (s for s in all_scenes if s.scene_id not in seen_ids and not s.copyright_risk_note.startswith("AVOID")),
                key=lambda s: abs(scene_index_by_id[s.scene_id] - center),
            )
            for nb in neighbors:
                expanded.append(nb)
                expanded_sorted = sorted(expanded, key=lambda s: (s.start_sec, s.end_sec))
                blocks = _collect_blocks(expanded_sorted)
                capacities = [int((be - bs) // src_needed) for bs, be in blocks]
                if sum(capacities) >= num_subclips:
                    break

        planned_ranges: list[tuple[float, float]] = []
        if sum(capacities) >= num_subclips:
            counts = _allocate_counts_across_capacities(capacities, num_subclips)
            for (bs, be), k in zip(blocks, counts):
                if k <= 0:
                    continue
                surplus = max(0.0, (be - bs) - k * src_needed)
                if k == 1:
                    # Anchor tightly if surplus cannot fit another clip cleanly; otherwise center-bias gently
                    offset = min(0.15, surplus * 0.1) if surplus < src_needed * 1.1 else surplus * 0.35
                    s_t = bs + offset
                    e_t = min(be, s_t + src_needed)
                    planned_ranges.append((s_t, e_t))
                else:
                    gap = surplus / (k + 1)
                    for j in range(k):
                        s_t = bs + (j + 1) * gap + j * src_needed
                        e_t = min(be, s_t + src_needed)
                        planned_ranges.append((s_t, e_t))
        else:
            # Ultimate fallback only when entire movie is shorter than total review duration
            pool = candidate_scenes
            assigned_indices = [
                min(len(pool) - 1, int(sub_i * len(pool) / num_subclips))
                for sub_i in range(num_subclips)
            ]
            counts_per_scene: dict[int, int] = {}
            for sc_idx in assigned_indices:
                counts_per_scene[sc_idx] = counts_per_scene.get(sc_idx, 0) + 1
            seen_in_scene: dict[int, int] = {}
            for sc_idx in assigned_indices:
                scene = pool[sc_idx]
                local_i = seen_in_scene.get(sc_idx, 0)
                seen_in_scene[sc_idx] = local_i + 1
                total_in_scene = counts_per_scene[sc_idx]
                avail = max(0.2, scene.duration_sec)
                usable = max(0.0, avail - min(avail, src_needed))
                step = usable / max(1, total_in_scene)
                offset = usable * 0.35 if total_in_scene <= 1 else min(usable, local_i * step)
                s_t = scene.start_sec + (offset if avail > src_needed else 0.0)
                e_t = min(scene.end_sec, s_t + src_needed)
                planned_ranges.append((s_t, e_t))

        for src_start, src_end in planned_ranges:
            s_round = round(src_start, 3)
            e_round = round(src_end, 3)
            if e_round - s_round < 0.25:
                e_round = round(s_round + max(0.25, src_end - src_start), 3)
            used_intervals.append((s_round, e_round))
            clip_idx += 1
            clips.append(
                EditClip(
                    clip_index=clip_idx,
                    segment_id=seg.segment_id,
                    source_start_sec=s_round,
                    source_end_sec=e_round,
                    target_duration_sec=round(sub_dur, 3),
                    zoom_factor=policy.zoom_factor,
                    speed_factor=policy.speed_factor,
                    subtitle_text=seg.narration_text,
                )
            )

    return EditPlan(
        movie_path=scene_map.movie_path,
        voice_mode="per_segment",
        clips=clips,
        bgm_path=str(bgm_path.resolve()) if bgm_path else None,
        output_path=str(output_path.resolve()),
    )


def _format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = seconds % 60.0
    return f"{hrs}:{mins:02d}:{secs:05.2f}"


def _wrap_subtitle_text(text: str, max_chars_per_line: int = 44) -> str:
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    for word in words:
        trial = " ".join([*cur, word])
        if len(trial) <= max_chars_per_line:
            cur.append(word)
        else:
            if cur:
                lines.append(" ".join(cur))
            cur = [word]
    if cur:
        lines.append(" ".join(cur))
    return "\\N".join(lines[:3])


def _split_subtitle_chunks(text: str, max_chars: int = 84) -> list[str]:
    """Split a narration paragraph into short, readable subtitle chunks."""
    import re

    parts = [p.strip() for p in re.split(r"(?<=[.!?;,])\s+", text.strip()) if p.strip()]
    chunks: list[str] = []
    cur = ""
    for part in parts or [text.strip()]:
        if cur and len(cur) + 1 + len(part) <= max_chars:
            cur = f"{cur} {part}"
        else:
            if cur:
                chunks.append(cur)
            if len(part) <= max_chars:
                cur = part
            else:
                words = part.split()
                buf: list[str] = []
                for w in words:
                    if buf and len(" ".join([*buf, w])) > max_chars:
                        chunks.append(" ".join(buf))
                        buf = [w]
                    else:
                        buf.append(w)
                cur = " ".join(buf)
    if cur:
        chunks.append(cur)
    return chunks or [text.strip()]


def generate_ass_subtitles(
    script: ReviewScript,
    out_ass: Path,
    width: int,
    height: int,
) -> Path:
    """Write a UTF-8 ASS subtitle file styled cleanly inside the bottom cinema bar."""
    font_size = max(24, int(height * 0.036))
    margin_v = max(28, int(height * 0.044))
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,Arial,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,2,1,2,48,48,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events: list[str] = []
    cursor = 0.0
    for seg in script.segments:
        dur = float(seg.actual_audio_duration_sec or seg.estimated_duration_sec or 3.0)
        chunks = _split_subtitle_chunks(seg.narration_text)
        total_chars = max(1, sum(len(c) for c in chunks))
        seg_cursor = cursor
        for idx, chunk in enumerate(chunks):
            if idx == len(chunks) - 1:
                end_t = cursor + dur
            else:
                end_t = seg_cursor + dur * (len(chunk) / total_chars)
            wrapped = _wrap_subtitle_text(chunk, max_chars_per_line=52)
            events.append(
                f"Dialogue: 0,{_format_ass_time(seg_cursor)},{_format_ass_time(end_t)},Default,,0,0,0,,{wrapped}"
            )
            seg_cursor = end_t
        cursor += dur

    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass


def _render_subclip(
    movie_path: Path,
    clip: EditClip,
    policy: CopyrightPolicy,
    out_path: Path,
) -> Path:
    """Render one transformed sub-clip with exact target duration using FFmpeg."""
    src_dur = max(0.2, clip.source_end_sec - clip.source_start_sec)
    # Keep exact target_duration_sec without tail-freezing when a tight cue shot is slightly shorter than target * speed
    eff_speed = clip.speed_factor
    if src_dur < clip.target_duration_sec * clip.speed_factor:
        eff_speed = max(0.75, min(clip.speed_factor, (src_dur - 0.03) / max(0.25, clip.target_duration_sec)))
    pts_factor = 1.0 / max(0.5, eff_speed)
    w, h = policy.target_width, policy.target_height
    zoom = max(1.0, policy.zoom_factor)
    scaled_w = int(math.ceil((w * zoom) / 2.0) * 2)
    scaled_h = int(math.ceil((h * zoom) / 2.0) * 2)

    filters = [
        f"setpts={pts_factor:.4f}*PTS",
        f"scale={scaled_w}:{scaled_h}:force_original_aspect_ratio=increase",
        f"crop={w}:{h}",
    ]
    if policy.allow_horizontal_flip:
        filters.append("hflip")
    filters.append(f"fps={policy.target_fps}")
    filters.append("format=yuv420p")

    vf = ",".join(filters) + ",tpad=stop_mode=clone:stop_duration=0.25"

    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{clip.source_start_sec:.3f}",
            "-t",
            f"{src_dur + 0.45:.3f}",
            "-i",
            str(movie_path),
            "-an",
            "-vf",
            vf,
            "-t",
            f"{clip.target_duration_sec:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            str(out_path),
        ]
    )
    return out_path


def render_review_video(
    run_dir: Path,
    bgm_path: Path | None = None,
    burn_subtitles: bool = True,
    settings: AppSettings | None = None,
) -> EditPlan:
    """Assemble final_review.mp4 from synced_script.json, scene_map.json, and copyright policy."""
    cfg = settings or AppSettings()
    policy = load_copyright_policy(cfg)

    synced_path = run_dir / "synced_script.json"
    if not synced_path.exists():
        synced_path = run_dir / "review_script.json"
    if not synced_path.exists():
        raise FileNotFoundError(f"Missing synced_script.json or review_script.json in {run_dir}.")

    scene_map_path = run_dir / "scene_map.json"
    if not scene_map_path.exists():
        raise FileNotFoundError(f"Missing scene_map.json in {run_dir}.")

    script = ReviewScript.model_validate_json(synced_path.read_text(encoding="utf-8"))
    scene_map = SceneMap.model_validate_json(scene_map_path.read_text(encoding="utf-8"))

    # Require voice files for every segment before rendering final video
    missing_voice = [s.segment_id for s in script.segments if not s.voice_file or not Path(s.voice_file).exists()]
    if missing_voice:
        raise FileNotFoundError(
            f"Segments missing synced voice audio: {missing_voice}. Run 'sync-voice' first."
        )

    final_output = run_dir / "final_review.mp4"
    edit_plan = build_copyright_safe_edit_plan(
        script=script,
        scene_map=scene_map,
        policy=policy,
        output_path=final_output,
        bgm_path=bgm_path,
    )
    (run_dir / "edit_plan.json").write_text(edit_plan.model_dump_json(indent=2), encoding="utf-8")

    render_tmp = run_dir / "tmp_render"
    render_tmp.mkdir(parents=True, exist_ok=True)
    movie_path = Path(edit_plan.movie_path)

    # 1. Normalize and concatenate Voice Studio audio segments first to lock exact durations
    norm_audio_files: list[Path] = []
    seg_audio_durs: dict[str, float] = {}
    for seg in script.segments:
        assert seg.voice_file is not None
        norm_wav = render_tmp / f"voice_{seg.segment_id}.wav"
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(seg.voice_file),
                "-ar",
                "44100",
                "-ac",
                "2",
                "-acodec",
                "pcm_s16le",
                str(norm_wav),
            ]
        )
        norm_audio_files.append(norm_wav)
        exact_dur = probe_media(norm_wav).duration_sec
        seg_audio_durs[seg.segment_id] = exact_dur
        seg.actual_audio_duration_sec = exact_dur

    audio_concat_txt = render_tmp / "audio_concat.txt"
    audio_concat_txt.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in norm_audio_files),
        encoding="utf-8",
    )
    voice_track = render_tmp / "voice_full.wav"
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(audio_concat_txt),
            "-c",
            "copy",
            str(voice_track),
        ]
    )

    # 2. Render silent transformed sub-clips in parallel (4 workers)
    clip_tasks = [
        (clip, render_tmp / f"clip_{clip.clip_index:04d}.mp4")
        for clip in edit_plan.clips
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        futures = [
            executor.submit(_render_subclip, movie_path, clip, policy, cpath)
            for clip, cpath in clip_tasks
        ]
        for fut in concurrent.futures.as_completed(futures):
            fut.result()

    # 3. Lock video duration per segment against cumulative audio cursor (zero A/V drift)
    clips_by_seg: dict[str, list[Path]] = {}
    for clip, cpath in clip_tasks:
        clips_by_seg.setdefault(clip.segment_id, []).append(cpath)

    locked_seg_videos: list[Path] = []
    target_audio_cursor = 0.0
    actual_video_cursor = 0.0
    for seg in script.segments:
        target_audio_cursor += seg_audio_durs[seg.segment_id]
        needed_dur = max(0.2, target_audio_cursor - actual_video_cursor)
        seg_clips = clips_by_seg.get(seg.segment_id, [])
        if not seg_clips:
            continue

        seg_concat_txt = render_tmp / f"seg_{seg.segment_id}_concat.txt"
        seg_concat_txt.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in seg_clips),
            encoding="utf-8",
        )
        seg_raw = render_tmp / f"seg_{seg.segment_id}_raw.mp4"
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(seg_concat_txt),
                "-c",
                "copy",
                str(seg_raw),
            ]
        )
        seg_locked = render_tmp / f"seg_{seg.segment_id}_locked.mp4"
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(seg_raw),
                "-vf",
                "tpad=stop_mode=clone:stop_duration=0.6",
                "-t",
                f"{needed_dur:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "18",
                str(seg_locked),
            ]
        )
        locked_seg_videos.append(seg_locked)
        actual_video_cursor += probe_media(seg_locked).duration_sec

    video_concat_txt = render_tmp / "video_concat.txt"
    video_concat_txt.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in locked_seg_videos),
        encoding="utf-8",
    )
    video_only = render_tmp / "video_only.mp4"
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(video_concat_txt),
            "-c",
            "copy",
            str(video_only),
        ]
    )

    # 3. Mix optional BGM + apply YouTube -14 LUFS loudness normalization
    mixed_audio = render_tmp / "audio_final.m4a"
    voice_dur = probe_media(voice_track).duration_sec
    if bgm_path and bgm_path.exists():
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(voice_track),
                "-stream_loop",
                "-1",
                "-i",
                str(bgm_path),
                "-t",
                f"{voice_dur:.3f}",
                "-filter_complex",
                (
                    f"[1:a]volume={policy.bgm_volume:.3f}[bgm];"
                    f"[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2,"
                    f"acompressor=threshold=-20dB:ratio=2.2:attack=5:release=60:makeup=2.0,"
                    f"loudnorm=I={policy.target_lufs:.1f}:TP=-1.5:LRA=2.0[outa]"
                ),
                "-map",
                "[outa]",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(mixed_audio),
            ]
        )
    else:
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(voice_track),
                "-af",
                f"acompressor=threshold=-20dB:ratio=2.2:attack=5:release=60:makeup=2.0,loudnorm=I={policy.target_lufs:.1f}:TP=-1.5:LRA=2.0",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(mixed_audio),
            ]
        )

    # 4. Sync duration, apply cinematic top/bottom bars + Vietnamese ASS subtitles, and mux cleanly
    video_dur = probe_media(video_only).duration_sec
    audio_dur = probe_media(mixed_audio).duration_sec
    vf_parts: list[str] = []
    if audio_dur > video_dur + 0.03:
        pad_dur = audio_dur - video_dur + 0.15
        vf_parts.append(f"tpad=stop_mode=clone:stop_duration={pad_dur:.3f}")

    if burn_subtitles:
        top_bar_h = max(2, int(policy.target_height * 0.126))
        bottom_bar_h = max(2, int(policy.target_height * 0.191))
        vf_parts.append(f"drawbox=x=0:y=0:w=iw:h={top_bar_h}:color=black@1.0:t=fill")
        vf_parts.append(f"drawbox=x=0:y=ih-{bottom_bar_h}:w=iw:h={bottom_bar_h}:color=black@1.0:t=fill")
        ass_path = generate_ass_subtitles(
            script,
            run_dir / "subtitles.ass",
            width=policy.target_width,
            height=policy.target_height,
        )
        escaped_ass = escape_ffmpeg_filter_path(ass_path)
        vf_parts.append(f"ass='{escaped_ass}'")

    if vf_parts:
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_only),
                "-i",
                str(mixed_audio),
                "-vf",
                ",".join(vf_parts),
                "-t",
                f"{audio_dur:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-c:a",
                "copy",
                str(final_output),
            ]
        )
    else:
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_only),
                "-i",
                str(mixed_audio),
                "-t",
                f"{audio_dur:.3f}",
                "-c:v",
                "copy",
                "-c:a",
                "copy",
                str(final_output),
            ]
        )

    return edit_plan

