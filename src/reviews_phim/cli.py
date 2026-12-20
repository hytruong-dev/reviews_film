"""Typer CLI entrypoint for the reviewsPhim pipeline."""

from __future__ import annotations

import importlib.util
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from reviews_phim.config import AppSettings
from reviews_phim.schemas import FeedbackEntry
from reviews_phim.stages.s1_analyze import analyze_movie
from reviews_phim.stages.s2_script import validate_and_export_script, write_review_script
from reviews_phim.stages.s3_voice_sync import generate_tts_for_script, sync_voice
from reviews_phim.stages.s4_edit import render_review_video
from reviews_phim.stages.s4b_brand import BrandConfig, brand_video
from reviews_phim.stages.s5_qa import run_qa
from reviews_phim.stages.s6_learn import (
    LessonStore,
    create_lesson,
    optimize_prompts_with_dspy,
    record_human_or_youtube_feedback,
)

app = typer.Typer(
    name="reviews-phim",
    help="AI Movie Review YouTube production pipeline with reflection, Voice Studio sync, QA, and self-learning.",
    no_args_is_help=True,
)
lessons_app = typer.Typer(help="Manage episodic self-learning lessons.")
app.add_typer(lessons_app, name="lessons")

console = Console()


def _resolve_run_dir(run_id: str, settings: AppSettings) -> Path:
    return settings.runs_dir / run_id


@app.command()
def doctor() -> None:
    """Check installed GitHub repo packages, FFmpeg binaries, and API configuration."""
    settings = AppSettings()
    table = Table(title="reviewsPhim Environment & Dependency Doctor")
    table.add_column("Component", style="cyan")
    table.add_column("Role / GitHub Repo", style="white")
    table.add_column("Status", style="bold")

    modules = [
        ("scenedetect", "Stage 1: Breakthrough/PySceneDetect"),
        ("faster_whisper", "Stage 1 & 3: SYSTRAN/faster-whisper"),
        ("google.genai", "Stage 1, 2, 5, 6: googleapis/python-genai"),
        ("langgraph", "Stage 2: langchain-ai/langgraph"),
        ("moviepy", "Stage 3/4: Zulko/moviepy"),
        ("vieneu", "Stage 3: pnnbao97/VieNeu-TTS (48kHz CPU TTS)"),
        ("dspy", "Stage 6: stanfordnlp/dspy"),
        ("mem0", "Stage 6 (Optional): mem0ai/mem0"),
    ]
    for mod_name, role in modules:
        found = importlib.util.find_spec(mod_name) is not None
        status = "[green]OK[/green]" if found else "[yellow]MISSING[/yellow]"
        table.add_row(mod_name, role, status)

    for binary, role in (
        ("ffmpeg", "Stage 1, 3, 4, 5: FFmpeg Engine"),
        ("ffprobe", "Stage 1, 3, 4, 5: FFprobe Inspector"),
        ("auto-editor", "Stage 3: WyattBlue/auto-editor"),
        ("scenedetect", "Stage 1: PySceneDetect CLI"),
    ):
        path = shutil.which(binary)
        status = f"[green]OK[/green] ({Path(path).name})" if path else "[red]MISSING[/red]"
        table.add_row(binary, role, status)

    key_status = (
        "[green]CONFIGURED (Optional)[/green]"
        if settings.gemini_api_key.strip()
        else "[green]OPTIONAL (Not needed when chatting with Antigravity)[/green]"
    )
    table.add_row("GEMINI_API_KEY", ".env configuration", key_status)
    table.add_row(
        "Execution Mode",
        "AI Director Workflow",
        "[green]ANTIGRAVITY-NATIVE (Ready — no Gemini API key needed)[/green]",
    )
    console.print(table)


