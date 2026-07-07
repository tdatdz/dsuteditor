# UI Target Spec — I’M DSUT Video Editor

Nguồn tham chiếu:

- `D:/Desktop/Pictures/ChatGPT Image 22_57_35 5 thg 7, 2026 (1).png` — Auto Render Video chính.
- `D:/Desktop/Pictures/ChatGPT Image 22_57_36 5 thg 7, 2026 (2).png` — Thiết lập vị trí phụ đề hàng loạt.
- `D:/Desktop/Pictures/ChatGPT Image 22_57_36 5 thg 7, 2026 (3).png` — TTS Lồng tiếng.

Tất cả ảnh reference có kích thước `1672 × 941`.

## 1. Cấu trúc project đã rà soát

- Framework UI: `PySide6` + `qfluentwidgets`.
- Shell/tab chính: `gui.py`.
- Theme/design token dùng chung: `ui/enterprise_theme.py`.
- Auto Render Video: `ui/auto_render_interface.py`.
- TTS Lồng tiếng: `ui/tts_dubbing_interface.py`.
- Menu/editor cards: `ui/cards/*.py`, đặc biệt `ui/cards/text_overlay_card.py` chứa color picker và style phụ đề.
- Preview/video component: `ui/component/video_display_component.py`, `ui/panels/preview_panel.py`.
- Backend cần giữ nguyên: OCR, Gemini SRT, render video, TTS worker nằm trong `backend/**`.

Nguyên tắc sửa: dựng bằng widget thật, không dùng ảnh làm background; giữ backend và signal/slot hiện có.

## 2. Design language chung

### Màu

- Window/background: xanh đen rất sâu `#06111D` / `#07111D`.
- Card/panel: `#0E1B2A`, vùng phụ `#122236`, vùng nổi `#17283D`.
- Input/table surface: `#071421`, popup/list: `#0B1B2B`.
- Border: `#21364C`, border mềm `#17283A`.
- Text chính: `#F4F8FC`, text phụ `#8CA4BE`.
- Accent cyan: `#35D7E9`; primary button `#41DFF1`.
- Success `#4DDE80`, warning `#FFCE48`, danger `#FF5364`.
- Preview/video background: `#030913`.

### Typography

- Font: Segoe UI.
- Title card: 14–15 px, weight 800.
- Hint/subtitle: 12 px, muted.
- Body: 13 px.
- Table/log monospace only khi cần: Consolas/Cascadia Mono 11 px.

### Spacing và shape

- Root margin: 10–12 px.
- Card padding: 14–16 px.
- Card gap: 10–12 px.
- Border radius:
  - Card: 14 px.
  - Input/button/table: 9–10 px.
  - Chip/badge: 8–10 px.
- Không ép toàn bộ nội dung vào một màn nếu chiều cao thiếu: dùng scroll dọc để tránh chồng UI.

### Button

- Primary: cyan, text tối, bold, cao 40–46 px ở CTA lớn.
- Secondary: surface strong, border rõ, hover cyan-soft.
- Danger: border/text đỏ, hover nền đỏ mềm.
- Disabled: nền tối hơn, text muted/disabled, không “nửa trắng/nửa đen”.

### Table

- Header nền rất tối, text trắng, weight 800.
- Row cao 54–64 px với queue video; row 36–42 px với SRT/TTS dialogue.
- Không dùng alternate palette trắng mặc định của Qt.
- Selected row: cyan soft, border/indicator cyan.
- Status dùng chip hoặc text màu: success/warning/danger/accent.

### Dropdown/list

- Dropdown không được đẩy layout.
- Popup/list có nền `field_alt`, border radius 8–10 px, width tối thiểu bằng control, max height có scrollbar.
- Voice selector của TTS ưu tiên overlay/list cố định trong card thay vì combo dài làm vỡ bố cục.

### Color picker

- Không dùng popup HTML/raw/native thô có “Pick Screen Color”.
- Color button hiển thị swatch + mã hex.
- Popup/dialog nhỏ theo theme gồm: swatch phổ biến, ô nhập hex, preview, OK/Cancel.
- Nhập hex hợp lệ và bấm OK phải cập nhật ngay.

## 3. Màn 1 — Auto Render Video chính

### Layout tổng thể

Ba cột chính theo ảnh 1:

