# `reviews_film` — Hệ thống Review Phim YouTube tự động với Antigravity

Hệ thống sản xuất video **Review Phim YouTube** chạy **100% Antigravity-Native** (**không cần `GEMINI_API_KEY`**), tích hợp sẵn mọi rule, cấu hình kênh, preset giọng đọc `VieNeu-TTS`, bộ lọc chống lặp hình ảnh, kiểm định QA (`100/100`) và bộ nhớ tự học (`memory/lessons.json`) để khi chuyển sang máy mới hay đoạn chat mới đều giữ nguyên phong cách đã huấn luyện.

---

## 1. Phong cách & Quy chuẩn đã huấn luyện sẵn trong repo

Mọi cài đặt dưới đây đã được lưu cố định trong [`GEMINI.md`](GEMINI.md), [`.agents/skills/reviews-phim-director/SKILL.md`](.agents/skills/reviews-phim-director/SKILL.md), [`config/`](config/) và [`memory/lessons.json`](memory/lessons.json):

- **Chi tiết & chiều sâu:** Review bám sát diễn biến tuần tự, giải thích rõ động cơ/mạch truyện cho người chưa xem phim hiểu trọn vẹn (thời lượng tối thiểu **> 1/3** phim gốc, khoảng `18–25+` phút cho tập ~1 giờ). Hỗ trợ bóc thoại gốc không vietsub bằng `faster-whisper`.
- **Hook mở đầu:** Ngắn gọn, súc tích, hút mắt (`8–12` giây).
- **Giọng đọc mặc định:** Giọng nữ studio **`VieNeu-TTS` (`Ngọc Huyền`)** chạy offline trên CPU, nhịp nhanh gọn (`~335–345` từ/phút, `--tempo 1.15 --fast-review`), cắt khoảng lặng chết và nén âm đều `-14.5 LUFS`. *(Không bao giờ sao chép sinh trắc giọng của kênh khác nếu không có quyền sở hữu.)*
- **Khung hình & phụ đề:** Xuất **full khung hình `1920x1080`** mặc định, **không che thanh đen top/bottom và không đốt phụ đề** (`--no-subtitles`), trừ khi bạn yêu cầu bật lại.
- **Chống bản quyền & chống lặp cảnh:** Mọi clip cắt gốc `<= 4.0s`, zoom `1.08x`, speed `1.03x`, tắt âm gốc, khóa đồng bộ hình–tiếng từng phân đoạn, và **theo dõi toàn cục để `0` cặp clip nào bị tua lùi/lặp lại** (`no_repeated_clips = PASS`).

---

## 2. Cài đặt nhanh trên máy mới (`git clone` là chạy ngay)

Yêu cầu trên máy mới: **Git**, **uv** (`pip`/`uv`), và **FFmpeg / FFprobe** nằm trong `PATH`.

```powershell
# 1. Clone repo về máy mới
git clone https://github.com/hytruong-dev/reviews_film.git
cd reviews_film

# 2. Cài đặt toàn bộ thư viện Python chuẩn xác theo uv.lock
uv sync

# 3. Kiểm tra môi trường & các công cụ
uv run reviews-phim doctor
uv run pytest -v
```

Sau đó chỉ cần mở thư mục `reviews_film` trong **Antigravity IDE**, gửi đường dẫn tập phim và nhắn trực tiếp trong khung chat mới (ví dụ: *"Hãy làm video review chi tiết cho tập phim `C:\...\tap4.mp4`"*). Antigravity sẽ tự đọc `GEMINI.md`, `SKILL.md`, `config/*.yaml` và `memory/lessons.json` để làm đúng toàn bộ quy chuẩn bạn đã train mà không cần hướng dẫn lại từ đầu!

---

## 3. Lệnh CLI tham khảo

```powershell
# Stage 1: Tách cảnh (~25s/cảnh cho tập 1 tiếng), tạo storyboards & transcript
uv run reviews-phim analyze "workspace/input_movies/tap_moi.mp4" --run-id tap_moi --interval 25

# Stage 2: Kiểm duyệt review_script.json & xuất voice_studio_cue_sheet.txt
uv run reviews-phim validate-script tap_moi

# Stage 3: Tạo giọng nữ VieNeu-TTS tốc độ nhanh gọn (~340 WPM, -14.7 LUFS) và đồng bộ
uv run reviews-phim generate-voice tap_moi
uv run reviews-phim sync-voice tap_moi --voice-dir "workspace/voice_studio/tap_moi"

# Stage 4-5: Render full khung không phụ đề & kiểm tra QA (đạt 100/100)
uv run reviews-phim render tap_moi --no-subtitles
uv run reviews-phim qa tap_moi

# Stage 6: Lưu bài học mới & cập nhật phiên bản prompt
uv run reviews-phim lessons add --stage edit --mistake "..." --rule "..." --severity error
uv run reviews-phim optimize-prompts
```

---

## 4. Kiến trúc thư viện sử dụng

| Công đoạn | Thư viện / Công cụ | Vai trò |
| :--- | :--- | :--- |
| **1. Tách cảnh & Thoại** | `PySceneDetect` + `faster-whisper` + `FFmpeg` | Tách cảnh, tạo storyboard cho Antigravity xem và bóc thoại đa ngôn ngữ trên CPU |
| **2. Kiểm duyệt kịch bản** | `LangGraph` | Kiểm tra quy chuẩn Fair Use, từ cấm, độ dài hook & scene mapping |
| **3. Giọng đọc & Đồng bộ** | `VieNeu-TTS` (`pnnbao97/VieNeu-TTS`) + `auto-editor` + `FFmpeg` | Tổng hợp giọng nữ studio offline, loại bỏ khoảng lặng thừa và khóa thời lượng từng câu |
| **4. Cắt ghép & Chống lặp** | `FFmpeg` (`build_copyright_safe_edit_plan`) | Cắt clip `<= 4.0s` tuần tự không lặp khung hình, zoom `1.08x`, speed `1.03x`, `-14.5 LUFS` |
| **5. QA Gate** | `FFmpeg` (`blackdetect`, `freezedetect`, `ebur128`) + `no_repeated_clips` | Chấm điểm 100/100 và xuất `qa_storyboard.jpg` kiểm tra trực quan |
| **6. Bộ nhớ tự học** | `LessonStore` (`memory/lessons.json`) + `DSPy` | Lưu toàn bộ kinh nghiệm qua từng tập để đồng bộ sang mọi máy qua Git |
