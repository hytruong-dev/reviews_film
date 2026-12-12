"""Pydantic schemas shared across all stages of the reviewsPhim pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SceneItem(BaseModel):
    scene_id: str
    start_sec: float
    end_sec: float
    duration_sec: float
    keyframe_path: str = ""
    visual_summary: str = ""
    characters: list[str] = Field(default_factory=list)
    emotion: str = "neutral"
    action_intensity: Literal["low", "medium", "high"] = "medium"
    dialogue_excerpt: str = ""
    copyright_risk_note: str = ""


class SceneMap(BaseModel):
    movie_title: str
    movie_path: str
    duration_sec: float
    fps: float
    width: int
    height: int
    scenes: list[SceneItem] = Field(default_factory=list)
    overall_plot_summary: str = ""
    themes: list[str] = Field(default_factory=list)
    storyboard_paths: list[str] = Field(default_factory=list)
    transcript_path: str = ""


SectionType = Literal["hook", "intro", "act1", "act2", "act3", "ending", "outro"]


class VisualCue(BaseModel):
    """Exact beat-level audio-to-source alignment inside a narration segment."""

    start_offset_sec: float = Field(ge=0.0)
    end_offset_sec: float = Field(gt=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(gt=0.0)
    note: str = ""


class ScriptSegment(BaseModel):
    segment_id: str
    section: SectionType
    narration_text: str
    estimated_duration_sec: float
    target_scene_ids: list[str] = Field(default_factory=list)
    visual_cues: list[VisualCue] = Field(default_factory=list)
    visual_notes: str = ""
    emotion_tone: str = "engaging"
    voice_file: str | None = None
    actual_audio_duration_sec: float | None = None


class CritiqueNote(BaseModel):
    iteration: int
    passed: bool
    score: int = 0
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ReviewScript(BaseModel):
    movie_title: str
    video_title_options: list[str] = Field(default_factory=list)
    thumbnail_ideas: list[str] = Field(default_factory=list)
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    segments: list[ScriptSegment] = Field(default_factory=list)
    critique_history: list[CritiqueNote] = Field(default_factory=list)
    prompt_version: str = "v1"


class EditClip(BaseModel):
    clip_index: int
    segment_id: str
    source_start_sec: float
    source_end_sec: float
    target_duration_sec: float
    zoom_factor: float = 1.06
    speed_factor: float = 1.03
    subtitle_text: str = ""


class EditPlan(BaseModel):
    movie_path: str
    voice_mode: Literal["per_segment", "single_file"] = "per_segment"
    clips: list[EditClip] = Field(default_factory=list)
    bgm_path: str | None = None
    output_path: str


class QACheckItem(BaseModel):
    name: str
    category: Literal["technical", "copyright", "editorial"]
    passed: bool
    severity: Literal["info", "warning", "error"] = "info"
    details: str
    timestamp_sec: float | None = None


class QAReport(BaseModel):
    video_path: str
    passed: bool
    score_0_100: int
    checks: list[QACheckItem] = Field(default_factory=list)
    ai_visual_sync_feedback: str = ""
    recommended_fixes: list[str] = Field(default_factory=list)
    qa_storyboard_path: str = ""
    qa_audit_sheet_paths: list[str] = Field(default_factory=list)


LessonStage = Literal["analyze", "script", "edit", "qa", "youtube"]
LessonSeverity = Literal["info", "warning", "error"]


class Lesson(BaseModel):
    lesson_id: str
    created_at: str = Field(default_factory=utc_now_iso)
    stage: LessonStage
    severity: LessonSeverity = "warning"
    mistake: str
    rule_to_follow: str
    tags: list[str] = Field(default_factory=list)
    source_run_id: str = "manual"
    times_applied: int = 0


class FeedbackEntry(BaseModel):
    run_id: str
    created_at: str = Field(default_factory=utc_now_iso)
    source: Literal["qa_auto", "human_review", "youtube_analytics"] = "human_review"
    rating_1_10: float = 7.0
    retention_pct: float | None = None
    ctr_pct: float | None = None
    copyright_claim: bool = False
    issues: list[str] = Field(default_factory=list)
    notes: str = ""