@app.command()
def analyze(
    movie_path: Path = typer.Argument(..., exists=True, help="Path to the input movie file."),
    run_id: str = typer.Option(
        default_factory=lambda: datetime.now().strftime("run_%Y%m%d_%H%M%S"),
        help="Run identifier under workspace/runs/.",
    ),
    title: Optional[str] = typer.Option(None, help="Optional movie title override."),
    srt: Optional[Path] = typer.Option(None, help="Optional .srt subtitle file."),
    skip_asr: bool = typer.Option(False, help="Skip local faster-whisper transcription."),
    offline: bool = typer.Option(False, help="Run locally without external API calls (default behavior)."),
    use_gemini_api: bool = typer.Option(False, help="Opt-in to call Gemini API directly via GEMINI_API_KEY."),
    threshold: float = typer.Option(27.0, help="PySceneDetect ContentDetector threshold."),
    interval: Optional[float] = typer.Option(
        None,
        help="Fast FFmpeg interval sampling in seconds (recommended 25-30s for 1-hour episodes).",
    ),
) -> None:
    """Stage 1: Detect scenes, extract keyframes/storyboards & dialogue transcript."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    scene_map = analyze_movie(
        movie_path=movie_path,
        run_dir=run_dir,
        movie_title=title,
        srt_path=srt,
        skip_asr=skip_asr,
        offline=offline,
        use_gemini_api=use_gemini_api,
        scene_threshold=threshold,
        interval_sec=interval,
        settings=settings,
    )
    console.print(
        f"[green]Stage 1 complete[/green] | run_id=[bold]{run_id}[/bold] | "
        f"scenes={len(scene_map.scenes)}\n"
        f"  scene_map:  {run_dir / 'scene_map.json'}\n"
        f"  storyboard: {', '.join(scene_map.storyboard_paths) or '(none)'}\n"
        f"  transcript: {scene_map.transcript_path or '(none)'}"
    )


@app.command("write-script")
def write_script_cmd(
    run_id: str = typer.Argument(..., help="Run ID from Stage 1."),
    max_iters: int = typer.Option(2, help="Max LangGraph reflection critique iterations."),
    offline: bool = typer.Option(False, help="Generate template script locally without Gemini API."),
    use_gemini_api: bool = typer.Option(False, help="Opt-in to call Gemini API directly via GEMINI_API_KEY."),
) -> None:
    """Stage 2: Write movie review script (or template) & Voice Studio cue sheet."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    script = write_review_script(
        run_dir=run_dir,
        max_iterations=max_iters,
        offline=offline,
        use_gemini_api=use_gemini_api,
        settings=settings,
    )
    console.print(
        f"[green]Stage 2 complete[/green] | segments={len(script.segments)} | "
        f"cue sheet: {run_dir / 'voice_studio_cue_sheet.txt'}"
    )


@app.command("validate-script")
def validate_script_cmd(
    run_id: str = typer.Argument(..., help="Run ID containing review_script.json."),
) -> None:
    """Stage 2 (Antigravity-native): Validate review_script.json and export Voice Studio cue sheets."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    script, decision = validate_and_export_script(run_dir=run_dir, settings=settings)

    if not decision.passed:
        console.print(f"[red]Script validation FAILED[/red] | score={decision.score}/100")
        for issue in decision.issues:
            console.print(f"  [red]- {issue}[/red]")
        for sug in decision.suggestions:
            console.print(f"  [yellow]* {sug}[/yellow]")
        raise typer.Exit(code=1)

    console.print(
        f"[green]Script validation PASSED[/green] | score={decision.score}/100 | "
        f"segments={len(script.segments)} | cue sheet: {run_dir / 'voice_studio_cue_sheet.txt'}"
    )


@app.command("generate-voice")
def generate_voice_cmd(
    run_id: str = typer.Argument(..., help="Run ID from Stage 2."),
    provider: str = typer.Option("vieneu", help="TTS provider: vieneu (studio offline CPU), gtts, or edge."),
    voice: str = typer.Option("Ngọc Huyền", help="Preset voice name (VieNeu-TTS) or voice ID (edge)."),
    tempo: float = typer.Option(1.15, help="Audio speed factor (1.15 = fast review pace ~335-345 WPM)."),
    fast_review: bool = typer.Option(True, "--fast-review/--no-fast-review", help="Trim dead air + apply steady -14.7 LUFS vocal dynamics."),
    ref_audio: Optional[Path] = typer.Option(None, help="Optional 3-8s reference audio for consented voice cloning."),
    rate: str = typer.Option("+8%", help="Edge speech rate adjustment (when --provider edge)."),
    out_dir: Optional[Path] = typer.Option(None, help="Output folder for 001.wav..NNN.wav."),
) -> None:
    """Stage 3 helper: Generate Vietnamese TTS narration locally (defaults to VieNeu-TTS female studio voice)."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    target_dir = out_dir or (settings.workspace_dir / "voice_studio" / run_id)
    out_path = generate_tts_for_script(
        run_dir=run_dir,
        out_voice_dir=target_dir,
        voice=voice,
        rate=rate,
        provider=provider,
        tempo=tempo,
        fast_review=fast_review,
        ref_audio=ref_audio,
    )
    console.print(f"[green]Voice generation complete[/green] | saved to {out_path}")


