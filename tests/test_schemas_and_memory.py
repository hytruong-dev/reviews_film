"""Unit tests for configuration, schemas, episodic memory, copyright math, and LangGraph reflection."""

from __future__ import annotations

from pathlib import Path

from reviews_phim.config import AppSettings, CopyrightPolicy, load_channel_profile, load_copyright_policy
from reviews_phim.schemas import QACheckItem, QAReport, ReviewScript, SceneItem, SceneMap, ScriptSegment, VisualCue
from reviews_phim.stages.s2_script import (
    CriticDecision,
    ScriptGraphState,
    build_reflection_graph,
    validate_and_export_script,
)
from reviews_phim.stages.s4_edit import build_copyright_safe_edit_plan
from reviews_phim.stages.s6_learn import (
    LessonStore,
    create_lesson,
    ingest_qa_failures,
    optimize_prompts_with_dspy,
)


def test_load_default_configs() -> None:
    settings = AppSettings()
    profile = load_channel_profile(settings)
    policy = load_copyright_policy(settings)
    assert profile.language == "vi"
    assert len(profile.narrative_structure) >= 5
    assert policy.max_continuous_clip_seconds == 4.0
    assert policy.original_audio_volume == 0.0


def test_lesson_store_deduplication_and_filtering(tmp_path: Path) -> None:
    store = LessonStore(tmp_path / "lessons.json")
    l1 = create_lesson(
        stage="script",
        mistake="Hook quá dài",
        rule_to_follow="Hook tối đa 25 giây",
        severity="error",
    )
    l2_dup = create_lesson(
        stage="script",
        mistake="Hook quá dài",
        rule_to_follow="Hook  tối đa  25 giây",
        severity="error",
    )
    _, created1 = store.add_lesson(l1)
    _, created2 = store.add_lesson(l2_dup)
    assert created1 is True
    assert created2 is False

    fetched = store.get_for_stages(["script"])
    assert len(fetched) == 1
    store.mark_applied([fetched[0].lesson_id])
    assert store.load_all()[0].times_applied == 1


def test_ingest_qa_failures_and_dspy_prompt_version(tmp_path: Path) -> None:
    lessons_path = tmp_path / "memory" / "lessons.json"
    prompt_dir = tmp_path / "memory" / "prompt_versions"
    settings = AppSettings(project_root=tmp_path, gemini_api_key="")
    settings.memory_dir.mkdir(parents=True, exist_ok=True)
    store = LessonStore(lessons_path)

    report = QAReport(
        video_path="dummy.mp4",
        passed=False,
        score_0_100=75,
        checks=[
            QACheckItem(
                name="max_clip_duration",
                category="copyright",
                passed=False,
                severity="error",
                details="Clip dài 6.2s vượt ngưỡng 4.0s",
            )
        ],
    )
    added = ingest_qa_failures(report, run_id="test_run", store=store)
    assert len(added) == 1
    assert added[0].stage == "edit"

    out_prompt = optimize_prompts_with_dspy(settings=settings)
    assert out_prompt.exists()
    assert out_prompt.name == "v1.json"
    assert prompt_dir.exists()


def test_copyright_safe_edit_plan_never_exceeds_max_clip() -> None:
    policy = CopyrightPolicy(max_continuous_clip_seconds=4.0, min_clip_seconds=1.5)
    scene_map = SceneMap(
        movie_title="Test Movie",
        movie_path="movie.mp4",
        duration_sec=30.0,
        fps=30.0,
        width=1920,
        height=1080,
        scenes=[
            SceneItem(scene_id="scene_001", start_sec=0.0, end_sec=10.0, duration_sec=10.0),
            SceneItem(scene_id="scene_002", start_sec=10.0, end_sec=20.0, duration_sec=10.0),
            SceneItem(scene_id="scene_003", start_sec=20.0, end_sec=30.0, duration_sec=10.0),
        ],
    )
    script = ReviewScript(
        movie_title="Test Movie",
        segments=[
            ScriptSegment(
                segment_id="001",
                section="hook",
                narration_text="Một câu dẫn dài 14 giây để kiểm tra tách clip an toàn bản quyền.",
                estimated_duration_sec=14.0,
                actual_audio_duration_sec=14.0,
                target_scene_ids=["scene_001"],
            )
        ],
    )
    plan = build_copyright_safe_edit_plan(
        script=script,
        scene_map=scene_map,
        policy=policy,
        output_path=Path("out.mp4"),
    )
    assert len(plan.clips) >= 4
    assert all(c.target_duration_sec <= policy.max_continuous_clip_seconds + 0.01 for c in plan.clips)
    assert all((c.source_end_sec - c.source_start_sec) <= policy.max_continuous_clip_seconds + 0.01 for c in plan.clips)
    assert abs(sum(c.target_duration_sec for c in plan.clips) - 14.0) < 0.05