1. Cột trái cấu hình: khoảng 24–25% chiều ngang.
2. Cột giữa queue + log: khoảng 42–43%.
3. Cột phải preview + điều khiển: khoảng 32–33%.

Header app giữ tab navigation ngang. Nội dung bắt đầu trực tiếp bằng card, không cần title lớn chiếm chỗ.

### Cột trái

Section 1 — `Dữ liệu & hàng đợi`:

- Nút `+ Thêm video`.
- Nút `Thêm thư mục`.
- Meta: tổng video, tổng thời lượng.

Section 2 — `Chữ & phụ đề` là trung tâm phụ đề hàng loạt:

- Nhập SRT/TXT nhiều file hoặc folder.
- Drop zone/placeholder “Kéo thả file SRT/TXT vào đây hoặc nhập”.
- Mapping modes:
  - Theo tên file.
  - Theo thứ tự.
  - Gán thủ công.
- Bảng ghép phụ đề nhỏ: video, phụ đề, trạng thái khớp.
- Nút:
  - Dịch đã chọn.
  - Dịch tất cả.
  - Xem/sửa.
  - Vị trí phụ đề hàng loạt.
- Style phụ đề chung:
  - Font.
  - Cỡ chữ.
  - Kiểu hiển thị.
  - Màu chữ.
  - Bật nền chữ.
  - Màu nền.
  - Độ mờ nền.
  - Viền.
  - Shadow.

Section 3 — `Hình ảnh & tốc độ`:

- Kích thước/tốc độ/FPS/render options.
- Nút apply:
  - Video hiện tại.
  - Video đã chọn.
  - Tất cả.

Không có section `Vị trí phụ đề` riêng; vị trí nằm trong `Chữ & phụ đề`.

### Cột giữa

Card `4. Hàng video`:

- Toolbar: Xóa, Xóa đã chọn, Làm mới trạng thái, Hành động hàng loạt.
- Table columns:
  - checkbox
  - #
  - Video: thumbnail + tên + duration/resolution
  - Chế độ
  - Phụ đề
  - Ghép phụ đề
  - Output
  - Tiến độ
  - Thao tác
- Progress trong cell: thanh cyan + %.
- Status phụ đề: `Đã dịch`, `Chưa dịch`, `Lỗi`, `Không có`.
- Footer: Tổng, Hoàn thành, Đang chạy, Dừng, Lỗi.

Card `Nhật ký hoạt động`:

- Nền preview tối, bullet/status màu.
- Log thân thiện, không dump kỹ thuật quá nhiều.

### Cột phải

Card `5. Preview template`:

- Checkbox trên preview:
  - Kế thừa template từ tab Menu.
  - Render video sau khi tạo SRT.
- Preview 16:9 dùng video thật nếu có; nếu chưa có thì placeholder gradient.
- Subtitle box: nền đen mờ, text trắng viền, khung cyan dashed + handle kéo/resize.
- Controls dưới preview: play, volume, time, aspect ratio, fit.

Card `Điều khiển`:

- Button lớn `Chạy hàng đợi`.
- `Dừng an toàn`.
- `Mở thư mục output`.
- Phạm vi áp dụng:
  - Video hiện tại.
  - Video đã chọn.
  - Tất cả video.
- Sau hoàn tất:
  - Mở thư mục output.
  - Tắt máy tính.
  - Nhắc khi hoàn tất.

## 4. Màn 2 — Thiết lập vị trí phụ đề hàng loạt

Mở từ nút `Vị trí phụ đề hàng loạt`.

### Layout

Ba vùng:

1. Cột trái vẫn giữ danh sách/cấu hình Auto Render rút gọn để người dùng biết context.
2. Panel giữa: `Thiết lập vị trí phụ đề hàng loạt`.
3. Panel phải: Preview lớn.

### Panel giữa

- Header có nút đóng `X`.
- Info callout: “Vị trí được lưu theo tỷ lệ (%)…”.
- Section 1: `Tọa độ & kích thước (theo %)`
  - X/Y/W/H dùng spinbox/double spinbox.
  - Lưu percent, không lưu pixel.
- Section 2: `Căn chỉnh nhanh`
  - Left/center/right/top/middle/bottom icons.
