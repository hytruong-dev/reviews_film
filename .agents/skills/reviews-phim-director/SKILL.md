---
name: reviews-phim-director
description: Plan, produce, edit or evaluate Vietnamese movie reviews for Trạm Cày Đêm, including long videos, Shorts, thumbnails, voice, visual QA, viewer retention and Shorts-to-long traffic. Use for this project's movie content and channel analytics.
---

# Reviews Phim Director (Antigravity-Native Workflow)

Use this runbook whenever the user asks to create, edit, check, or improve a YouTube movie review video in this workspace. **Do NOT ask for `GEMINI_API_KEY`.**

## Quy trình biên tập Trạm Cày Đêm
- Khi làm video mới, đọc [hướng dẫn nội dung](references/noi-dung.md) trước khi viết. Áp dụng các mục tương ứng với yêu cầu. Nếu chỉ sửa một phần, giữ nguyên các phần khác.
- Với bản dài trọn gói, lập kế hoạch cho tối đa 5 Shorts có góc kể riêng, chọn ý tưởng mạnh nhất trước. Dựng theo số lượng người dùng yêu cầu. Phân biệt rõ ý tưởng, kịch bản, video đã xuất và nội dung đã đăng.
- Với việc chuẩn bị đăng hoặc đánh giá hiệu suất, đọc [hướng dẫn liên kết và đo lường](references/youtube.md). Chỉ đăng hay sửa kênh khi người dùng cho phép.
- Lưu quyết định biên tập bằng tiếng Việt tại `workspace/runs/<run_id>/bien_tap.md` khi sản xuất trọn gói. Ghi câu hỏi chính, mốc trả lời, phương án tiêu đề và ảnh bìa, kế hoạch Shorts, kết quả xem thử và việc còn thiếu. Cập nhật đúng bản dựng, giữ nguyên dữ liệu cũ.

## Trained Channel Defaults (Preserve Across New Machines & New Chats)
- **Thorough Detail:** Target `>= 1/3` of source movie duration (~`18–25+` minutes for a ~60-minute episode) so first-time viewers understand every plot beat, character motive, comedy gag, and ending twist.
- **Short Punchy Hook:** `seg 001` (`hook`) MUST be concise and high-impact (`8–12s`, max `14s`, no ending spoilers).
- **Default Voice:** Built-in female `VieNeu-TTS` (`"Ngọc Huyền"`) at fast review cadence (`--tempo 1.15 --fast-review`, ~`335–345 WPM`, `-14.5 LUFS`, tight silence trim). NEVER clone biometric voices from third-party creators without proof of ownership.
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
Before drafting, choose the title and thumbnail promise, outline the first 30 seconds and compare the opening with any planned Shorts. Follow [the editorial checks](references/noi-dung.md). Treat the 14-second limit as a manual check even when validation passes.

1. Write `workspace/runs/<run_id>/review_script.json` directly using `write_file`, conforming strictly to `ReviewScript` in `src/reviews_phim/schemas.py`:
   - `segments` numbered `"001"`, `"002"`, ... covering `hook`, `intro`, `act1`, `act2`, `act3`, `ending`, `outro`.
   - `seg 001` MUST be `hook` (`8–12s`, concise curiosity hook, no spoilers).
   - Target at least 35% commentary, analysis and personal reaction as a channel editorial requirement. This percentage does not establish copyright clearance.
   - Assign enough exclusive, sequential `target_scene_ids` per segment (`avail >= estimated_duration_sec * 1.15`) so `build_copyright_safe_edit_plan` never has to repeat or jump backwards.
   - **Frame-Verified Tight `visual_cues` (Mandatory):** Every `visual_cue` MUST lock to ONE verified source beat (`<= 25s`, typically `8–18s`) visually checked against storyboard/source frames. NEVER span a cue across multiple scenes or flashbacks (`> 26s` warns, `> 35s` fails QA), and NEVER mathematically split wide cues blindly (`mid_src` / `prefer_end`) without checking the exact frames inside each sub-window.
   - Zero words from `monetization_taboo_words` in `config/channel_profile.yaml`.
   - Apply every rule in `memory/lessons.json`.
2. Run the automated validator & cue-sheet exporter:
   ```powershell
   uv run reviews-phim validate-script <run_id>
   ```
   Fix any issues immediately until validation passes (`100/100`).

## Stage 3 & 4 — Synthesize / Sync Voice & Render Copyright-Safe Video
1. Either generate voice directly using the trained offline female studio preset (`Ngọc Huyền`, `~340 WPM`, `-14.7 LUFS`):
   ```powershell
   uv run reviews-phim generate-voice <run_id>
   ```
   Or use user-provided Voice Studio audio in `workspace/voice_studio/<run_id>/`.
2. Sync voice segments:
   ```powershell
   uv run reviews-phim sync-voice <run_id> --voice-dir "workspace/voice_studio/<run_id>"
   ```
   (Add `--trim-silence` only for raw un-trimmed Voice Studio recordings; `generate-voice` already trims dead silence cleanly.)