def test_copyright_safe_edit_plan_never_repeats_or_overlaps_clips() -> None:
    policy = CopyrightPolicy(max_continuous_clip_seconds=4.0, min_clip_seconds=1.5, speed_factor=1.03)
    scene_map = SceneMap(
        movie_title="Test Movie",
        movie_path="movie.mp4",
        duration_sec=60.0,
        fps=30.0,
        width=1920,
        height=1080,
        scenes=[
            SceneItem(scene_id="scene_001", start_sec=0.0, end_sec=12.0, duration_sec=12.0),
            SceneItem(scene_id="scene_002", start_sec=12.0, end_sec=27.0, duration_sec=15.0),
            SceneItem(scene_id="scene_003", start_sec=27.0, end_sec=42.0, duration_sec=15.0),
        ],
    )
    script = ReviewScript(
        movie_title="Test Movie",
        segments=[
            ScriptSegment(
                segment_id="001",
                section="hook",
                narration_text="Hook teaser nhanh không lặp.",
                estimated_duration_sec=3.5,
                actual_audio_duration_sec=3.5,
                target_scene_ids=["scene_002"],
            ),
            ScriptSegment(
                segment_id="002",
                section="intro",
                narration_text="Đoạn mở đầu dài cần trải đều nhiều cảnh không bị lùi ngược thời gian.",
                estimated_duration_sec=18.0,
                actual_audio_duration_sec=18.0,
                target_scene_ids=["scene_001", "scene_002"],
            ),
            ScriptSegment(
                segment_id="003",
                section="act1",
                narration_text="Đoạn tiếp theo nối ngay cảnh hai nhưng tuyệt đối không lặp lại đoạn trước.",
                estimated_duration_sec=14.0,
                actual_audio_duration_sec=14.0,
                target_scene_ids=["scene_002", "scene_003"],
            ),
        ],
    )
    plan = build_copyright_safe_edit_plan(
        script=script,
        scene_map=scene_map,
        policy=policy,
        output_path=Path("out.mp4"),
    )
    sorted_clips = sorted(plan.clips, key=lambda c: c.source_start_sec)
    for i in range(len(sorted_clips) - 1):
        c1, c2 = sorted_clips[i], sorted_clips[i + 1]
        assert c1.source_end_sec <= c2.source_start_sec + 0.01, (
            f"Clips {c1.clip_index} and {c2.clip_index} overlap: "
            f"[{c1.source_start_sec}-{c1.source_end_sec}] vs [{c2.source_start_sec}-{c2.source_end_sec}]"
        )


def test_visual_cues_lock_exact_phrase_to_source_window() -> None:
    policy = CopyrightPolicy(max_continuous_clip_seconds=4.0, min_clip_seconds=1.5, speed_factor=1.03)
    scene_map = SceneMap(
        movie_title="Test Movie",
        movie_path="movie.mp4",
        duration_sec=90.0,
        fps=30.0,
        width=1920,
        height=1080,
        scenes=[
            SceneItem(scene_id="scene_001", start_sec=0.0, end_sec=30.0, duration_sec=30.0),
            SceneItem(scene_id="scene_002", start_sec=30.0, end_sec=60.0, duration_sec=30.0),
            SceneItem(scene_id="scene_003", start_sec=60.0, end_sec=90.0, duration_sec=30.0),
        ],
    )
    script = ReviewScript(
        movie_title="Test Movie",
        segments=[
            ScriptSegment(
                segment_id="001",
                section="act2",
                narration_text="Câu 1 cảnh xanh tối. Câu 2 hồi tưởng bánh kem. Câu 3 đuổi ra ngoài.",
                estimated_duration_sec=12.0,
                actual_audio_duration_sec=12.0,
                target_scene_ids=["scene_001", "scene_002", "scene_003"],
                visual_cues=[
                    VisualCue(start_offset_sec=0.0, end_offset_sec=4.0, source_start_sec=62.0, source_end_sec=70.0, note="Phòng xanh tối"),
                    VisualCue(start_offset_sec=4.0, end_offset_sec=8.0, source_start_sec=35.0, source_end_sec=45.0, note="Bánh kem hồi tưởng"),
                    VisualCue(start_offset_sec=8.0, end_offset_sec=12.0, source_start_sec=12.0, source_end_sec=20.0, note="Đuổi ra ngoài"),
                ],
            )
        ],
    )
    plan = build_copyright_safe_edit_plan(script, scene_map, policy, Path("out.mp4"))
    assert len(plan.clips) >= 3
    # Verify exact beat order: first cue clips are 62..70s, second 35..45s, third 12..20s
    t = 0.0
    for c in plan.clips:
        mid_t = t + c.target_duration_sec / 2.0
        if mid_t < 4.0:
            assert 62.0 <= c.source_start_sec and c.source_end_sec <= 70.0
        elif mid_t < 8.0:
            assert 35.0 <= c.source_start_sec and c.source_end_sec <= 45.0
        else:
            assert 12.0 <= c.source_start_sec and c.source_end_sec <= 20.0
        t += c.target_duration_sec
    assert abs(t - 12.0) < 0.05


