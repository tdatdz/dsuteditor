# Auto Render Delta Save Spec

## Mục tiêu

Auto Render cần có cơ chế lưu thay đổi theo kiểu **delta patch**:

- Người dùng chỉnh cấu hình ở panel trái.
- App ghi nhận những nhóm cấu hình đã thay đổi kể từ lần `Save` gần nhất.
- `Save thay đổi` chỉ cập nhật cấu hình cho video hiện tại và đặt lại mốc theo dõi thay đổi.
- `Save cho mục chọn` mở hộp thoại chọn phạm vi và nhóm cấu hình để áp dụng hàng loạt.
- Khi áp dụng hàng loạt, chỉ các nhóm cấu hình đã thay đổi trong delta hiện tại được ghi sang video khác, không copy toàn bộ config.

Ví dụ nghiệp vụ:

1. Video 1 đang chọn.
2. Đổi font + ngôn ngữ.
3. Bấm `Save thay đổi`:
   - Video 1 nhận font + ngôn ngữ mới.
   - Mốc baseline mới được đặt tại cấu hình hiện tại.
   - Delta đang chờ = rỗng.
4. Tiếp tục chỉnh thêm blur.
5. Bấm `Save cho mục chọn`, chọn `Tất cả video`.
   - Chỉ nhóm `template_effects` / blur được áp dụng cho các video khác.
   - Font + ngôn ngữ không bị áp lại vì đã thuộc lần save trước.

## Nguyên tắc không được phá

- Không thay backend OCR / dịch / render / TTS.
- Không xóa `task.config` hiện tại.
- Không lưu pixel tuyệt đối cho phụ đề; X/Y/W/H vẫn là phần trăm.
- Không áp dụng hàng loạt khi chưa có mode hoặc chưa có video.
- Khi đang chạy queue, khóa các nút save để tránh đổi config giữa render.

## Baseline và delta

### Baseline

`self._autosave_baseline_config` là snapshot cấu hình cuối cùng được xem là “đã lưu”.

Baseline được reset khi:

- Mở tab Auto Render lần đầu.
- Chọn một row trong queue.
- Bấm `Save thay đổi`.
- Bấm `Save cho mục chọn` thành công.
- Thêm video mới bằng config hiện tại.

### Delta

Delta được tính bằng cách so sánh `_collect_config()` hiện tại với baseline theo nhóm logic, không so từng object thô.

Các nhóm delta:

- `mode`: mode lấy sub, ngôn ngữ nguồn, ngôn ngữ đích, phong cách dịch, OCR/audio options.
- `subtitle_style`: font, cỡ chữ, màu chữ, nền, opacity, kiểu hiển thị.
- `subtitle_position`: preset, X/Y/W/H.
- `template_effects`: zoom/speed/output FPS/rotation/mute/volume/flip/text overlays/blur/music/logo/watermark/remove segments/quality/resolution/template snapshot.
- `render_options`: kế thừa template Menu, render video sau khi tạo SRT.

## Nút UI

Panel trái cuối mục `Chữ & phụ đề` có một hàng nút rõ ràng:

- `Save thay đổi`
  - Primary nhẹ.
  - Enabled khi có mode, có thay đổi, không running.
  - Áp dụng delta vào row hiện tại nếu có row; nếu chưa chọn row thì chỉ cập nhật baseline chung.

- `Save cho mục chọn`
  - Secondary.
  - Enabled khi có mode, có thay đổi, có queue, không running.
  - Mở dialog chọn:
    - Phạm vi: video hiện tại / video đã tick-chọn / tất cả video.
    - Nhóm thay đổi: chỉ hiện/check các nhóm có delta.
    - Preview tóm tắt: danh sách nhóm sẽ áp dụng.

## Dialog “Save cho mục chọn”

Dialog không copy full config mặc định. Nó nhận:

- `delta_groups`: các nhóm thay đổi đang có.
- `current_config`: snapshot hiện tại.
- `rows`: phạm vi áp dụng.

Người dùng chọn nhóm nào thì app chỉ merge các key thuộc nhóm đó vào từng `task.config`.

Nếu không có nhóm thay đổi:

- Nút mở dialog disabled.
- Nếu gọi bằng phím/tình huống cạnh tranh, app báo “Chưa có thay đổi mới để áp dụng”.

## Merge config an toàn

`_merge_config_groups(base_config, source_config, groups)`:

- Copy sâu `base_config`.
- Với từng group, copy đúng danh sách key từ `source_config` sang bản mới.
- Không chạm vào `srt_path`, `output_path`, `status`, `progress`.
- Với `template_effects`, copy `template_snapshot` và `batch_subtitle_style` nếu thuộc hiệu ứng/style liên quan.

## UI trái theo reference

Panel trái bám cấu trúc ảnh mẫu:

1. `Dữ liệu & hàng đợi`
   - Hai nút ngang: `Thêm video`, `Thêm thư mục`.
   - Meta: tổng video, thời lượng.

2. `Chữ & phụ đề`
   - Dropzone nhập SRT/TXT.
   - Chế độ ghép phụ đề: theo tên / theo thứ tự / gắn thủ công.
   - Actions: dịch đã chọn / dịch tất cả / xem sửa.
   - Nút `Vị trí phụ đề hàng loạt`.
   - Kiểu phụ đề: font, size, kiểu hiển thị, màu chữ/nền/viền/shadow.
   - Nút `Save thay đổi`, `Save cho mục chọn`.

3. `Hình ảnh & tốc độ`
   - Chỉ chứa các template cards liên quan render/video.
   - Không chứa nút apply full-config kiểu cũ gây nhầm.

## Rủi ro và cách xử lý

- `VideoProjectState` là object phức tạp: so sánh bằng repr/object identity không tin cậy. Cần normalize bằng snapshot dict và `copy.deepcopy`.
- Một số widget template card có thể thay đổi state mà không emit signal trung tâm. Vì vậy delta status được cập nhật bằng `QTimer` poll nhẹ, không cần refactor toàn bộ card.
- Nếu người dùng chọn row khác khi đang có delta chưa save, app không tự áp dụng ngầm; baseline sẽ theo row mới. Đây là lựa chọn an toàn để tránh áp nhầm.