@app.command("sync-voice")
def sync_voice_cmd(
    run_id: str = typer.Argument(..., help="Run ID from Stage 2."),
    voice_dir: Optional[Path] = typer.Option(None, help="Folder containing 001.wav, 002.wav... from Voice Studio."),
    voice_file: Optional[Path] = typer.Option(None, help="Single continuous voice file from Voice Studio."),
    trim_silence: bool = typer.Option(False, help="Trim silence via auto-editor before measuring."),
) -> None:
    """Stage 3: Sync Voice Studio audio files with review_script.json."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    script = sync_voice(
        run_dir=run_dir,
        voice_dir=voice_dir,
        voice_file=voice_file,
        trim_silence=trim_silence,
        settings=settings,
    )
    total_dur = sum(s.actual_audio_duration_sec or 0.0 for s in script.segments)
    console.print(
        f"[green]Stage 3 complete[/green] | synced={len(script.segments)} segments | "
        f"total audio={total_dur:.2f}s"
    )


@app.command()
def render(
    run_id: str = typer.Argument(..., help="Run ID from Stage 3."),
    bgm: Optional[Path] = typer.Option(None, help="Optional royalty-free background music track."),
    subtitles: bool = typer.Option(True, "--subtitles/--no-subtitles", help="Burn Vietnamese subtitles."),
) -> None:
    """Stage 4: Cut copyright-safe clips, mix audio (-14 LUFS), and render final_review.mp4."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    plan = render_review_video(
        run_dir=run_dir,
        bgm_path=bgm,
        burn_subtitles=subtitles,
        settings=settings,
    )
    console.print(
        f"[green]Stage 4 complete[/green] | clips={len(plan.clips)} | output={plan.output_path}"
    )


