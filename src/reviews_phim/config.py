"""Configuration loading for the reviewsPhim pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_project_root() -> Path:
    """Resolve the repository root directory."""
    cwd = Path.cwd()
    if (cwd / "pyproject.toml").exists():
        return cwd
    return Path(__file__).resolve().parents[2]


class ChannelNarrativeSection(BaseModel):
    section: str
    goal: str


class ChannelProfile(BaseModel):
    channel_name: str = "Góc Review Phim"
    language: str = "vi"
    persona: str = "Người kể chuyện điện ảnh thông minh, hài hước vừa phải."
    target_review_minutes_min: int = 8
    target_review_minutes_max: int = 12
    hook_duration_seconds_min: int = 20
    hook_duration_seconds_max: int = 30
    words_per_minute_vi: int = 165
    narrative_structure: list[ChannelNarrativeSection] = Field(default_factory=list)
    monetization_taboo_words: list[str] = Field(default_factory=list)
    style_rules: list[str] = Field(default_factory=list)


class CopyrightPolicy(BaseModel):
    max_continuous_clip_seconds: float = 4.0
    min_clip_seconds: float = 1.5
    zoom_factor: float = 1.06
    speed_factor: float = 1.03
    original_audio_volume: float = 0.0
    bgm_volume: float = 0.12
    target_lufs: float = -14.0
    target_width: int = 1920
    target_height: int = 1080
    target_fps: int = 30
    allow_horizontal_flip: bool = False
    qa_max_av_delta_seconds: float = 0.5
    qa_max_black_frame_seconds: float = 0.5
    qa_max_freeze_seconds: float = 1.5
    qa_min_lufs: float = -18.0
    qa_max_lufs: float = -11.0


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_vision_model: str = "gemini-4-hydrogen"
    gemini_writer_model: str = "gemini-4-argon"
    gemini_critic_model: str = "gemini-4-hydrogen"
    whisper_model_size: str = "base"
    whisper_compute_type: str = "int8"
    use_mem0: bool = False

    project_root: Path = Field(default_factory=find_project_root)

    @property
    def workspace_dir(self) -> Path:
        return self.project_root / "workspace"

    @property
    def runs_dir(self) -> Path:
        return self.workspace_dir / "runs"

    @property
    def memory_dir(self) -> Path:
        return self.project_root / "memory"

    @property
    def lessons_path(self) -> Path:
        return self.memory_dir / "lessons.json"

    @property
    def feedback_path(self) -> Path:
        return self.memory_dir / "feedback_history.json"

    @property
    def prompt_versions_dir(self) -> Path:
        return self.memory_dir / "prompt_versions"

    @property
    def channel_profile_path(self) -> Path:
        return self.project_root / "config" / "channel_profile.yaml"

    @property
    def copyright_policy_path(self) -> Path:
        return self.project_root / "config" / "copyright_policy.yaml"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data if isinstance(data, dict) else {}


def load_channel_profile(settings: AppSettings | None = None) -> ChannelProfile:
    cfg = settings or AppSettings()
    return ChannelProfile.model_validate(_load_yaml(cfg.channel_profile_path))


def load_copyright_policy(settings: AppSettings | None = None) -> CopyrightPolicy:
    cfg = settings or AppSettings()
    return CopyrightPolicy.model_validate(_load_yaml(cfg.copyright_policy_path))

