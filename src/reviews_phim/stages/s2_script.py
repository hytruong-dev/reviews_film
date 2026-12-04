"""Stage 2: Script generation with a LangGraph Generator -> Critic -> Refiner reflection loop."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from reviews_phim.config import AppSettings, ChannelProfile, load_channel_profile
from reviews_phim.schemas import CritiqueNote, Lesson, ReviewScript, SceneMap, ScriptSegment
from reviews_phim.stages.s6_learn import LessonStore


class CriticDecision(BaseModel):
    passed: bool
    score: int = Field(ge=0, le=100)
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ScriptGraphState(TypedDict):
    scene_map: SceneMap
    profile: ChannelProfile
    lessons: list[Lesson]
    prompt_version: str
    max_iterations: int
    iteration: int
    draft: ReviewScript | None
    critique_history: list[CritiqueNote]
    needs_revision: bool


def _active_prompt_version(prompt_dir: Path) -> str:
    versions = sorted(prompt_dir.glob("v*.json"))
    return versions[-1].stem if versions else "v1"


def _format_lessons_block(lessons: list[Lesson]) -> str:
    if not lessons:
        return "Không có bài học bổ sung."
    return "\n".join(
        f"- [{l.severity.upper()} | {l.stage}] Tránh: {l.mistake} => Quy tắc: {l.rule_to_follow}"
        for l in lessons
    )


def _format_scenes_block(scene_map: SceneMap) -> str:
    return "\n".join(
        f"- {s.scene_id} ({s.start_sec:.1f}s-{s.end_sec:.1f}s, {s.action_intensity}): {s.visual_summary}"
        for s in scene_map.scenes
    )


def _heuristic_offline_script(
    scene_map: SceneMap,
    profile: ChannelProfile,
    prompt_version: str,
) -> ReviewScript:
    """Create a structured Vietnamese review script deterministically for offline testing."""
    scenes = scene_map.scenes
    if not scenes:
        raise ValueError("SceneMap has 0 scenes; cannot build script.")

    sections: list[tuple[str, str]] = [
        (
            "hook",
            f"Bạn sẽ làm gì nếu chỉ còn vài giây để thay đổi tất cả? Trong {scene_map.movie_title}, từng khung hình mở đầu đã đặt ra một câu hỏi khiến người xem không thể rời mắt.",
        ),
        (
            "intro",
            f"Chào mừng bạn đến với {profile.channel_name}. Hôm nay chúng ta cùng phân tích {scene_map.movie_title} — một tác phẩm xoay quanh {', '.join(scene_map.themes) or 'những xung đột tâm lý gay gắt'}.",
        ),
        (
            "act1",
            "Ngay từ hồi mở đầu, nhịp phim được đẩy lên rất gọn: nhân vật chính buộc phải đối diện với biến cố đầu tiên, và góc quay cận cảnh cho thấy rõ sự giằng xé nội tâm thay vì giải thích dài dòng.",
        ),
        (
            "act2",
            "Điểm đáng giá nhất nằm ở cách đạo diễn lật ngược kỳ vọng của khán giả. Không chỉ kể chuyện, bộ phim đặt người xem vào thế phải tự chất vấn động cơ đằng sau từng lựa chọn.",
        ),
        (
            "ending",
            "Tổng kết lại, đây là một bộ phim giàu tính bình luận và đáng xem. Mình chấm tác phẩm này 8.5/10 nhờ cách kiểm soát nhịp điệu chắc tay. Còn bạn nghĩ sao về cái kết? Hãy bình luận bên dưới nhé!",
        ),
    ]

    segments: list[ScriptSegment] = []
    n_scenes = len(scenes)
    for idx, (section, text) in enumerate(sections, start=1):
        scene_idx = min(n_scenes - 1, int((idx - 1) * n_scenes / len(sections)))
        target_id = scenes[scene_idx].scene_id
        word_count = len(text.split())
        est_dur = max(3.0, round(word_count / (profile.words_per_minute_vi / 60.0), 2))
        segments.append(
            ScriptSegment(
                segment_id=f"{idx:03d}",
                section=section,  # type: ignore[arg-type]
                narration_text=text,
                estimated_duration_sec=est_dur,
                target_scene_ids=[target_id],
                visual_notes=f"Minh họa bằng {target_id}",
                emotion_tone="engaging",
            )
        )

    return ReviewScript(
        movie_title=scene_map.movie_title,
        video_title_options=[
            f"Review {scene_map.movie_title}: Cú twist không ai ngờ tới!",
            f"Giải mã {scene_map.movie_title} — Chi tiết ẩn giấu ít ai để ý",
        ],
        thumbnail_ideas=[
            f"Cận cảnh biểu cảm kịch tính của nhân vật + chữ lớn: 'SỰ THẬT ĐẰNG SAU {scene_map.movie_title.upper()}'"
        ],
        description=f"Phân tích và bình luận chuyên sâu phim {scene_map.movie_title} bởi {profile.channel_name}.",
        tags=["review phim", "phân tích phim", scene_map.movie_title.lower()],
        segments=segments,
        prompt_version=prompt_version,
    )


def _deterministic_rule_critic(
    script: ReviewScript,
    scene_map: SceneMap,
    profile: ChannelProfile,
) -> CriticDecision:
    """Validate structural, Fair-Use, taboo-word, and scene-reference constraints."""
    issues: list[str] = []
    suggestions: list[str] = []
    valid_ids = {s.scene_id for s in scene_map.scenes}

    if not script.segments:
        issues.append("Kịch bản không có phân đoạn (segments) nào.")
    else:
        hook = script.segments[0]
        if hook.section != "hook":
            issues.append("Phân đoạn đầu tiên phải là 'hook'.")
        if hook.estimated_duration_sec > profile.hook_duration_seconds_max + 10:
            issues.append("Đoạn hook mở đầu quá dài so với ngưỡng giữ chân khán giả.")

    full_text = " ".join(seg.narration_text.lower() for seg in script.segments)
    for taboo in profile.monetization_taboo_words:
        if taboo.lower() in full_text:
            issues.append(f"Phát hiện từ nhạy cảm dễ vàng tiền: '{taboo}'.")
            suggestions.append(f"Thay thế từ '{taboo}' bằng cách diễn đạt ẩn dụ an toàn hơn.")

    for seg in script.segments:
        if not seg.narration_text.strip():
            issues.append(f"Segment {seg.segment_id} có narration_text rỗng.")
        bad_refs = [sid for sid in seg.target_scene_ids if sid not in valid_ids]
        if bad_refs or not seg.target_scene_ids:
            issues.append(f"Segment {seg.segment_id} tham chiếu scene_id không hợp lệ: {bad_refs}")
            suggestions.append("Gán lại target_scene_ids khớp với scene_map.json.")

    score = max(0, 100 - len(issues) * 20)
    return CriticDecision(
        passed=len(issues) == 0,
        score=score,
        issues=issues,
        suggestions=suggestions,
    )


def build_reflection_graph(
    generator_fn: Callable[[ScriptGraphState], ReviewScript],
    critic_fn: Callable[[ScriptGraphState], CriticDecision],
    refiner_fn: Callable[[ScriptGraphState], ReviewScript],
) -> Any:
    """Construct a LangGraph Generator -> Critic -> Refiner reflection workflow."""

    def generate_node(state: ScriptGraphState) -> dict[str, Any]:
        draft = generator_fn(state)
        return {"draft": draft, "iteration": 1}

    def critique_node(state: ScriptGraphState) -> dict[str, Any]:
        assert state["draft"] is not None
        decision = critic_fn(state)
        note = CritiqueNote(
            iteration=state["iteration"],
            passed=decision.passed,
            score=decision.score,
            issues=decision.issues,
            suggestions=decision.suggestions,
        )
        history = [*state["critique_history"], note]
        needs_rev = (not decision.passed) and (state["iteration"] < state["max_iterations"])
        return {"critique_history": history, "needs_revision": needs_rev}

    def refine_node(state: ScriptGraphState) -> dict[str, Any]:
        refined = refiner_fn(state)
        return {"draft": refined, "iteration": state["iteration"] + 1}

    def route_after_critique(state: ScriptGraphState) -> str:
        return "refine_script" if state["needs_revision"] else END

    builder = StateGraph(ScriptGraphState)
    builder.add_node("generate_script", generate_node)
    builder.add_node("critique_script", critique_node)
    builder.add_node("refine_script", refine_node)

    builder.add_edge(START, "generate_script")
    builder.add_edge("generate_script", "critique_script")
    builder.add_conditional_edges("critique_script", route_after_critique)
    builder.add_edge("refine_script", "critique_script")
    return builder.compile()


def export_voice_studio_artifacts(script: ReviewScript, run_dir: Path) -> None:
    """Export numbered Voice Studio cue sheets so the user can record/generate matching audio."""
    lines = [
        f"# VOICE STUDIO CUE SHEET — {script.movie_title}",
        "# Đặt tên file audio xuất ra theo đúng mã segment_id (ví dụ: 001.wav, 002.wav, ...)",
        "",
    ]
    template: list[dict[str, Any]] = []
    for seg in script.segments:
        lines.append(
            f"[{seg.segment_id}] ({seg.section} | ~{seg.estimated_duration_sec:.1f}s | tone: {seg.emotion_tone})"
        )
        lines.append(seg.narration_text)
        lines.append("")
        template.append(
            {
                "segment_id": seg.segment_id,
                "expected_filename": f"{seg.segment_id}.wav",
                "section": seg.section,
                "emotion_tone": seg.emotion_tone,
                "narration_text": seg.narration_text,
            }
        )

    (run_dir / "voice_studio_cue_sheet.txt").write_text("\n".join(lines), encoding="utf-8")
    (run_dir / "voice_segments_template.json").write_text(
        json.dumps(template, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def validate_and_export_script(
    run_dir: Path,
    settings: AppSettings | None = None,
) -> tuple[ReviewScript, CriticDecision]:
    """Validate an Antigravity-authored review_script.json and export Voice Studio cue sheets."""
    cfg = settings or AppSettings()
    scene_map_path = run_dir / "scene_map.json"
    script_path = run_dir / "review_script.json"
    if not scene_map_path.exists():
        raise FileNotFoundError(f"Missing scene_map.json in {run_dir}. Run 'analyze' first.")
    if not script_path.exists():
        raise FileNotFoundError(f"Missing review_script.json in {run_dir}.")

    scene_map = SceneMap.model_validate_json(scene_map_path.read_text(encoding="utf-8"))
    script = ReviewScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    profile = load_channel_profile(cfg)
    store = LessonStore(cfg.lessons_path, use_mem0=cfg.use_mem0)
    lessons = store.get_for_stages(["script", "youtube", "qa", "edit"])

    decision = _deterministic_rule_critic(script, scene_map, profile)
    next_iter = (script.critique_history[-1].iteration + 1) if script.critique_history else 1
    script.critique_history.append(
        CritiqueNote(
            iteration=next_iter,
            passed=decision.passed,
            score=decision.score,
            issues=decision.issues,
            suggestions=decision.suggestions,
        )
    )
    script.prompt_version = _active_prompt_version(cfg.prompt_versions_dir)
    script_path.write_text(script.model_dump_json(indent=2), encoding="utf-8")

    if decision.passed:
        store.mark_applied([l.lesson_id for l in lessons])
        export_voice_studio_artifacts(script, run_dir)

    return script, decision


def write_review_script(
    run_dir: Path,
    max_iterations: int = 2,
    offline: bool = False,
    use_gemini_api: bool = False,
    settings: AppSettings | None = None,
) -> ReviewScript:
    """Run Stage 2 on <run_dir>/scene_map.json and save review_script.json + cue sheets."""
    cfg = settings or AppSettings()
    scene_map_path = run_dir / "scene_map.json"
    if not scene_map_path.exists():
        raise FileNotFoundError(f"Missing scene_map.json in {run_dir}. Run 'analyze' first.")

    scene_map = SceneMap.model_validate_json(scene_map_path.read_text(encoding="utf-8"))
    profile = load_channel_profile(cfg)
    store = LessonStore(cfg.lessons_path, use_mem0=cfg.use_mem0)
    lessons = store.get_for_stages(["script", "youtube", "qa", "edit"])
    prompt_ver = _active_prompt_version(cfg.prompt_versions_dir)

    api_key = (cfg.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    use_live_llm = use_gemini_api and (not offline) and bool(api_key)

    if use_live_llm:
        from reviews_phim.llm.gemini_client import GeminiClient

        writer = GeminiClient(api_key=api_key, default_model=cfg.gemini_writer_model)
        critic = GeminiClient(api_key=api_key, default_model=cfg.gemini_critic_model)

        def _gen(state: ScriptGraphState) -> ReviewScript:
            prompt = (
                f"Bạn là biên kịch cho kênh YouTube '{state['profile'].channel_name}'.\n"
                f"Phong cách: {state['profile'].persona}\n"
                f"Mục tiêu: Kịch bản review phim '{state['scene_map'].movie_title}' bằng tiếng Việt, "
                f"tổng thời lượng {state['profile'].target_review_minutes_min}-{state['profile'].target_review_minutes_max} phút.\n"
                f"Các bài học bắt buộc tuân thủ:\n{_format_lessons_block(state['lessons'])}\n\n"
                f"Từ cấm (dễ vàng tiền): {', '.join(state['profile'].monetization_taboo_words)}\n\n"
                f"Tóm tắt phim:\n{state['scene_map'].overall_plot_summary}\n\n"
                f"Danh sách phân cảnh hợp lệ:\n{_format_scenes_block(state['scene_map'])}\n\n"
                "Hãy đánh số segment_id dạng '001', '002'... và gán target_scene_ids hợp lệ cho từng đoạn."
            )
            res = writer.generate_structured(prompt, ReviewScript)
            res.prompt_version = state["prompt_version"]
            return res

        def _crit(state: ScriptGraphState) -> CriticDecision:
            assert state["draft"] is not None
            rule_check = _deterministic_rule_critic(state["draft"], state["scene_map"], state["profile"])
            prompt = (
                "Đóng vai Tổng biên tập YouTube khó tính, hãy chấm điểm kịch bản review phim dưới đây.\n"
                "Kiểm tra: Hook 25s đầu có đủ cuốn không? Có bị kể cốt truyện thuần túy thiếu bình luận Fair Use không? "
                "Có vi phạm bài học quá khứ không?\n"
                f"Lỗi kỹ thuật đã phát hiện tự động: {rule_check.issues}\n"
                f"Bài học quá khứ:\n{_format_lessons_block(state['lessons'])}\n\n"
                f"Kịch bản:\n{state['draft'].model_dump_json(indent=2)}"
            )
            ai_check = critic.generate_structured(prompt, CriticDecision)
            merged_issues = list(dict.fromkeys([*rule_check.issues, *ai_check.issues]))
            merged_suggestions = list(dict.fromkeys([*rule_check.suggestions, *ai_check.suggestions]))
            return CriticDecision(
                passed=rule_check.passed and ai_check.passed,
                score=min(rule_check.score, ai_check.score),
                issues=merged_issues,
                suggestions=merged_suggestions,
            )

        def _ref(state: ScriptGraphState) -> ReviewScript:
            assert state["draft"] is not None
            last_note = state["critique_history"][-1]
            prompt = (
                "Hãy viết lại kịch bản review phim dưới đây để khắc phục toàn bộ các lỗi được chỉ ra.\n"
                f"Lỗi cần sửa: {last_note.issues}\n"
                f"Gợi ý cải thiện: {last_note.suggestions}\n"
                f"Danh sách scene_id hợp lệ:\n{_format_scenes_block(state['scene_map'])}\n\n"
                f"Bản nháp cũ:\n{state['draft'].model_dump_json(indent=2)}"
            )
            res = writer.generate_structured(prompt, ReviewScript)
            res.prompt_version = state["prompt_version"]
            return res
    else:
        def _gen(state: ScriptGraphState) -> ReviewScript:
            return _heuristic_offline_script(state["scene_map"], state["profile"], state["prompt_version"])

        def _crit(state: ScriptGraphState) -> CriticDecision:
            assert state["draft"] is not None
            return _deterministic_rule_critic(state["draft"], state["scene_map"], state["profile"])

        def _ref(state: ScriptGraphState) -> ReviewScript:
            assert state["draft"] is not None
            valid_ids = [s.scene_id for s in state["scene_map"].scenes]
            fixed = state["draft"].model_copy(deep=True)
            for idx, seg in enumerate(fixed.segments):
                if not seg.target_scene_ids or any(sid not in valid_ids for sid in seg.target_scene_ids):
                    seg.target_scene_ids = [valid_ids[idx % len(valid_ids)]]
            return fixed

    graph = build_reflection_graph(_gen, _crit, _ref)
    final_state = graph.invoke(
        {
            "scene_map": scene_map,
            "profile": profile,
            "lessons": lessons,
            "prompt_version": prompt_ver,
            "max_iterations": max(1, max_iterations),
            "iteration": 0,
            "draft": None,
            "critique_history": [],
            "needs_revision": False,
        }
    )

    script: ReviewScript = final_state["draft"]
    script.critique_history = final_state["critique_history"]
    store.mark_applied([l.lesson_id for l in lessons])

    (run_dir / "review_script.json").write_text(
        script.model_dump_json(indent=2),
        encoding="utf-8",
    )
    export_voice_studio_artifacts(script, run_dir)
    return script

