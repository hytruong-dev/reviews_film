"""Google GenAI (google-genai >= 3.2.0) wrapper using the Interactions & Files APIs."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, TypeVar

from google import genai
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class GeminiClient:
    """Wrapper over google-genai Interactions API with structured outputs and video uploads."""

    def __init__(self, api_key: str | None = None, default_model: str = "gemini-4-hydrogen") -> None:
        resolved_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
        if not resolved_key:
            raise RuntimeError(
                "GEMINI_API_KEY is missing. Set it in .env or pass --offline for offline mode."
            )
        self.client = genai.Client(api_key=resolved_key)
        self.default_model = default_model

    def generate_text(self, prompt: str, model: str | None = None) -> str:
        interaction = self.client.interactions.create(
            model=model or self.default_model,
            input=prompt,
            store=False,
        )
        return (interaction.output_text or "").strip()

    def generate_structured(
        self,
        prompt: str | list[dict[str, Any]],
        schema_cls: type[T],
        model: str | None = None,
    ) -> T:
        interaction = self.client.interactions.create(
            model=model or self.default_model,
            input=prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            store=False,
        )
        raw = (interaction.output_text or "").strip()
        return schema_cls.model_validate_json(raw)

    def analyze_video_structured(
        self,
        video_path: Path,
        prompt: str,
        schema_cls: type[T],
        model: str | None = None,
        poll_interval_sec: float = 3.0,
        timeout_sec: float = 300.0,
    ) -> T:
        uploaded = self.client.files.upload(file=str(video_path))
        try:
            deadline = time.monotonic() + timeout_sec
            while not uploaded.state or uploaded.state.name != "ACTIVE":
                if uploaded.state and uploaded.state.name == "FAILED":
                    raise RuntimeError(f"Gemini Files API failed processing {video_path.name}")
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Timed out waiting for Gemini to process {video_path.name}")
                time.sleep(poll_interval_sec)
                uploaded = self.client.files.get(name=uploaded.name)

            payload = [
                {
                    "type": "video",
                    "uri": uploaded.uri,
                    "mime_type": uploaded.mime_type or "video/mp4",
                },
                {"type": "text", "text": prompt},
            ]
            return self.generate_structured(payload, schema_cls=schema_cls, model=model)
        finally:
            try:
                self.client.files.delete(name=uploaded.name)
            except Exception:
                pass

