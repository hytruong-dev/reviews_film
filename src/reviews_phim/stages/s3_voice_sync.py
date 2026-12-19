"""Stage 3: Synchronize Voice Studio audio outputs with ReviewScript segments."""

from __future__ import annotations

import asyncio
import os
import shutil
import time
from pathlib import Path
from typing import Any

from reviews_phim.config import AppSettings
from reviews_phim.media_utils import probe_media, run_cmd
from reviews_phim.schemas import ReviewScript, ScriptSegment

SUPPORTED_AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac")


def _trim_silence_with_auto_editor(input_audio: Path, output_audio: Path) -> Path:
    """Trim dead silence using WyattBlue/auto-editor CLI."""
    output_audio.parent.mkdir(parents=True, exist_ok=True)
    run_cmd(
        [
            "auto-editor",
            str(input_audio),
            "--output",
            str(output_audio),
        ]
    )
    return output_audio if output_audio.exists() else input_audio


def _find_segment_audio(voice_dir: Path, segment_id: str) -> Path | None:
    for ext in SUPPORTED_AUDIO_EXTS:
        exact = voice_dir / f"{segment_id}{ext}"
        if exact.exists():
            return exact
    for candidate in sorted(voice_dir.iterdir()):
        if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_AUDIO_EXTS:
            if candidate.stem.startswith(f"{segment_id}_") or candidate.stem.startswith(f"{segment_id}-"):
                return candidate
    return None


def _slice_audio_segment(
    source_audio: Path,
    start_sec: float,
    end_sec: float,
    out_wav: Path,
) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    dur = max(0.2, end_sec - start_sec)
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-i",
            str(source_audio),
            "-t",
            f"{dur:.3f}",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(out_wav),
        ]
    )
    return out_wav


def _align_single_voice_file(
    voice_file: Path,
    segments: list[ScriptSegment],
    out_dir: Path,
    settings: AppSettings,
) -> None:
    """Align one continuous Voice Studio recording across script segments."""
    total_dur = probe_media(voice_file).duration_sec
    if total_dur <= 0:
        raise ValueError(f"Invalid audio duration for {voice_file}")

    # Try faster-whisper pause/word alignment; fall back to word-count proportional split
    split_points: list[tuple[float, float]] = []
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel(
            settings.whisper_model_size,
            device="cpu",
            compute_type=settings.whisper_compute_type,
        )
        whisper_segs, _ = model.transcribe(str(voice_file), word_timestamps=True)
        words = [
            (float(w.start), float(w.end))
            for seg in whisper_segs
            for w in (seg.words or [])
        ]
        if len(words) >= len(segments):
            total_script_words = max(1, sum(len(s.narration_text.split()) for s in segments))
            cursor_idx = 0
            prev_end = 0.0
            for idx, seg in enumerate(segments):
                if idx == len(segments) - 1:
                    split_points.append((prev_end, total_dur))
                    break
                frac = len(seg.narration_text.split()) / total_script_words
                step = max(1, round(frac * len(words)))
                target_idx = min(len(words) - 1, cursor_idx + step - 1)
                end_t = max(prev_end + 0.3, words[target_idx][1])
                split_points.append((prev_end, min(total_dur, end_t)))
                prev_end = split_points[-1][1]
                cursor_idx = min(len(words) - 1, target_idx + 1)
    except Exception:
        split_points = []

    if len(split_points) != len(segments):
        total_words = max(1, sum(max(1, len(s.narration_text.split())) for s in segments))
        cursor = 0.0
        split_points = []
        for idx, seg in enumerate(segments):
            if idx == len(segments) - 1:
                split_points.append((cursor, total_dur))
            else:
                share = max(1, len(seg.narration_text.split())) / total_words
                end_t = min(total_dur, cursor + total_dur * share)
                split_points.append((cursor, end_t))
                cursor = end_t

    for seg, (start_t, end_t) in zip(segments, split_points):
        seg_wav = out_dir / f"{seg.segment_id}.wav"
        _slice_audio_segment(voice_file, start_t, end_t, seg_wav)
        seg.voice_file = str(seg_wav.resolve())
        seg.actual_audio_duration_sec = round(probe_media(seg_wav).duration_sec, 3)