def test_langgraph_reflection_loops_on_failure() -> None:
    calls = {"gen": 0, "crit": 0, "ref": 0}
    scene_map = SceneMap(
        movie_title="Demo",
        movie_path="demo.mp4",
        duration_sec=10.0,
        fps=30.0,
        width=1280,
        height=720,
        scenes=[SceneItem(scene_id="scene_001", start_sec=0.0, end_sec=10.0, duration_sec=10.0)],
    )

    def gen(state: ScriptGraphState) -> ReviewScript:
        calls["gen"] += 1
        return ReviewScript(
            movie_title="Demo",
            segments=[
                ScriptSegment(
                    segment_id="001",
                    section="hook",
                    narration_text="Draft 1",
                    estimated_duration_sec=3.0,
                    target_scene_ids=["scene_001"],
                )
            ],
        )

    def crit(state: ScriptGraphState) -> CriticDecision:
        calls["crit"] += 1
        if calls["crit"] == 1:
            return CriticDecision(passed=False, score=50, issues=["Hook yếu"], suggestions=["Thêm câu hỏi"])
        return CriticDecision(passed=True, score=90)

    def ref(state: ScriptGraphState) -> ReviewScript:
        calls["ref"] += 1
        assert state["draft"] is not None
        updated = state["draft"].model_copy(deep=True)
        updated.segments[0].narration_text = "Draft 2 improved"
        return updated

    graph = build_reflection_graph(gen, crit, ref)
    out = graph.invoke(
        {
            "scene_map": scene_map,
            "profile": load_channel_profile(),
            "lessons": [],
            "prompt_version": "v1",
            "max_iterations": 2,
            "iteration": 0,
            "draft": None,
            "critique_history": [],
            "needs_revision": False,
        }
    )
    assert calls == {"gen": 1, "crit": 2, "ref": 1}
    assert out["draft"].segments[0].narration_text == "Draft 2 improved"
    assert len(out["critique_history"]) == 2
    assert out["critique_history"][0].passed is False
    assert out["critique_history"][1].passed is True


def test_validate_and_export_script_for_antigravity_authored_json(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "memory" / "prompt_versions").mkdir(parents=True, exist_ok=True)
    real_root = Path(__file__).resolve().parents[1]
    for cfg_name in ("channel_profile.yaml", "copyright_policy.yaml"):
        src_cfg = real_root / "config" / cfg_name
        (tmp_path / "config" / cfg_name).write_text(src_cfg.read_text(encoding="utf-8"), encoding="utf-8")

    settings = AppSettings(project_root=tmp_path, gemini_api_key="")
    run_dir = settings.runs_dir / "ag_run"
    run_dir.mkdir(parents=True, exist_ok=True)

    scene_map = SceneMap(
        movie_title="Demo Film",
        movie_path="demo.mp4",
        duration_sec=10.0,
        fps=30.0,
        width=1280,
        height=720,
        scenes=[SceneItem(scene_id="scene_001", start_sec=0.0, end_sec=10.0, duration_sec=10.0)],
    )
    (run_dir / "scene_map.json").write_text(scene_map.model_dump_json(indent=2), encoding="utf-8")

    # 1. Invalid script (bad scene_id + taboo word) fails validation and does not export cue sheet
    bad_script = ReviewScript(
        movie_title="Demo Film",
        segments=[
            ScriptSegment(
                segment_id="001",
                section="hook",
                narration_text="Cảnh mở đầu rất căng thẳng nhưng nhắc đến từ tự tử nhạy cảm.",
                estimated_duration_sec=4.0,
                target_scene_ids=["scene_999"],
            )
        ],
    )
    (run_dir / "review_script.json").write_text(bad_script.model_dump_json(indent=2), encoding="utf-8")
    _, bad_decision = validate_and_export_script(run_dir=run_dir, settings=settings)
    assert bad_decision.passed is False
    assert len(bad_decision.issues) >= 2
    assert not (run_dir / "voice_studio_cue_sheet.txt").exists()

    # 2. Fixed Antigravity-authored script passes and exports Voice Studio cue sheet
    good_script = ReviewScript(
        movie_title="Demo Film",
        segments=[
            ScriptSegment(
                segment_id="001",
                section="hook",
                narration_text="Một lựa chọn tưởng chừng đơn giản lại đẩy cả nhân vật vào vòng xoáy nghẹt thở.",
                estimated_duration_sec=5.0,
                target_scene_ids=["scene_001"],
            )
        ],
    )
    (run_dir / "review_script.json").write_text(good_script.model_dump_json(indent=2), encoding="utf-8")
    saved_script, good_decision = validate_and_export_script(run_dir=run_dir, settings=settings)
    assert good_decision.passed is True
    assert len(saved_script.critique_history) == 1
    assert (run_dir / "voice_studio_cue_sheet.txt").exists()
    assert (run_dir / "voice_segments_template.json").exists()

