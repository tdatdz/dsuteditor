# Auto Render Visual Target

Source of truth: `design_refs/hinh1.png` and `design_refs/hinh2.png`.

## Shell And Topbar

- Window reads as a production dark desktop app, not a loose PySide form.
- Topbar height: about 92 px including logo row/nav row spacing. App content starts directly below it.
- Logo text: `I'M DSUT · Video Editor v2.2.0`, left aligned, bold white, with compact icon.
- Navigation is horizontal with icon + label, active tab underlined cyan. Active item is `Auto Render Video`.
- Right status pills share the same 36-38 px height: `Chế độ sáng`, `FFmpeg sẵn sàng`, and `OCR tích hợp` or `OCR tách biệt`.
- Pill radius: 8-10 px, border `#21364C`, field/surface background, cyan/green only for status emphasis.

## Global Theme

- App background: very dark navy `#06111D` / `#07111D`.
- Card background: blue-black `#0E1B2A`; stronger cards use `#122236`.
- Field/background inside controls: near black `#071421` / `#0B1B2B`.
- Border: muted blue-gray `#21364C`; soft separators `#17283A`.
- Accent cyan: `#35D7E9`; primary cyan button `#41DFF1`.
- Main text: `#F4F8FC`; secondary text: `#8CA4BE`.
- Border radius: cards 10-12 px, buttons/inputs 8-10 px.
- Card padding: 12-16 px. Card gap: 10-12 px.
- Button height: 36-40 px. Input/dropdown height: 34-38 px.
- Cyan is reserved for active nav, selected checkboxes, primary action, progress, and subtitle bounds.

## Main Auto Render Layout

- The workspace below topbar is a 3-column dashboard, not nested splitters.
- Outer content margins: 12-14 px left/right/bottom, 10-12 px gaps.
- Column ratios at 1680 px reference width:
  - Left config: 23-25% width, about 370 px.
  - Center queue/log: 42-44% width, about 710 px.
  - Right preview/control: 31-33% width, about 550 px.
- Top row: left config spans full height, center queue over log, right preview over control.
- Preview/control/log ratio:
  - Center queue around 60-64% of content height.
  - Log around 26-30% of content height.
  - Right preview around 68-70% of right column.
  - Right control around 24-26% of right column.

## Left Config Panel

- One main card titled `CẤU HÌNH`, with accordion sections.
- Section header height: 38-42 px, icon + number + title + chevron.
- Collapsed sections show only header, no body padding.
- Open sections use compact grouped controls with 10-12 px vertical rhythm.
- Footer apply area is pinned at bottom, separate from scroll content, not overlapping content.
- Footer buttons:
  - row 1: `Áp dụng hiện tại`, `Áp dụng video đã chọn`
  - row 2: primary cyan `Áp dụng tất cả`
  - optional row: `Lưu cấu hình`, `Tải cấu hình`

## State Hinh1

- Section `3. Hình ảnh & tốc độ` is open.
- Visible groups: `Thu phóng`, `Tốc độ`, `Xoay`, `FPS phát`, `FPS xuất`, `Âm lượng`, and `Tắt tiếng`.
- Sliders and dropdowns align in two-column rows with consistent height.
- Sections `1. Dữ liệu & hàng đợi`, `2. Chữ & phụ đề`, `4. Che mờ (blur)`, and `5. Nhạc nền` are collapsed compactly.

## State Hinh2

- Section `2. Chữ & phụ đề` is open.
- Visible controls: `Nhập SRT/TXT`, `Chọn thư mục`, subtitle style segmented choice, `Vị trí phụ đề`, font, size, display style, text color, background color, background opacity, outline, shadow.
- Color field style: dark input-like field with text hex on the left and a small swatch square on the right. Do not make the whole button white/black.
- `Vị trí phụ đề` is a normal secondary button with icon. It is clearly subtitle render position, not OCR crop.

## Center Queue

- Card title `4. Hàng video`, hint under title.
- Toolbar buttons: `Thêm video`, `Thêm thư mục`, `Xóa`, `Xóa đã chọn`, `Làm mới`, `Hành động`.
- Buttons must not truncate labels. Toolbar height about 40 px.
- Table columns:
  - checkbox, `#`, `Video`, `SRT/TXT`, `Chế độ`, `Ghép phụ đề`, `Output` or `Trạng thái`, `Tiến độ`, `Thao tác`.
- Header height: 42-44 px. Row height: 76-80 px.
- Thumbnail around 38 x 42 px, filename bold, duration/resolution muted under it.
- Status uses colored dot: success green, running cyan/blue, waiting yellow, failed red, idle gray.
- Progress is a thin bar with percent, green when done, cyan when running, muted when idle.
- Summary row is below table: `Tổng`, `Hoàn thành`, `Đang chạy`, `Dừng/Chờ`, `Lỗi`.

## Log Panel

- Card title `Nhật ký`, hint below.
- `Xóa log` button sits top-right.
- Height is modest and does not dominate the center column.
- Log entries use colored dot, timestamp, and friendly message. Background is near black, not an oversized empty black block.

## Right Preview

- Card title `5. Preview template`, hint below.
- Top checkboxes: `Kế thừa template từ tab Menu`, `Render video sau khi tạo SRT`.
- Preview video is 16:9, large, centered, and not distorted.
- Subtitle box sits near bottom, with translucent black fill and cyan border. Drag/resize handles are visible in edit state.
- Sample subtitle text is centered and readable.
- Controls under preview include compact play/skip icons, volume slider, timeline/timecode, `-5 giây`, `+5 giây`, and preview duration button.

## Right Control Panel

- Card title `Điều khiển`, hint below.
- Primary `Chạy hàng đợi` button is large cyan.
- `Dừng an toàn` is secondary and has a clear disabled style.
- `Chọn thư mục lưu` and `Mở thư mục batch` are secondary.
- `Phạm vi áp dụng` is mutually exclusive and should look like radio/checkbox choices in the reference; only one selected at a time.
- `Sau khi hoàn tất` uses checkboxes for `Mở output` and `Nhắc xong`.

## Control States

- Active/selected: cyan primary fill or cyan text with border.
- Disabled: dark disabled background and muted text, never invisible.
- Hover: slight cyan border/soft fill.
- Dropdown popup: bounded height, no layout push, large clickable area, no text caret unless editable search is intentionally enabled.
- Checkbox: 18 px square with cyan fill when checked; partial header state visible.
- Slider: cyan filled track, dark remaining track, white/cyan handle.

## Non-Negotiables

- Keep backend OCR/render/translation/queue logic intact.
- Do not use reference images as backgrounds.
- The real UI screenshots `auto_hinh1_match.png` and `auto_hinh2_match.png` must visually resemble the references more than the previous UI.
