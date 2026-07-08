# Auto Render UI Rebuild Plan

## Mục tiêu

- Xóa checkbox `Kế thừa template từ tab Menu` khỏi preview và ngừng dùng template Menu trong Auto Render.
- Xóa cụm radio `Phạm vi áp dụng` ở panel điều khiển.
- Nâng summary hàng video thành các ô trạng thái có khung, icon và màu rõ hơn.
- Xây lại panel `Cấu hình` theo hướng rõ module, đa chức năng, dễ thao tác nhưng giữ nguyên section 1 `Thiết lập nhận diện` và section 2 `Chữ & phụ đề`.
- Giữ backend/render worker hiện tại; chỉ chỉnh UI và logic nối UI cần thiết.

## Liên kết logic hiện tại

1. `templateCheck`
   - Được tạo trong `_build_preview_panel`.
   - Được đọc trong `_collect_config()` để tạo `use_menu_template`.
   - Được dùng gián tiếp trong `_build_render_state()` khi task không có `template_snapshot`.
   - Nếu chỉ xóa khỏi layout mà không sửa các điểm trên, app sẽ lỗi attribute hoặc vẫn kế thừa template ngầm.

2. `scopeCurrentCheck`, `scopeSelectedCheck`, `scopeAllCheck`
   - Được tạo trong `_build_control_panel`.
   - `_scope_mode()` đọc trạng thái radio để quyết định `_rows_for_run_scope()`.
   - `_start_queue()` dùng `_rows_for_run_scope()` trước khi chạy worker.
   - Nếu xóa UI, cần giữ scope mặc định nội bộ để queue vẫn chạy được.

3. Summary hàng video
   - Hiện là các `QLabel` hai dòng trong `_make_summary_pill`.
   - Có thể nâng cấp trực tiếp thành trạng thái có icon mà không đổi cách `_update_summary()` tính số lượng.

4. Panel cấu hình
   - Section 1 tạo mode/language/translation và `modeStack`.
   - Section 2 tạo import SRT/TXT, style subtitle, preview vị trí, geometry và apply style.
   - Các control đang được nhiều hàm đọc theo tên attribute, nên giữ tên attribute và signal, chỉ thay bố cục/khung/nhãn.

## Phương án chỉnh sửa

1. Preview
   - Xóa tạo/add `templateCheck`.
   - Giữ `renderVideoCheck` và nút `OCR`.
   - `_collect_config()` luôn ghi `use_menu_template=False` và snapshot từ `_template_state`.
   - `_build_render_state()` bỏ fallback sang `_menu_state`; nếu task thiếu snapshot thì dùng `_template_state`.

2. Điều khiển
   - Xóa group `Phạm vi áp dụng` và radio buttons khỏi UI.
   - `_scope_mode()` trả về scope mặc định nội bộ `selected`.
   - `_rows_for_run_scope()` dùng selected rows; nếu không có selected row thì fallback all rows để nút chạy không bị kẹt do đã xóa UI scope.
   - Giữ dialog save hàng loạt vì đó là thao tác áp dụng cấu hình có chủ đích, không phải cụm radio trong ảnh 2.

3. Summary trạng thái
   - Mỗi trạng thái có icon/text/value trong khung riêng.
   - Tăng chiều cao, border và sắc độ để đọc nhanh nhưng không quá gắt.
   - Không đổi status strings đang được worker/table dùng.

4. Cấu hình bên trái
   - Thêm helper card nhóm nhỏ dùng trong section 1 và 2.
   - Section 1 chia thành `Nguồn nhận diện`, `Ngôn ngữ & dịch`, `Thông số theo mode`.
   - Section 2 chia thành `SRT/TXT đầu vào`, `Minh họa phụ đề`, `Định dạng render`.
   - Các nút import, style, màu, slider, vị trí vẫn giữ attribute cũ để không đứt logic.

5. Styling
   - Thêm style cho group card mới.
   - Điều chỉnh import/control card và summary card để rõ khung, rõ trạng thái.

## Kiểm thử bắt buộc

- `python -X utf8 -m py_compile ui\auto_render_interface.py`
- `python -X utf8 -m compileall -q ui backend`
- Smoke test khởi tạo `AutoRenderInterface` offscreen:
  - Không còn `templateCheck`.
  - Không còn scope radio attributes.
  - `_collect_config()["use_menu_template"] is False`.
  - `_scope_mode()` ổn định.
  - `_rows_for_run_scope()` fallback all khi không có selected row.
  - Các button chính vẫn tồn tại: import SRT/TXT, chọn thư mục, vị trí phụ đề, OCR, chạy hàng đợi, dừng, chọn thư mục lưu.

## Tiêu chí đạt

- UI không còn hai phần bị yêu cầu xóa.
- Cấu hình trái có cấu trúc rõ hơn, không còn cảm giác một danh sách control rời rạc.
- Summary trạng thái có icon/khung riêng và dễ phân biệt.
- Không thay backend worker/render/export.
- Không còn reference crash tới widget đã xóa.
