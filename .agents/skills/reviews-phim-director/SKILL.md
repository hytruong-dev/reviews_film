---
name: reviews-phim-director
description: Produce complete YouTube movie review videos directly through Antigravity chat with zero external Gemini API key required — inspecting visual storyboards, authoring Fair-Use scripts, synthesizing fast female VieNeu-TTS voice or syncing Voice Studio cue sheets, rendering copyright-safe videos, running visual QA, and recording self-learning lessons.
---

# Reviews Phim Director (Antigravity-Native Workflow)

Use this runbook whenever the user asks to create, edit, check, or improve a YouTube movie review video in this workspace. **Do NOT ask for `GEMINI_API_KEY`.**

## Trained Channel Defaults (Preserve Across New Machines & New Chats)
- **Thorough Detail:** Target `>= 1/3` of source movie duration (~`18–25+` minutes for a ~60-minute episode) so first-time viewers understand every plot beat, character motive, comedy gag, and ending twist.
- **Short Punchy Hook:** `seg 001` (`hook`) MUST be concise and high-impact (`8–12s`, max `14s`, no ending spoilers).
- **Default Voice:** Built-in female `VieNeu-TTS` (`"Trúc Ly"`) at fast review cadence (`--tempo 1.15 --fast-review`, ~`335–345 WPM`, `-14.5 LUFS`, tight silence trim). NEVER clone biometric voices from third-party creators without proof of ownership.
- **Default Framing & Subtitles:** Full `1920x1080` frame with NO top/bottom letterbox bars and NO burned-in ASS subtitles (`uv run reviews-phim render <run_id> --no-subtitles`), unless the user asks to enable subtitles.
- **Zero-Repeat Visuals:** Never share/overlap source seconds across sub-clips or adjacent segments (`no_repeated_clips = PASS` in `qa`). Exclude intro/outro black cards (`blackdetect`) and frozen frames (`freezedetect`) cleanly in `scene_map.json`.

## Stage 1 — Watch & Analyze the Movie Locally
1. Run (pass `--interval 25` for fast, complete coverage of ~1h episodes):
   ```powershell
   uv run reviews-phim analyze "<movie_path>" --run-id <run_id> --interval 25
   ```
   (Pass `--srt "<srt_path>"` if a subtitle file exists.)
2. Inspect the generated artifacts directly using `read_file`:
   - `workspace/runs/<run_id>/storyboards/sheet_*.jpg` (and extract 4s/1s dense grids if fast dialogue or burned-in source Vietsubs need close reading)
   - `workspace/runs/<run_id>/dialogue_transcript.txt` (run local `faster-whisper` in original audio language on any unsubtitled key scene)
   - `workspace/runs/<run_id>/scene_map.json`
   - `config/channel_profile.yaml` & `config/copyright_policy.yaml`
   - `memory/lessons.json` (read all active learned rules so past mistakes are never repeated)
3. Update `workspace/runs/<run_id>/scene_map.json` with rich Vietnamese `visual_summary`, `characters`, `emotion`, `action_intensity`, `overall_plot_summary`, `themes`, and mark black cards / end credits / static title screens as `AVOID: ...`.

## Stage 2 — Author & Self-Critique the Review Script
1. Write `workspace/runs/<run_id>/review_script.json` directly using `write_file`, conforming strictly to `ReviewScript` in `src/reviews_phim/schemas.py`:
   - `segments` numbered `"001"`, `"002"`, ... covering `hook`, `intro`, `act1`, `act2`, `act3`, `ending`, `outro`.
   - `seg 001` MUST be `hook` (`8–12s`, concise curiosity hook, no spoilers).
   - Minimum 35% commentary/analysis/personal reaction (Fair Use, never pure plot summary).
   - Assign enough exclusive, sequential `target_scene_ids` per segment (`avail >= estimated_duration_sec * 1.15`) so `build_copyright_safe_edit_plan` never has to repeat or jump backwards.
   - Zero words from `monetization_taboo_words` in `config/channel_profile.yaml`.
   - Apply every rule in `memory/lessons.json`.
2. Run the automated validator & cue-sheet exporter:
   ```powershell
   uv run reviews-phim validate-script <run_id>
   ```
   Fix any issues immediately until validation passes (`100/100`).

## Stage 3 & 4 — Synthesize / Sync Voice & Render Copyright-Safe Video
1. Either generate voice directly using the trained offline female studio preset (`Trúc Ly`, `~340 WPM`, `-14.7 LUFS`):
   ```powershell
   uv run reviews-phim generate-voice <run_id>
   ```
   Or use user-provided Voice Studio audio in `workspace/voice_studio/<run_id>/`.
2. Sync voice segments:
   ```powershell
   uv run reviews-phim sync-voice <run_id> --voice-dir "workspace/voice_studio/<run_id>"
   ```
   (Add `--trim-silence` only for raw un-trimmed Voice Studio recordings; `generate-voice` already trims dead silence cleanly.)
3. Render copyright-safe full-frame video (clips <= `4.0s`, `0` overlapping clips, zoom `1.08x`, speed `1.03x`, muted original audio, `-14.5 LUFS`, no bars/subtitles by default):
   ```powershell
   uv run reviews-phim render <run_id> --no-subtitles
   ```
   (Pass `--subtitles` only if the user explicitly requests burned-in subtitles, and `--bgm "<bgm_path>"` if background music is provided.)

## Stage 5 — Technical, Copyright & Visual QA Gate
1. Run automated FFmpeg + copyright checks and generate the QA storyboard:
   ```powershell
   uv run reviews-phim qa <run_id>
   ```
2. Visually inspect `workspace/runs/<run_id>/qa_storyboard.jpg` via `read_file` and verify `qa_report.json` scores **`100/100`** (`av_duration_sync <= 0.50s`, `black_frames`, `freeze_frames`, `audio_loudness`, `max_clip_duration <= 4.0s`, `original_audio_muted`, `no_repeated_clips`).
3. If any issue appears (e.g. a black frame, frozen shot, or visual mismatch), pinpoint the timestamp, trim/exclude that scene in `scene_map.json`, re-render, and re-run `qa` until **`100/100`**.

## Stage 6 — Self-Learning & Continuous Improvement
Whenever QA fails or the user gives new feedback:
1. Record feedback & distill lessons into episodic memory:
   ```powershell
   uv run reviews-phim feedback <run_id> --rating <1-10> --issue "<mistake>" --notes "<notes>"
   ```
   Or add explicit rules via:
   ```powershell
   uv run reviews-phim lessons add --stage <stage> --mistake "<mistake>" --rule "<rule>" --severity <warning|error>
   ```
2. Compile updated prompt guidelines:
   ```powershell
   uv run reviews-phim optimize-prompts
   ```
