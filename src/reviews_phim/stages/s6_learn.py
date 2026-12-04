"""Stage 6: Self-learning episodic memory, feedback ingestion, and DSPy prompt optimization."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from reviews_phim.config import AppSettings
from reviews_phim.schemas import FeedbackEntry, Lesson, LessonStage, QAReport, utc_now_iso


class DistilledLessonPayload(BaseModel):
    lessons: list[Lesson] = Field(default_factory=list)


class Mem0Adapter:
    """Optional Mem0 cloud/local memory bridge; disabled unless USE_MEM0=true and configured."""

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled
        self._client: Any = None
        if enabled:
            try:
                from mem0 import Memory  # type: ignore

                self._client = Memory()
            except Exception:
                self._client = None

    @property
    def active(self) -> bool:
        return self._client is not None

    def add_lesson(self, lesson: Lesson) -> None:
        if not self._client:
            return
        try:
            text = f"[{lesson.stage}] Mistake: {lesson.mistake} | Rule: {lesson.rule_to_follow}"
            self._client.add(text, user_id="reviews_phim_channel", metadata={"stage": lesson.stage})
        except Exception:
            pass

    def search(self, query: str, limit: int = 5) -> list[str]:
        if not self._client:
            return []
        try:
            results = self._client.search(query=query, user_id="reviews_phim_channel", limit=limit)
            items = results.get("results", []) if isinstance(results, dict) else results
            return [str(item.get("memory", "")) for item in items if isinstance(item, dict)]
        except Exception:
            return []


class LessonStore:
    """Persistent JSON episodic memory store for learned mistakes and production rules."""

    def __init__(self, lessons_path: Path, use_mem0: bool = False) -> None:
        self.lessons_path = lessons_path
        self.lessons_path.parent.mkdir(parents=True, exist_ok=True)
        self.mem0 = Mem0Adapter(enabled=use_mem0)
        if not self.lessons_path.exists():
            self._save([])

    def load_all(self) -> list[Lesson]:
        if not self.lessons_path.exists():
            return []
        raw = json.loads(self.lessons_path.read_text(encoding="utf-8") or "[]")
        return [Lesson.model_validate(item) for item in raw]

    def _save(self, lessons: list[Lesson]) -> None:
        payload = [lesson.model_dump() for lesson in lessons]
        self.lessons_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add_lesson(self, lesson: Lesson) -> tuple[Lesson, bool]:
        """Add a lesson if not already present (deduplicated by stage + normalized rule)."""
        lessons = self.load_all()
        norm_rule = " ".join(lesson.rule_to_follow.lower().split())
        norm_mistake = " ".join(lesson.mistake.lower().split())
        for existing in lessons:
            if existing.stage == lesson.stage and (
                " ".join(existing.rule_to_follow.lower().split()) == norm_rule
                or " ".join(existing.mistake.lower().split()) == norm_mistake
            ):
                return existing, False

        lessons.append(lesson)
        self._save(lessons)
        self.mem0.add_lesson(lesson)
        return lesson, True

    def get_for_stages(self, stages: list[LessonStage], limit: int = 12) -> list[Lesson]:
        """Fetch top relevant lessons for the requested pipeline stages."""
        lessons = self.load_all()
        filtered = [l for l in lessons if l.stage in stages]
        severity_rank = {"error": 0, "warning": 1, "info": 2}
        filtered.sort(key=lambda l: (severity_rank.get(l.severity, 9), -l.times_applied, l.created_at))
        return filtered[:limit]

    def mark_applied(self, lesson_ids: list[str]) -> None:
        if not lesson_ids:
            return
        lessons = self.load_all()
        id_set = set(lesson_ids)
        changed = False
        for lesson in lessons:
            if lesson.lesson_id in id_set:
                lesson.times_applied += 1
                changed = True
        if changed:
            self._save(lessons)


def create_lesson(
    stage: LessonStage,
    mistake: str,
    rule_to_follow: str,
    severity: str = "warning",
    tags: list[str] | None = None,
    source_run_id: str = "manual",
) -> Lesson:
    return Lesson(
        lesson_id=f"les-{uuid.uuid4().hex[:8]}",
        created_at=utc_now_iso(),
        stage=stage,
        severity=severity if severity in {"info", "warning", "error"} else "warning",
        mistake=mistake.strip(),
        rule_to_follow=rule_to_follow.strip(),
        tags=tags or [],
        source_run_id=source_run_id,
    )


def ingest_qa_failures(
    qa_report: QAReport,
    run_id: str,
    store: LessonStore,
) -> list[Lesson]:
    """Convert failed QA checks into persistent episodic lessons."""
    added: list[Lesson] = []
    category_to_stage: dict[str, LessonStage] = {
        "technical": "edit",
        "copyright": "edit",
        "editorial": "script",
    }
    for check in qa_report.checks:
        if check.passed:
            continue
        stage = category_to_stage.get(check.category, "qa")
        fix_hint = (
            f"Kiểm tra và khắc phục lỗi '{check.name}': {check.details}"
        )
        lesson = create_lesson(
            stage=stage,
            mistake=f"[QA:{check.name}] {check.details}",
            rule_to_follow=fix_hint,
            severity="error" if check.severity == "error" else "warning",
            tags=[check.category, check.name, "qa-auto"],
            source_run_id=run_id,
        )
        saved, created = store.add_lesson(lesson)
        if created:
            added.append(saved)
    return added


def _save_feedback_entry(feedback: FeedbackEntry, feedback_path: Path) -> None:
    feedback_path.parent.mkdir(parents=True, exist_ok=True)
    history: list[dict[str, Any]] = []
    if feedback_path.exists():
        history = json.loads(feedback_path.read_text(encoding="utf-8") or "[]")
    history.append(feedback.model_dump())
    feedback_path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def record_human_or_youtube_feedback(
    feedback: FeedbackEntry,
    settings: AppSettings | None = None,
    use_ai: bool = False,
) -> list[Lesson]:
    """Record user/YouTube feedback and distill new lessons into memory."""
    cfg = settings or AppSettings()
    _save_feedback_entry(feedback, cfg.feedback_path)
    store = LessonStore(cfg.lessons_path, use_mem0=cfg.use_mem0)

    new_lessons: list[Lesson] = []
    if feedback.copyright_claim:
        claim_lesson = create_lesson(
            stage="edit",
            mistake=f"Video run '{feedback.run_id}' bị cảnh báo bản quyền / Content ID.",
            rule_to_follow="Giảm max_continuous_clip_seconds xuống <= 3.0s, tăng nhẹ zoom_factor lên 1.08 và đảm bảo tắt âm gốc 100%.",
            severity="error",
            tags=["copyright-claim", "youtube"],
            source_run_id=feedback.run_id,
        )
        saved, created = store.add_lesson(claim_lesson)
        if created:
            new_lessons.append(saved)

    if feedback.retention_pct is not None and feedback.retention_pct < 35.0:
        ret_lesson = create_lesson(
            stage="script",
            mistake=f"Tỷ lệ giữ chân người xem thấp ({feedback.retention_pct:.1f}%) ở run '{feedback.run_id}'.",
            rule_to_follow="Rút ngắn câu dẫn ở phần hook dưới 20 giây, mở bằng tình huống cao trào nhất và đẩy nhịp cắt cảnh nhanh hơn ở 60 giây đầu.",
            severity="warning",
            tags=["retention", "hook", "youtube"],
            source_run_id=feedback.run_id,
        )
        saved, created = store.add_lesson(ret_lesson)
        if created:
            new_lessons.append(saved)

    # Try Gemini distillation if API key is available and issues/notes are provided
    if use_ai and cfg.gemini_api_key.strip() and (feedback.issues or feedback.notes):
        try:
            from reviews_phim.llm.gemini_client import GeminiClient

            client = GeminiClient(
                api_key=cfg.gemini_api_key,
                default_model=cfg.gemini_critic_model,
            )
            prompt = (
                "Bạn là chuyên gia tối ưu kênh YouTube Review Phim.\n"
                "Hãy rút ra 1-3 bài học cụ thể (mistake + rule_to_follow bằng tiếng Việt) "
                "từ phản hồi sản xuất sau đây để pipeline AI lần sau không lặp lại sai sót.\n"
                f"Feedback JSON:\n{feedback.model_dump_json(indent=2)}\n"
                "Trả về đúng JSON schema."
            )
            distilled = client.generate_structured(prompt, DistilledLessonPayload)
            for item in distilled.lessons:
                item.lesson_id = f"les-{uuid.uuid4().hex[:8]}"
                item.source_run_id = feedback.run_id
                saved, created = store.add_lesson(item)
                if created:
                    new_lessons.append(saved)
            return new_lessons
        except Exception:
            pass

    # Deterministic fallback if offline or Gemini unavailable
    for issue in feedback.issues:
        stage: LessonStage = "youtube" if feedback.source == "youtube_analytics" else "script"
        fallback = create_lesson(
            stage=stage,
            mistake=issue,
            rule_to_follow=f"Khắc phục triệt để vấn đề đã ghi nhận: {issue}",
            severity="warning",
            tags=[feedback.source, "feedback"],
            source_run_id=feedback.run_id,
        )
        saved, created = store.add_lesson(fallback)
        if created:
            new_lessons.append(saved)

    return new_lessons


def _next_prompt_version_path(prompt_dir: Path) -> tuple[str, Path]:
    prompt_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(prompt_dir.glob("v*.json"))
    next_num = 1
    for p in existing:
        stem = p.stem.lstrip("v")
        if stem.isdigit():
            next_num = max(next_num, int(stem) + 1)
    ver = f"v{next_num}"
    return ver, prompt_dir / f"{ver}.json"


def optimize_prompts_with_dspy(settings: AppSettings | None = None) -> Path:
    """Compile/update prompt guidelines using DSPy (or rule synthesis when offline)."""
    import dspy

    cfg = settings or AppSettings()
    store = LessonStore(cfg.lessons_path, use_mem0=cfg.use_mem0)
    lessons = store.load_all()
    feedback_list: list[FeedbackEntry] = []
    if cfg.feedback_path.exists():
        raw_fb = json.loads(cfg.feedback_path.read_text(encoding="utf-8") or "[]")
        feedback_list = [FeedbackEntry.model_validate(item) for item in raw_fb]

    class MovieReviewScriptSignature(dspy.Signature):
        """Generate a high-retention, Fair-Use compliant Vietnamese movie review outline."""

        movie_plot: str = dspy.InputField(desc="Structured plot and scene summary")
        learned_rules: str = dspy.InputField(desc="Active rules distilled from past mistakes")
        review_strategy: str = dspy.OutputField(desc="Optimized hook and commentary strategy")

    class ReviewPromptModule(dspy.Module):
        def __init__(self) -> None:
            super().__init__()
            self.planner = dspy.ChainOfThought(MovieReviewScriptSignature)

        def forward(self, movie_plot: str, learned_rules: str) -> Any:
            return self.planner(movie_plot=movie_plot, learned_rules=learned_rules)

    version_name, out_path = _next_prompt_version_path(cfg.prompt_versions_dir)
    compiled_demos: list[dict[str, str]] = []
    mode = "rule_distillation"

    # Attempt real DSPy BootstrapFewShot optimization when API key & >= 2 high-rated feedback entries exist
    high_rated = [fb for fb in feedback_list if fb.rating_1_10 >= 7.5 and not fb.copyright_claim]
    if cfg.gemini_api_key.strip() and len(high_rated) >= 2:
        try:
            lm = dspy.LM(
                f"gemini/{cfg.gemini_writer_model}",
                api_key=cfg.gemini_api_key,
            )
            dspy.configure(lm=lm)
            trainset = [
                dspy.Example(
                    movie_plot=f"Run {fb.run_id}: {fb.notes or 'Phim chính kịch/hành động có nút thắt tâm lý.'}",
                    learned_rules="\n".join(l.rule_to_follow for l in lessons[:6]),
                    review_strategy=f"Hook mạnh 25s đầu, giữ tỷ lệ phân tích Fair Use cao. Điểm đạt: {fb.rating_1_10}/10.",
                ).with_inputs("movie_plot", "learned_rules")
                for fb in high_rated[:6]
            ]

            def metric(example: Any, pred: Any, trace: Any = None) -> float:
                text = getattr(pred, "review_strategy", "") or ""
                return 1.0 if len(text) > 40 else 0.0

            optimizer = dspy.BootstrapFewShot(metric=metric, max_bootstrapped_demos=2)
            compiled = optimizer.compile(ReviewPromptModule(), trainset=trainset)
            for demo in getattr(compiled.planner, "demos", []):
                compiled_demos.append(
                    {
                        "movie_plot": str(getattr(demo, "movie_plot", "")),
                        "review_strategy": str(getattr(demo, "review_strategy", "")),
                    }
                )
            mode = "dspy_bootstrap_fewshot"
        except Exception:
            mode = "rule_distillation_fallback"

    payload = {
        "version": version_name,
        "created_at": utc_now_iso(),
        "optimization_mode": mode,
        "total_lessons_incorporated": len(lessons),
        "total_feedback_entries": len(feedback_list),
        "active_rules": [
            {"id": l.lesson_id, "stage": l.stage, "severity": l.severity, "rule": l.rule_to_follow}
            for l in lessons
        ],
        "dspy_demos": compiled_demos,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path

