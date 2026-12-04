"""End-to-end offline integration test using real FFmpeg, PySceneDetect, QA, and self-learning."""

from __future__ import annotations

from pathlib import Path

from reviews_phim.config import AppSettings
from reviews_phim.media_utils import probe_media, run_cmd
from reviews_phim.schemas import FeedbackEntry
from reviews_phim.stages.s1_analyze import analyze_movie
from reviews_phim.stages.s2_script import write_review_script
from reviews_phim.stages.s3_voice_sync import sync_voice
from reviews_phim.stages.s4_edit import render_review_video
from reviews_phim.stages.s5_qa import run_qa
from reviews_phim.stages.s6_learn import LessonStore, record_human_or_youtube_feedback


def _create_synthetic_multi_scene_movie(out_mp4: Path) -> None:
    """Create a 16s video with 4 distinct moving scenes so PySceneDetect detects multiple shots."""
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=30:duration=4",
            "-f",
            "lavfi",
            "-i",
            "smptebars=size=1280x720:rate=30:duration=4",
            "-f",
            "lavfi",
            "-i",
            "rgbtestsrc=size=1280x720:rate=30:duration=4",
            "-f",
            "lavfi",
            "-i",
            "mandelbrot=size=1280x720:rate=30:end_pts=120",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=44100:duration=16",
            "-filter_complex",
            "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "4:a",
            "-t",
            "16",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(out_mp4),
        ]
    )


def _create_synthetic_voice_segments(voice_dir: Path, segment_ids: list[str], dur_sec: float = 2.5) -> None:
    voice_dir.mkdir(parents=True, exist_ok=True)
    for idx, sid in enumerate(segment_ids):
        freq = 330 + idx * 45
        run_cmd(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={freq}:sample_rate=44100:duration={dur_sec:.2f}",
                "-af",
                "volume=0.4",
                str(voice_dir / f"{sid}.wav"),
            ]
        )


def test_full_offline_pipeline_end_to_end(tmp_path: Path) -> None:
    # Set up isolated project root in tmp_path with project configs
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "memory" / "prompt_versions").mkdir(parents=True, exist_ok=True)
    real_root = Path(__file__).resolve().parents[1]
    for cfg_name in ("channel_profile.yaml", "copyright_policy.yaml"):
        src_cfg = real_root / "config" / cfg_name
        (tmp_path / "config" / cfg_name).write_text(src_cfg.read_text(encoding="utf-8"), encoding="utf-8")

    # Use 1280x720 target resolution in test policy for fast CPU encode
    policy_path = tmp_path / "config" / "copyright_policy.yaml"
    policy_text = policy_path.read_text(encoding="utf-8")
    policy_text = policy_text.replace("target_width: 1920", "target_width: 1280").replace(
        "target_height: 1080", "target_height: 720"
    )
    policy_path.write_text(policy_text, encoding="utf-8")

    settings = AppSettings(project_root=tmp_path, gemini_api_key="")
    run_dir = settings.runs_dir / "e2e_test_run"

    movie_path = tmp_path / "sample_movie.mp4"
    _create_synthetic_multi_scene_movie(movie_path)

    # Stage 1: Analyze with real PySceneDetect
    scene_map = analyze_movie(
        movie_path=movie_path,
        run_dir=run_dir,
        movie_title="Phim Kiểm Thử",
        skip_asr=True,
        offline=True,
        settings=settings,
    )
    assert len(scene_map.scenes) >= 3
    assert (run_dir / "scene_map.json").exists()
    assert len(scene_map.storyboard_paths) >= 1
    sb_file = Path(scene_map.storyboard_paths[0])
    assert sb_file.exists() and sb_file.stat().st_size > 1000

    # Stage 2: Script with LangGraph reflection
    script = write_review_script(run_dir=run_dir, max_iterations=2, offline=True, settings=settings)
    assert len(script.segments) == 5
    assert (run_dir / "voice_studio_cue_sheet.txt").exists()

    # Stage 3: Sync simulated Voice Studio WAV segments
    voice_dir = tmp_path / "voice_studio"
    _create_synthetic_voice_segments(voice_dir, [s.segment_id for s in script.segments], dur_sec=2.5)
    synced = sync_voice(run_dir=run_dir, voice_dir=voice_dir, trim_silence=False, settings=settings)
    assert all(s.actual_audio_duration_sec and s.actual_audio_duration_sec > 2.0 for s in synced.segments)

    # Stage 4: Copyright-safe FFmpeg render with burned Vietnamese ASS subtitles + -14 LUFS
    plan = render_review_video(run_dir=run_dir, burn_subtitles=True, settings=settings)
    final_mp4 = Path(plan.output_path)
    assert final_mp4.exists()
    out_info = probe_media(final_mp4)
    assert out_info.has_video and out_info.has_audio
    assert out_info.width == 1280 and out_info.height == 720
    assert 11.5 <= out_info.duration_sec <= 13.5

    # Stage 5: Real FFmpeg QA gate + QA storyboard image
    qa_report = run_qa(run_dir=run_dir, with_ai=False, auto_learn=True, settings=settings)
    assert qa_report.passed is True, f"QA failed: {qa_report.recommended_fixes}"
    assert qa_report.score_0_100 >= 90
    qa_sb = Path(qa_report.qa_storyboard_path)
    assert qa_sb.exists() and qa_sb.stat().st_size > 1000

    # Stage 6: Feedback ingestion into episodic memory
    lessons = record_human_or_youtube_feedback(
        FeedbackEntry(
            run_id="e2e_test_run",
            source="youtube_analytics",
            rating_1_10=8.5,
            retention_pct=31.0,
            issues=["Phần chuyển đoạn giữa hồi 1 và hồi 2 hơi chậm"],
        ),
        settings=settings,
        use_ai=False,
    )
    assert len(lessons) >= 2
    store = LessonStore(settings.lessons_path)
    assert len(store.load_all()) >= 2