- Section 3: `Vùng an toàn`
  - Không, Nhỏ 5%, Trung bình 10%, Lớn 15%, Tùy chỉnh.
- Section 4: `Đồng bộ preview`
  - Aspect ratio/resolution dropdown.
  - Toggle hiển thị vùng an toàn.
- Section 5: `Áp dụng cho`
  - Video hiện tại.
  - Video đã chọn.
  - Tất cả video.
- Footer:
  - Khôi phục mặc định.
  - Đóng.

### Preview phải

- Hiển thị video/frame thật nếu có.
- Subtitle region có:
  - Dashed cyan border.
  - 8 resize handles.
  - 1 handle/marker ở trên để kéo/định vị.
  - Text phụ đề preview theo style hiện tại.
- Có safe margin guide dotted.
- Có thông tin áp dụng: file SRT, số dòng, X/Y/W/H, căn chỉnh, vùng an toàn.
- Log ngắn phía dưới.

## 5. Màn 3 — TTS Lồng tiếng

Layout hai cột + bottom row theo ảnh 3:

- Cột trái khoảng 39%:
  - `1. Dữ liệu đầu vào`
  - `2. Giọng đọc`
- Cột phải khoảng 61%:
  - `3. Xem trước & Timeline`
  - `4. Danh sách câu thoại`
- Dưới full width:
  - `5. Timeline & âm thanh`
  - CTA `Bắt đầu lồng tiếng`.

### Dữ liệu đầu vào

- 3 hàng: SRT, Video, Output.
- Field dài + nút chọn ở phải.
- Hiển thị tên file/kích thước nếu có.

### Giọng đọc

- Engine + Ngôn ngữ.
- Search.
- Voice selector không làm vỡ layout.
- Voice list scroll được, mỗi row:
  - Nút nghe thử.
  - Voice name.
  - Tag Nam/Nữ.
  - Tag VN/US/CN.
- Footer: quản lý giọng đọc.

### Preview & Timeline

- Left: video preview, caption preview trong video.
- Right: waveform panel với tab `Dạng sóng` / `Phụ đề`, cue cards theo đoạn SRT.
- Controls: play, skip, volume, time, speed, fit.

### Danh sách câu thoại

- Toolbar: gán giọng cho tất cả, sort, search, menu.
- Table:
  - checkbox
  - #
  - thời gian
  - nội dung phụ đề
  - giọng đọc
  - thời lượng
  - thao tác
- Row selected màu cyan soft.

### Timeline & âm thanh

- Speed max, pitch, borrow gap.
- Giữ audio gốc.
- Smart timestamp AI.
- Voice volume/original volume sliders.
- Reset defaults.

## 6. State và validation

- Chưa chọn mode/video/SRT thì các action không hợp lệ phải disabled.
- Khi đang chạy: khóa input/config/table/dropdown; giữ nút dừng và log/progress.
- Preview phải phản ánh style/vị trí hiện tại trước render.
- Button nguy hiểm như xóa queue cần phân cấp danger.
- Không crash nếu thiếu file/output/API; báo lỗi thân thiện đúng vị trí.

## 7. Component nên dùng lại

- `StableComboBox`: popup gọn, không làm vỡ layout.
- `ThemedColorPickerDialog`: color picker nhỏ, đồng bộ theme, không screen-pick.
- `ColorButton`: swatch + hex.
- `StatusChip`: status queue/SRT/TTS.
- `QueueTable`: table style thống nhất.
- `PreviewPanel`/`AutoRenderVideoPreview`: preview 16:9, subtitle region theo %.
- `SubtitlePositionEditor`: modal/panel vị trí phụ đề hàng loạt.

## 8. Tiêu chí kiểm thử

- Mở app không lỗi.
- Auto Render:
  - 1 video có SRT sẵn.
  - nhiều video + nhiều SRT.
  - gán theo tên file.
  - gán theo thứ tự.
  - gán thủ công.
  - OCR tạo SRT rồi gán.
  - dịch đã chọn / dịch tất cả.
  - apply current / selected / all.
  - chỉnh vị trí phụ đề theo %.
  - đổi màu chữ/nền/viền/shadow.
- TTS:
  - mở tab không lệch.
  - dropdown/list giọng không phá layout.
  - nạp SRT hiện danh sách câu thoại.
  - chạy/dừng khóa state đúng.