@app.command()
def brand(
    source: str = typer.Argument(..., help="Run ID (uses final_review.mp4) or direct path to an input .mp4 file."),
    top_title: str = typer.Option(..., "--top-title", help="Bold Vietnamese headline shown on the top gold bar."),
    bottom_title: str = typer.Option(..., "--bottom-title", help="Movie title & episodes shown on the bottom gold bar."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output .mp4 path (defaults next to input)."),
    logo: Optional[Path] = typer.Option(None, "--logo", help="Custom square channel logo PNG (defaults to Trạm Cày Đêm logo)."),
    bar_height: int = typer.Option(72, "--bar-height", help="Height of top & bottom branded bars in px (72 = Video 1 proven default)."),
    hflip: bool = typer.Option(True, "--hflip/--no-hflip", help="Mirror video horizontally (proven on Video 1)."),
    tint: str = typer.Option("warm", "--tint", help="Color grade preset: warm (Video 1 proven), teal-amber, or none."),
    noise: int = typer.Option(6, "--noise", help="Subtle film grain strength (0 disables)."),
    crop_h: float = typer.Option(0.765, "--crop-h", help="Vertical crop ratio from top (0.765 cleanly strips bottom hardcoded Vietsub)."),
    preview: bool = typer.Option(False, "--preview", help="Generate a fast 4-frame 1920x1080 preview JPEG without full render."),
) -> None:
    """Stage 4b: Wrap video in Trạm Cày Đêm branded frame (gold title bars, logos, color grade, hflip, film grain)."""
    settings = AppSettings()
    src_path = Path(source)
    if src_path.exists() and src_path.is_file():
        in_video = src_path
    else:
        run_dir = _resolve_run_dir(source, settings)
        in_video = run_dir / "final_review.mp4"
    out_video = output or in_video.with_name(f"{in_video.stem}_branded.mp4")

    cfg = BrandConfig(
        top_title=top_title,
        bottom_title=bottom_title,
        logo_path=logo,
        bar_height=bar_height,
        hflip=hflip,
        color_tint=tint,
        noise_strength=noise,
        crop_h_ratio=crop_h,
    )
    res = brand_video(
        input_video=in_video,
        output_video=out_video,
        cfg=cfg,
        preview_only=preview,
        settings=settings,
    )
    mode = "Preview" if preview else "Branded video"
    console.print(f"[green]{mode} complete[/green] | output={res}")


@app.command()
def qa(
    run_id: str = typer.Argument(..., help="Run ID from Stage 4."),
    with_ai: bool = typer.Option(False, help="Enable Gemini multimodal QA over rendered video."),
    auto_learn: bool = typer.Option(True, "--auto-learn/--no-auto-learn", help="Save QA failures as lessons."),
) -> None:
    """Stage 5: Run automated technical, copyright, and AI editorial QA checks."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    report = run_qa(run_dir=run_dir, with_ai=with_ai, auto_learn=auto_learn, settings=settings)

    table = Table(title=f"QA Report ({run_id}) — Score: {report.score_0_100}/100")
    table.add_column("Check", style="cyan")
    table.add_column("Category")
    table.add_column("Result")
    table.add_column("Details")
    for item in report.checks:
        badge = "[green]PASS[/green]" if item.passed else f"[red]FAIL ({item.severity})[/red]"
        table.add_row(item.name, item.category, badge, item.details)
    console.print(table)
    if report.qa_storyboard_path:
        console.print(f"QA Storyboard: {report.qa_storyboard_path}")
    if not report.passed:
        raise typer.Exit(code=1)


@app.command()
def feedback(
    run_id: str = typer.Argument(..., help="Run ID to attach feedback to."),
    rating: float = typer.Option(7.0, help="Your quality rating from 1 to 10."),
    retention: Optional[float] = typer.Option(None, help="YouTube Audience Retention percentage (e.g. 42.5)."),
    ctr: Optional[float] = typer.Option(None, help="YouTube CTR percentage (e.g. 6.8)."),
    copyright_claim: bool = typer.Option(False, help="Flag if YouTube triggered a Content ID / copyright claim."),
    issue: list[str] = typer.Option([], "--issue", help="Specific mistake to learn from (repeatable)."),
    notes: str = typer.Option("", help="Additional review notes."),
    offline: bool = typer.Option(False, help="Skip Gemini distillation and store rules directly (default behavior)."),
    use_gemini_api: bool = typer.Option(False, help="Opt-in to distill lessons using GEMINI_API_KEY."),
) -> None:
    """Stage 6: Record human or YouTube Analytics feedback so the system learns and improves."""
    settings = AppSettings()
    entry = FeedbackEntry(
        run_id=run_id,
        source="youtube_analytics" if (retention is not None or ctr is not None) else "human_review",
        rating_1_10=rating,
        retention_pct=retention,
        ctr_pct=ctr,
        copyright_claim=copyright_claim,
        issues=issue,
        notes=notes,
    )
    learned = record_human_or_youtube_feedback(
        entry,
        settings=settings,
        use_ai=use_gemini_api and not offline,
    )
    console.print(
        f"[green]Feedback recorded[/green] | new lessons learned={len(learned)}"
    )


@lessons_app.command("list")
def lessons_list() -> None:
    """List all learned rules stored in episodic memory."""
    settings = AppSettings()
    store = LessonStore(settings.lessons_path, use_mem0=settings.use_mem0)
    lessons = store.load_all()
    table = Table(title=f"Episodic Memory Lessons ({len(lessons)})")
    table.add_column("ID", style="cyan")
    table.add_column("Stage")
    table.add_column("Severity")
    table.add_column("Rule to Follow")
    table.add_column("Applied")
    for l in lessons:
        table.add_row(l.lesson_id, l.stage, l.severity, l.rule_to_follow, str(l.times_applied))
    console.print(table)


@lessons_app.command("add")
def lessons_add(
    stage: str = typer.Option("script", help="Stage: analyze|script|edit|qa|youtube"),
    mistake: str = typer.Option(..., help="What went wrong."),
    rule: str = typer.Option(..., help="Rule to follow next time."),
    severity: str = typer.Option("warning", help="info|warning|error"),
) -> None:
    """Manually add a lesson to episodic memory."""
    settings = AppSettings()
    store = LessonStore(settings.lessons_path, use_mem0=settings.use_mem0)
    lesson = create_lesson(
        stage=stage,  # type: ignore[arg-type]
        mistake=mistake,
        rule_to_follow=rule,
        severity=severity,
    )
    saved, created = store.add_lesson(lesson)
    msg = "Added lesson" if created else "Duplicate lesson already exists"
    console.print(f"[green]{msg}[/green]: {saved.lesson_id}")


@app.command("optimize-prompts")
def optimize_prompts_cmd() -> None:
    """Stage 6: Compile a new prompt version in memory/prompt_versions/ using DSPy & feedback."""
    settings = AppSettings()
    out_path = optimize_prompts_with_dspy(settings=settings)
    console.print(f"[green]Prompt version saved[/green]: {out_path}")


@app.command("run-all")
def run_all_cmd(
    movie_path: Path = typer.Argument(..., exists=True, help="Path to movie file."),
    run_id: str = typer.Option(
        default_factory=lambda: datetime.now().strftime("run_%Y%m%d_%H%M%S"),
        help="Run ID under workspace/runs/.",
    ),
    voice_dir: Optional[Path] = typer.Option(None, help="Voice Studio per-segment audio folder."),
    voice_file: Optional[Path] = typer.Option(None, help="Single continuous Voice Studio audio file."),
    bgm: Optional[Path] = typer.Option(None, help="Optional background music track."),
    offline: bool = typer.Option(False, help="Run offline heuristic mode without Gemini API."),
    skip_asr: bool = typer.Option(False, help="Skip faster-whisper transcription."),
) -> None:
    """Run all stages end-to-end when Voice Studio audio is already prepared."""
    settings = AppSettings()
    run_dir = _resolve_run_dir(run_id, settings)
    analyze_movie(movie_path, run_dir, skip_asr=skip_asr, offline=offline, settings=settings)
    write_review_script(run_dir, offline=offline, settings=settings)
    if not voice_dir and not voice_file:
        console.print(
            f"[yellow]Paused after Stage 2.[/yellow] Feed {run_dir / 'voice_studio_cue_sheet.txt'} "
            "into your Voice Studio, then run 'sync-voice', 'render', and 'qa'."
        )
        return
    sync_voice(run_dir, voice_dir=voice_dir, voice_file=voice_file, settings=settings)
    render_review_video(run_dir, bgm_path=bgm, settings=settings)
    report = run_qa(run_dir, with_ai=not offline, settings=settings)
    console.print(
        f"[green]Pipeline finished[/green] | QA passed={report.passed} | score={report.score_0_100}/100 | "
        f"video={run_dir / 'final_review.mp4'}"
    )


if __name__ == "__main__":
    app()