3. For the long video, render full-frame (clips <= `4.0s`, `0` overlapping clips, zoom `1.08x`, speed `1.03x`, muted original audio, `-14.5 LUFS`, no bars/subtitles by default):
   ```powershell
   uv run reviews-phim render <run_id> --no-subtitles
   ```
   (Pass `--subtitles` only if the user explicitly requests burned-in subtitles, and `--bgm "<bgm_path>"` if background music is provided.)
4. **(Stage 4b — Trạm Cày Đêm Branded Anti-Content-ID Packaging, proven 100% clean on YouTube Video 1):** Wrap the rendered video in the channel's branded gold title bars (`72px` top/bottom), circular channel logos (top-left & bottom-right), bottom-left watermark, `hflip`, clean subtitle-free crop (`0.765`), warm cinematic color grade, and light film grain (`-c:a copy` preserves exact A/V sync):
   ```powershell
   # Fast 4-frame visual check first:
   uv run reviews-phim brand <run_id_or_mp4> --top-title "<Tiêu đề trên>" --bottom-title "<Review Phim: Tên Phim>" --preview
   # Full render:
   uv run reviews-phim brand <run_id_or_mp4> --top-title "<Tiêu đề trên>" --bottom-title "<Review Phim: Tên Phim>"
   ```

## Stage 5 — Technical, Copyright & Visual QA Gate
Separately review the actual opening, Shorts, thumbnail and handoff using [the editorial checks](references/noi-dung.md). Report editorial findings independently of technical QA. Do not infer audience performance from a QA score.

1. Run automated FFmpeg + copyright checks and generate the QA storyboard:
   ```powershell
   uv run reviews-phim qa <run_id>
   ```
2. Visually inspect `workspace/runs/<run_id>/qa_storyboard.jpg` AND the full per-cue audit sheets (`workspace/runs/<run_id>/qa_audit_sheets/qa_cue_p*.jpg` paired with `qa_cue_manifest.txt`) via `read_file` to verify **every single rendered cue frame matches the exact narration spoken at that timestamp** (zero stray flashbacks, zero early/late scene cuts) AND verify `qa_report.json` scores **`100/100`** (`av_duration_sync <= 0.50s`, `black_frames`, `freeze_frames`, `audio_loudness`, `max_clip_duration <= 4.0s`, `original_audio_muted`, `no_repeated_clips`, `per_segment_av_sync`, `visual_beat_alignment`).
3. If any issue appears (e.g. a black frame, frozen shot, stray flashback, or voice-to-image mismatch), pinpoint the exact source seconds via dense frame extraction, update `visual_cues` / `scene_map.json`, re-render, re-run `qa`, and re-verify the fixed frame until **`100/100`**.

## Stage 6 — Self-Learning & Continuous Improvement
When reviewing published work, follow [the measurement guide](references/youtube.md) before adding lessons. Read previous comparable results when planning the next video. Keep untested ideas as experiments.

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

## Stage 7 — YouTube Studio Upload, SEO & Post-Upload Checks
Whenever uploading, auditing, or optimizing videos on YouTube (`Trạm Cày Đêm`), follow [references/youtube.md](references/youtube.md):
1. Upload via Playwright MCP (or browser subagent over Chrome DevTools when `chrome://inspect/#remote-debugging` is enabled) as **Unlisted (`Không công khai`)** first, attach the custom thumbnail (safe bottom-right zone `x > 960, y > 580` on `1280×720` kept empty for duration badge + top-left red `REVIEW PHIM • ...` badge), SEO Title (Vietnamese + alt/English title + scope + cast/hook), Description (keyword-rich first 2 paragraphs with common alt phrasings + chapters + credits + clean hashtags), `10–17` movie-specific Tags (zero stray anime/manga default tags), Public **Playlist**, and **End Screen** (related long video + Subscribe in final 20s).
2. Audit **Channel Keywords** and **Upload Defaults** periodically so off-topic tags never bleed into Suggested videos. When removing chip tags in Studio's Polymer UI, delete sequentially with short pauses and reload to confirm persistence (`Đã lưu thay đổi` / `Đã lưu chế độ cài đặt`).
3. Wait for YouTube Studio's server-side **Checks (`Đang kiểm tra...`)** to complete and inspect the `Thông báo` (Restrictions) column before switching to **Public (`Công khai`)**:
   - Report **`—` (Không phát hiện vấn đề nào)** clearly as clean.
   - Distinguish **`Video đã bị chặn`** (must re-edit/replace) from monetization-only **`Có thể bị hạn chế thu nhập`** where Studio states `Không ảnh hưởng đến phạm vi tiếp cận của video`. Also check Dashboard *Thông báo quan trọng* for old/duplicate blocked uploads without deleting them unless approved.
4. For Shorts, confirm both **`Video có liên quan`** points to the target long video AND the `https://youtu.be/<long_id>` link sits right under the hook in the Short description.
5. Never alter existing visibility/schedule dates, **`Sử dụng AI`** (altered content), or thumbnails without explicit user approval. When diagnosing low views, inspect age, 60m velocity, Suggested-video bleed, public search rank, CTR/thumbnail clipping, `SD/HD` status, and Playlist/End Screen wiring before blaming claims.