def sync_voice(
    run_dir: Path,
    voice_dir: Path | None = None,
    voice_file: Path | None = None,
    trim_silence: bool = False,
    settings: AppSettings | None = None,
) -> ReviewScript:
    """Attach Voice Studio recordings to review_script.json and write synced_script.json."""
    if not voice_dir and not voice_file:
        raise ValueError("Provide either --voice-dir (per-segment files) or --voice-file (single audio).")

    cfg = settings or AppSettings()
    script_path = run_dir / "review_script.json"
    if not script_path.exists():
        raise FileNotFoundError(f"Missing review_script.json in {run_dir}. Run 'write-script' first.")

    script = ReviewScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    out_voice_dir = run_dir / "voice_segments"
    out_voice_dir.mkdir(parents=True, exist_ok=True)

    if voice_dir is not None:
        if not voice_dir.exists():
            raise FileNotFoundError(f"Voice directory not found: {voice_dir}")
        for seg in script.segments:
            src = _find_segment_audio(voice_dir, seg.segment_id)
            if src is None:
                raise FileNotFoundError(
                    f"Missing Voice Studio file for segment '{seg.segment_id}' in {voice_dir} "
                    f"(expected e.g. {seg.segment_id}.wav)."
                )
            dest = out_voice_dir / f"{seg.segment_id}{src.suffix.lower()}"
            if trim_silence:
                try:
                    _trim_silence_with_auto_editor(src, dest)
                except Exception:
                    shutil.copy2(src, dest)
            else:
                shutil.copy2(src, dest)
            seg.voice_file = str(dest.resolve())
            seg.actual_audio_duration_sec = round(probe_media(dest).duration_sec, 3)
    else:
        assert voice_file is not None
        if not voice_file.exists():
            raise FileNotFoundError(f"Voice file not found: {voice_file}")
        source_file = voice_file
        if trim_silence:
            trimmed = run_dir / "tmp" / f"trimmed_{voice_file.name}"
            try:
                source_file = _trim_silence_with_auto_editor(voice_file, trimmed)
            except Exception:
                source_file = voice_file
        _align_single_voice_file(source_file, script.segments, out_voice_dir, cfg)

    (run_dir / "synced_script.json").write_text(
        script.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return script


async def _synthesize_edge_tts_segments(
    segments: list[ScriptSegment],
    out_voice_dir: Path,
    voice: str,
    rate: str,
    retries: int = 8,
) -> None:
    import edge_tts

    total = len(segments)
    for idx, seg in enumerate(segments, start=1):
        out_mp3 = out_voice_dir / f"{seg.segment_id}.mp3"
        tmp_mp3 = out_mp3.with_suffix(".tmp.mp3")
        min_expected_dur = max(2.0, len(seg.narration_text.split()) / 6.0)
        if out_mp3.exists() and out_mp3.stat().st_size > 4096:
            try:
                if probe_media(out_mp3).duration_sec >= min_expected_dur:
                    print(f"[{idx}/{total}] cached {out_mp3.name}", flush=True)
                    continue
            except Exception:
                pass
            out_mp3.unlink(missing_ok=True)

        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                if tmp_mp3.exists():
                    tmp_mp3.unlink(missing_ok=True)
                comm = edge_tts.Communicate(text=seg.narration_text, voice=voice, rate=rate)
                await comm.save(str(tmp_mp3))
                tmp_mp3.replace(out_mp3)
                last_err = None
                print(f"[{idx}/{total}] synthesized {out_mp3.name}", flush=True)
                break
            except Exception as exc:
                last_err = exc
                if tmp_mp3.exists():
                    tmp_mp3.unlink(missing_ok=True)
                await asyncio.sleep(2.0 * attempt)
        if last_err is not None:
            raise last_err
        await asyncio.sleep(1.0)


def _synthesize_gtts_segments(
    segments: list[ScriptSegment],
    out_voice_dir: Path,
    tempo: float = 1.22,
    retries: int = 3,
) -> None:
    from gtts import gTTS

    total = len(segments)
    for idx, seg in enumerate(segments, start=1):
        out_mp3 = out_voice_dir / f"{seg.segment_id}.mp3"
        raw_mp3 = out_voice_dir / f"{seg.segment_id}.raw.mp3"
        tmp_mp3 = out_voice_dir / f"{seg.segment_id}.tmp.mp3"
        min_expected_dur = max(2.0, len(seg.narration_text.split()) / 6.5)

        if out_mp3.exists() and out_mp3.stat().st_size > 4096:
            try:
                if probe_media(out_mp3).duration_sec >= min_expected_dur:
                    print(f"[{idx}/{total}] cached {out_mp3.name}", flush=True)
                    continue
            except Exception:
                pass
            out_mp3.unlink(missing_ok=True)

        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                raw_mp3.unlink(missing_ok=True)
                tmp_mp3.unlink(missing_ok=True)
                tts = gTTS(text=seg.narration_text, lang="vi")
                tts.save(str(raw_mp3))
                if abs(tempo - 1.0) > 0.01:
                    run_cmd(
                        [
                            "ffmpeg",
                            "-y",
                            "-i",
                            str(raw_mp3),
                            "-af",
                            f"atempo={tempo:.3f}",
                            "-c:a",
                            "libmp3lame",
                            "-b:a",
                            "128k",
                            str(tmp_mp3),
                        ]
                    )
                    raw_mp3.unlink(missing_ok=True)
                    tmp_mp3.replace(out_mp3)
                else:
                    raw_mp3.replace(out_mp3)
                last_err = None
                print(f"[{idx}/{total}] synthesized {out_mp3.name}", flush=True)
                break
            except Exception as exc:
                last_err = exc
                raw_mp3.unlink(missing_ok=True)
                tmp_mp3.unlink(missing_ok=True)
                time.sleep(1.5 * attempt)
        if last_err is not None:
            raise last_err


def _load_vieneu_tts() -> Any:
    """Load Vieneu offline from local HuggingFace cache first, falling back to online download on new machines."""
    from vieneu import Vieneu

    prev_offline = os.environ.get("HF_HUB_OFFLINE")
    if prev_offline is None:
        os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            return Vieneu()
        except Exception:
            os.environ["HF_HUB_OFFLINE"] = "0"
            return Vieneu()
    return Vieneu()


def _synthesize_vieneu_segments(
    segments: list[ScriptSegment],
    out_voice_dir: Path,
    voice: str = "Ngọc Huyền",
    ref_audio: Path | None = None,
    tempo: float = 1.15,
    fast_review: bool = True,
    retries: int = 3,
) -> None:
    """Synthesize Vietnamese studio WAV files offline via pnnbao97/VieNeu-TTS."""
    tts = _load_vieneu_tts()
    voice_obj = None
    if ref_audio is None:
        voice_obj = tts.get_preset_voice(voice) if hasattr(tts, "get_preset_voice") else voice

    total = len(segments)
    for idx, seg in enumerate(segments, start=1):
        out_wav = out_voice_dir / f"{seg.segment_id}.wav"
        raw_wav = out_voice_dir / f"{seg.segment_id}.raw.wav"
        tmp_wav = out_voice_dir / f"{seg.segment_id}.tmp.wav"
        min_expected_dur = max(1.5, len(seg.narration_text.split()) / 8.0)

        if out_wav.exists() and out_wav.stat().st_size > 8192:
            try:
                dur = probe_media(out_wav).duration_sec
                if dur >= min_expected_dur:
                    print(f"[{idx}/{total}] cached {out_wav.name} ({dur:.2f}s)", flush=True)
                    continue
            except Exception:
                pass
            out_wav.unlink(missing_ok=True)

        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                raw_wav.unlink(missing_ok=True)
                tmp_wav.unlink(missing_ok=True)
                if ref_audio is not None:
                    audio = tts.infer(text=seg.narration_text, ref_audio=str(ref_audio), denoise=True)
                else:
                    audio = tts.infer(text=seg.narration_text, voice=voice_obj)
                tts.save(audio, str(raw_wav))
                af_parts: list[str] = []
                if fast_review:
                    af_parts.append(
                        "silenceremove=start_periods=1:start_threshold=-40dB:stop_periods=-1:stop_duration=0.14:stop_threshold=-38dB"
                    )
                if abs(tempo - 1.0) > 0.01:
                    af_parts.append(f"atempo={tempo:.3f}")
                if fast_review:
                    af_parts.append("acompressor=threshold=-20dB:ratio=2.2:attack=5:release=60:makeup=2.0")
                    af_parts.append("loudnorm=I=-14.7:TP=-1.5:LRA=2.0")

                if af_parts:
                    run_cmd(
                        [
                            "ffmpeg",
                            "-y",
                            "-i",
                            str(raw_wav),
                            "-af",
                            ",".join(af_parts),
                            "-ar",
                            "44100",
                            "-acodec",
                            "pcm_s16le",
                            str(tmp_wav),
                        ]
                    )
                    raw_wav.unlink(missing_ok=True)
                    tmp_wav.replace(out_wav)
                else:
                    raw_wav.replace(out_wav)
                last_err = None
                dur = probe_media(out_wav).duration_sec
                print(f"[{idx}/{total}] synthesized {out_wav.name} ({dur:.2f}s)", flush=True)
                break
            except Exception as exc:
                last_err = exc
                raw_wav.unlink(missing_ok=True)
                tmp_wav.unlink(missing_ok=True)
                time.sleep(1.0 * attempt)
        if last_err is not None:
            raise last_err


def generate_tts_for_script(
    run_dir: Path,
    out_voice_dir: Path | None = None,
    voice: str = "Ngọc Huyền",
    rate: str = "+8%",
    provider: str = "vieneu",
    tempo: float = 1.15,
    fast_review: bool = True,
    ref_audio: Path | None = None,
) -> Path:
    """Synthesize Vietnamese narration audio for every segment (defaults to VieNeu-TTS female studio voice)."""
    script_path = run_dir / "review_script.json"
    if not script_path.exists():
        raise FileNotFoundError(f"Missing review_script.json in {run_dir}.")

    script = ReviewScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    target_dir = out_voice_dir or (run_dir / "generated_voice")
    target_dir.mkdir(parents=True, exist_ok=True)
    prov = provider.lower().strip()
    if prov == "edge":
        asyncio.run(_synthesize_edge_tts_segments(script.segments, target_dir, voice=voice, rate=rate))
    elif prov == "gtts":
        _synthesize_gtts_segments(script.segments, target_dir, tempo=tempo)
    else:
        _synthesize_vieneu_segments(
            script.segments,
            target_dir,
            voice=voice,
            ref_audio=ref_audio,
            tempo=tempo,
            fast_review=fast_review,
        )
    return target_dir

