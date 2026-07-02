# Local Setup Notes — Đạt / RTX 2060 GPU Environment

## 1. Cấu hình Máy tính Nội bộ (Local Machine)
- Hệ điều hành: Windows
- Đường dẫn dự án: `D:\dat\appGITHUB\video-subtitle-extractor`
- CPU: Intel i3-12100F
- GPU: NVIDIA RTX 2060 6GB
- RAM: 16GB
- Python: 3.11.6
- FFmpeg: Có sẵn trong PATH
- nvcc: Không cài đặt (không yêu cầu cho phiên bản wheel cài đặt tĩnh hiện tại)

## 2. Phân tách Môi trường (Environments)
- Môi trường CPU: `D:\dat\appGITHUB\video-subtitle-extractor\venv`
- Môi trường GPU: `D:\dat\appGITHUB\video-subtitle-extractor\.venv-gpu`

## 3. Chiến lược Lưu trữ Bộ đệm Ổ D (D Drive Cache Strategy)
Các thư mục cache được thiết lập trỏ sang ổ D để tiết kiệm tối đa dung lượng ổ đĩa hệ thống:
```bat
D:\dat\pip-cache
D:\dat\tmp
D:\dat\hf-cache
D:\dat\paddle-cache
```

## 4. Trạng thái Môi trường CPU (CPU Status)
- Gói: PaddlePaddle 3.3.1 CPU
- Thuộc tính `compiled_with_cuda=False`
- Kiểm tra `paddle.utils.run_check()`: Hoàn thành vượt qua không lỗi.

## 5. Trạng thái Môi trường GPU (GPU Status)
- Gói: PaddlePaddle-GPU 3.3.1
- CUDA wheel: cu118
- Thuộc tính `compiled_with_cuda=True`
- Thông số thiết bị `device_count=1`
- Kiểm tra `paddle.utils.run_check()`: Chạy thành công qua 1 thiết bị GPU.
- Gọi hệ thống `HardwareAccelerator.has_cuda()`: Trả về trạng thái `True`.
- Kết quả kiểm chứng qua `nvidia-smi` đã hiển thị chi tiết tiến trình Python ngốn xấp xỉ 1370 MiB VRAM trong suốt chu kỳ thử nghiệm OCR.

## 6. Kết quả Bài kiểm tra đã Xác minh (Verified Test)
- Video đầu vào trích xuất: `test\test_en.mp4`
- Phụ đề sinh ra: `test\test_en.srt`
- Phân tích đánh giá kết quả kiểm nghiệm:
  - Hoàn thành quy trình trích xuất nội dung trọn vẹn.
  - Các mốc thời gian chèn cho file định dạng SRT hoàn toàn hợp lệ.
  - Chứa văn bản tiếng Anh có ý nghĩa, sát nghĩa hình ảnh được trích xuất.
  - Đôi chỗ vẫn còn tồn đọng một vài ký tự nhiễu rác dạng ký tự đơn (noisy one-character artifacts) nằm lẫn lộn do thuật toán chưa triệt để.

## 7. Các Lệnh Khởi chạy Thực thi (Launch Commands)
- **Cấu hình dùng CPU:**
```bat
run_cpu.bat
```
- **Cấu hình dùng GPU:**
```bat
check_gpu_env.bat
run_gpu.bat
```

## 8. Những Điều Tuyệt Đối KHÔNG Làm (What Not To Do)
- **KHÔNG** cài đặt `paddlepaddle-gpu` vào `venv`.
- **KHÔNG** cài đặt `paddlepaddle` bản CPU vào ngược `.venv-gpu`.
- **KHÔNG** được sử dụng trình cài đặt toàn cục `pip` hệ thống (global pip).
- **KHÔNG** xóa bỏ môi trường CPU đang hoạt động trơn tru.
- **KHÔNG** đánh dấu (commit) thư mục nội bộ `.venv-gpu` lưu trữ vào máy chủ git.
- **KHÔNG** nên phỏng đoán chất lượng của bộ máy OCR là đã hoàn hảo khi chưa có các nâng cấp bộ lọc.

## 9. Các Cải tiến Tiếp theo Cần Nắm (Next Improvements)
- Cải thiện thuật toán lọc tách văn bản thô sau khi OCR (OCR text filtering).
- Phát triển thêm logic làm sạch các dải chữ nhiễu vụn vặt (clean one-character noise).
- Nâng cấp giao diện chương trình (GUI) để biểu đạt tình trạng hệ thống đang thực sự chạy trên card rời GPU.
- Khắc phục dứt điểm lời cảnh báo lúc tắt máy vòng lặp đa luồng `executor warning`.
- Bổ sung kịch bản kiểm thử tự động lặp lại (automated test) chuẩn hóa qua tập tin `test_en.mp4`.
- Lập tài liệu hóa toàn bộ tiến trình đóng gói và tái thiết môi trường `.venv-gpu`.
