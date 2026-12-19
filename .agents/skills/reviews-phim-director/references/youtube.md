# Liên kết Shorts và đánh giá sau đăng

## Trước khi giao hoặc đăng

1. Chuẩn bị bản dài trước. Đối chiếu đúng tên phim, tập, ảnh bìa, tệp, thời lượng, tiêu đề và mốc chương với bản xuất cuối.
2. Ghi riêng từng Short, video đích, trạng thái liên kết và thời điểm xác minh. Khi chưa có quyền đăng, chưa có video đích hoặc chưa kiểm tra được Studio, ghi “chưa xác minh”. Dùng lời mời không phụ thuộc vị trí liên kết, ví dụ “Xem câu chuyện của Min Ja trong bản review tập 1–8 trên Trạm Cày Đêm” khi bản dài đã có trên kênh. Nếu chưa đăng bản dài, dùng “Đón xem bản đầy đủ trên Trạm Cày Đêm”.
3. Khi có quyền chỉnh sửa kênh, vào YouTube Studio → Nội dung → chọn đúng Short → Video có liên quan. Chọn đúng bản dài công khai hoặc không công khai, lưu rồi mở lại để kiểm tra. Nếu mục này không khả dụng, báo rõ trở ngại. Chỉ xác nhận đã liên kết khi kiểm tra đúng video đích. Lời thoại và mô tả không thể thay thế thao tác này.
4. Chỉ dùng lời mời “bấm video bên dưới” nếu bảo đảm kiểm tra liên kết trước khi công khai Short. Nếu phát hiện sai sau khi đăng, báo lại và chỉ sửa trong phạm vi được phép.

[Hướng dẫn gắn video liên quan của YouTube](https://support.google.com/youtube/answer/14075157?hl=vi)

## Khi có số liệu

Khi người dùng yêu cầu đánh giá, đối chiếu các mốc 24 giờ, 72 giờ và 7 ngày nếu có. Không tự lập lịch hay chờ đủ các mốc. Lưu ảnh chụp số liệu dạng bảng trong `workspace/runs/<run_id>/analytics.md`, thêm dòng mới theo lần đo. Ghi ID, ngày giờ, múi giờ, khoảng báo cáo, thời điểm gắn liên kết, nguồn và số liệu còn thiếu.

| Phạm vi | Chỉ số cần đọc |
|---|---|
| Từng Short | Lượt xem, lượt xem có chủ đích, tỷ lệ ở lại và bỏ qua, thời lượng xem trung bình, tỷ lệ xem trung bình, điểm rơi trước lời mời, thích và chia sẻ |
| Bản dài | Lượt hiển thị, CTR, lượt xem, thời lượng xem trung bình toàn video, tỷ lệ còn xem ở giây 30, các đoạn tụt hoặc tăng và nguồn truy cập |
| Liên kết | Lượt xem bản dài từ nguồn Shorts, các Short cùng dẫn đến bản dài và khoảng thời gian liên kết thực sự hoạt động |

- Dùng chỉ số Studio hiển thị trực tiếp. Để trống hoặc ghi “chưa có dữ liệu” khi đang xử lý. Tách số liệu thời gian thực khỏi số liệu đã xử lý. Không suy ra thời điểm rời xem từ thời lượng trung bình.
- Chỉ khi cùng khoảng đo và xác định được nhóm Short liên quan, tính **lượt xem bản dài từ nguồn Shorts / tổng lượt xem của nhóm Short × 100%**. Ghi cả tử số và mẫu số. Đây là tỷ số lượt xem tham khảo, không đo số người duy nhất hay lượt nhấp trực tiếp. Nếu nguồn gồm các Short khác chưa tách được, chỉ báo cáo số liệu tổng hợp và giới hạn quy kết.
- Không chia tổng lượt xem bản dài từ mọi nguồn cho lượt xem Short để kết luận chuyển đổi. Không tính lượt tìm kiếm hoặc trang kênh là lượt chuyển trực tiếp. Không dùng tỷ lệ xem trung bình thay tỷ lệ ở lại hoặc giữ chân giây 30.
- Nếu nhiều người lướt qua, thử đổi khung hình và câu đầu. Nếu rơi trước lời mời, thử chuyển lời mời lên sau tình huống đầu tiên. Nếu ít lượt sang bản dài, kiểm tra liên kết trước. Nếu bản dài mất người xem sớm, đối chiếu tiêu đề, ảnh bìa và nội dung lặp trong 30 giây đầu.
- Chọn một thay đổi cho lần tiếp theo, ghi giả thuyết và chỉ số sẽ so sánh giữa các video tương đồng ở cùng tuổi đăng. Khi mẫu nhỏ hoặc chưa có biểu đồ, giữ kết luận ở mức giả thuyết. Chỉ đưa bài học có căn cứ vào bộ nhớ, không thay dữ liệu thiếu bằng điểm QA.

[Giải thích nguồn truy cập trong YouTube Analytics](https://support.google.com/youtubecreatorstudio/answer/9314355?hl=vi)
