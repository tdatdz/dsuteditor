# Tái cấu trúc Chế độ Hoạt động (Mode Architecture Plan)

Tài liệu này lưu trữ bản thiết kế dự kiến cho việc làm mới giao diện người dùng (UI) liên quan đến việc chọn chế độ trích xuất phụ đề. Hiện tại, UI đang hiển thị quá nhiều thông số kỹ thuật nội bộ (như `RecBatchNumber`, `TolerantPixelY`) khiến người dùng phổ thông bối rối.

## Mục tiêu (Goals)
1. Ẩn đi sự phức tạp của OCR.
2. Cung cấp các chế độ được cấu hình sẵn (Presets) dựa trên khả năng phần cứng thực tế của máy.
3. Tự động cảnh báo nếu người dùng chọn chế độ quá sức với phần cứng.

## Các Chế độ Đề xuất (Proposed Modes)

### 1. Nhanh (Fast CPU)
- **Mô tả:** Chế độ mặc định, phù hợp với mọi loại máy (kể cả máy yếu). Tốc độ cao nhưng độ chính xác ở mức khá.
- **Model sử dụng:** Mobile Model (`PP-OCRv4_mobile`).
- **Phần cứng yêu cầu:** Bất kỳ CPU nào.
- **Thông số kỹ thuật:**
  - `RecBatchNumber`: 1
  - `ExtractFrequency`: Dài hơn (VD: 1-2 lần/giây)

### 2. Cân bằng (Balanced)
- **Mô tả:** Dung hòa giữa tốc độ và độ chính xác. Lý tưởng cho máy tính có CPU tương đối mạnh.
- **Model sử dụng:** Mobile Model, nhưng tinh chỉnh thuật toán lọc.
- **Phần cứng yêu cầu:** CPU i5/Ryzen 5 trở lên.

### 3. Siêu Chính xác (Accurate GPU)
- **Mô tả:** Chậm nhất, tiêu hao nhiều tài nguyên nhất, nhưng độ chính xác cực cao (chuyên trị video nhiễu, mờ, chữ nhỏ).
- **Model sử dụng:** Server Model (`PP-OCRv5_server`).
- **Phần cứng yêu cầu:** **Bắt buộc** phải có NVIDIA GPU có hỗ trợ CUDA.
- **Thông số kỹ thuật:**
  - `RecBatchNumber`: Tùy biến tự động theo VRAM (mặc định 6 cho GPU 6GB, 10 cho GPU 8GB+).
- **Fallback:** Nếu phần mềm bản CPU cố tình gọi chế độ này, sẽ hiện Popup cảnh báo từ chối chạy để tránh treo máy.

### 4. Tùy chỉnh (Custom / Advanced)
- Đưa toàn bộ các thanh trượt kỹ thuật (`RecBatchNumber`, `MaxBatchSize`, `TolerantPixelY`, `TolerantPixelX`) vào một tab riêng có tên "Nâng cao" (Advanced). Mặc định ẩn đi đối với người dùng phổ thông.

## Cơ chế Đánh giá Phần cứng (Hardware Capability Info)
Backend cần lộ ra một API để UI kiểm tra tình trạng hệ thống lúc khởi động:
- `HardwareAccelerator.has_cuda()`: Quyết định có hiển thị/cho phép chọn chế độ "Siêu Chính xác" hay không.
- `HardwareAccelerator.check_ffmpeg()`: Đảm bảo FFmpeg đã được bọc thành công, nếu không sẽ hiện Badge cảnh báo đỏ.

## Huy hiệu UI (UI Badges)
Giao diện nên có các thẻ nhỏ (badge) ở góc màn hình:
- 🟢 **CPU Ready**
- 🟢 **GPU Accelerated** (Nếu `has_cuda=True` và đang chọn GPU)
- 🔴 **FFmpeg Missing** (Nếu không tìm thấy FFmpeg)
