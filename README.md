# Subtitle-OCR — Video Subtitle Extractor

## 1. Tổng quan (Overview)
Ứng dụng máy tính (Desktop App) dùng để trích xuất phụ đề cứng từ video. 
Ứng dụng sử dụng công nghệ nhận dạng ký tự quang học (OCR) để phát hiện và trích xuất văn bản từ các khung hình video.
Hệ thống hiện tại hỗ trợ chế độ chạy bằng CPU (CPU mode) và chế độ tăng tốc bằng GPU (GPU mode) được cách ly độc lập. Chế độ GPU không được cài đè lên môi trường CPU chính để đảm bảo tính ổn định tối đa.

## 2. Các tính năng chính (Key Features)
- Trích xuất phụ đề cứng (hardcoded subtitles) trực tiếp từ video.
- Xuất kết quả dưới định dạng `.srt` hoặc các tệp văn bản tùy thuộc vào hành vi ứng dụng.
- Hỗ trợ nhiều chế độ trích xuất như Nhanh (Fast) / Tự động (Auto) / Chính xác (Accurate).
- Chế độ Chính xác (Accurate) có thể chạy trên GPU nếu được khởi chạy thông qua môi trường ảo `.venv-gpu`.
- Tùy chọn đồng bộ hóa âm thanh/dòng thời gian (thông qua thư mục `backend/sushi`).
- Giao diện đồ họa (GUI) hiện đại được xây dựng dựa trên PySide6 và qfluentwidgets.

## 3. Kiến trúc dự án (Architecture)
```text
gui.py
ui/
backend/
  main.py
  config.py
  tools/
    ocr.py
    hardware_accelerator.py
    paddle_model_config.py
  sushi/
test/
```
- **gui.py**: Tệp tin khởi chạy ứng dụng (Entry point), chứa giao diện đồ họa chính.
- **ui/**: Lớp giao diện người dùng (GUI layer).
- **backend/**: Lớp xử lý nghiệp vụ, quản lý thuật toán và quá trình trích xuất.
  - **main.py**: Quản lý toàn bộ quá trình chạy trích xuất dữ liệu (pipeline).
  - **config.py**: Chứa các biến và lớp cấu hình toàn cục.
  - **tools/ocr.py**: Lớp thực thi OCR (chịu trách nhiệm khởi tạo và chạy PaddleOCR).
  - **tools/hardware_accelerator.py**: Lớp phát hiện phần cứng (kiểm tra CUDA một cách an toàn thông qua tiến trình con).
  - **tools/paddle_model_config.py**: Lớp cấu hình mô hình học sâu.
  - **sushi/**: Lớp đồng bộ âm thanh tùy chọn.
- **test/**: Chứa các tệp và video hỗ trợ quá trình kiểm thử.

## 4. Thiết kế CPU và GPU (CPU vs GPU Design)
Dự án được thiết kế để tách biệt hoàn toàn môi trường CPU và GPU nhằm tránh các xung đột gói cài đặt (dependency conflicts):
- Môi trường CPU nằm ở thư mục: `venv`
- Môi trường GPU nằm ở thư mục: `.venv-gpu`
- Môi trường CPU sử dụng gói `paddlepaddle`.
- Môi trường GPU sử dụng gói `paddlepaddle-gpu`.
- **Tuyệt đối KHÔNG** cài đặt lẫn lộn các gói GPU vào môi trường CPU `venv` hoặc ngược lại. Việc trộn lẫn hai phiên bản này có thể phá vỡ hệ thống.

## 5. Bắt đầu nhanh với CPU (Quick Start — CPU)
Khởi chạy ứng dụng thông qua script dành riêng cho CPU:
```bat
run_cpu.bat
```
Hoặc khởi chạy trực tiếp bằng trình thông dịch python:
```bat
venv\Scripts\python.exe gui.py
```

## 6. Bắt đầu nhanh với GPU (Quick Start — GPU)
Khởi chạy thông qua tập lệnh kiểm tra và chạy GPU:
```bat
check_gpu_env.bat
run_gpu.bat
```
- Chế độ GPU bắt buộc phải được kích hoạt thông qua thư mục môi trường `.venv-gpu`.
- Chế độ Chính xác (Accurate) là lộ trình được tối ưu hóa để tận dụng GPU OCR.
- Luôn kiểm tra GPU bằng lệnh `check_gpu_env.bat` trước khi thực hiện xuất trích. Môi trường GPU hợp lệ chỉ khi trả về các kết quả sau:
  - `compiled_with_cuda=True`
  - `device_count>=1`
  - Hàm `paddle.utils.run_check()` chạy thành công không có lỗi.

## 7. Môi trường đã xác minh (Verified Environment)
- Hệ điều hành: Windows
- Python 3.11.6 (đã được xác minh hoàn toàn phù hợp qua quá trình chạy nội bộ)
- PaddlePaddle / PaddlePaddle-GPU phiên bản 3.3.1 (đã xác minh cục bộ)
- Vượt qua bài kiểm tra GPU với NVIDIA RTX 2060 6GB
- Bắt buộc phải cài đặt FFmpeg và đảm bảo thư mục bin đã được thêm vào PATH
> **Lưu ý:** Tệp README từ tác giả gốc có thể yêu cầu phiên bản Python 3.12+, nhưng branch và bản setup hiện tại đã được chứng nhận hoạt động cực kỳ ổn định trên Python 3.11.6.

## 8. Hướng dẫn cài đặt (Installation Notes)
- Chỉ sử dụng môi trường ảo hóa cục bộ (local venvs). Tuyệt đối **không bao giờ** cài đặt thông qua `pip` của môi trường toàn cục.
- **Thiết lập môi trường CPU:**
```bat
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```
- **Thiết lập môi trường GPU:**
Sử dụng tệp `requirements_gpu_runtime.txt` (đã được cấu hình đặc biệt nhằm loại bỏ gói `paddlepaddle` bản CPU). Lưu ý rằng mức độ tương thích của các kiến trúc CUDA và Paddle có thể biến thiên tùy thuộc vào hệ thống của từng máy tính.

## 9. Cấu hình GPU (GPU Setup Notes)
- Môi trường `.venv-gpu` được cách ly tuyệt đối với hệ thống bên ngoài.
- `requirements_gpu_runtime.txt` cam kết loại trừ phiên bản `paddlepaddle` bằng CPU.
- Đoạn mã cài đặt Paddle GPU tham khảo:
```bat
.venv-gpu\Scripts\python.exe -m pip install "paddlepaddle-gpu==3.3.1" -i https://www.paddlepaddle.org.cn/packages/stable/cu118/
```
- Bước xác minh (Verify):
```bat
.venv-gpu\Scripts\python.exe -c "import paddle; print(paddle.device.is_compiled_with_cuda()); print(paddle.device.cuda.device_count())"
```

## 10. Chạy bài kiểm thử (Running Tests)
- Kiểm thử bao gồm test import cơ sở trên CPU và kiểm tra tính khả dụng phần cứng trên GPU.
- Đường dẫn video mẫu kiểm thử: `test\test_en.mp4`
- Tệp đầu ra mong đợi: `test\test_en.srt`
> **Lưu ý:** Xin thành thực thông báo rằng văn bản đầu ra hiện tại có thể chứa các ký tự nhiễu rác ảnh hưởng từ quá trình bắt hình ảnh. Mặc dù bộ xử lý OCR GPU chạy trơn tru, bộ lọc hậu xử lý (OCR post-filtering) của dự án sẽ cần được hoàn thiện thêm.

## 11. Các vấn đề đã biết và Hạn chế (Known Issues / Limitations)
- Khả năng xử lý GPU của PaddleOCR rất kén phiên bản CUDA và Paddle được cài đặt trên từng thiết bị cụ thể.
- Đừng cài đặt gói CPU và GPU chung vào cùng một thư mục `venv`.
- Văn bản sau xử lý có thể vẫn dính ký tự lạ (noisy artifacts) cần được chỉnh sửa cải thiện bằng bộ lọc.
- Trình điều khiển console của Windows có thể gây nên lỗi mã hóa (Unicode print issues) nếu không được bắt lỗi cẩn thận.
- Quá trình đóng ứng dụng có thể văng cảnh báo vô hại về vòng đời tiến trình: `RuntimeError: cannot schedule new futures after interpreter shutdown`. Đây là nhiệm vụ cần theo dõi thêm (TODO).
- Việc xử lý video kích thước lớn sẽ đòi hỏi tiêu tốn nhiều thời gian và dung lượng VRAM tương ứng.
- Chế độ Chính xác (Accurate) xử lý sâu, tiêu hao năng lượng nhưng lại là giải pháp phù hợp nhất khi đẩy công việc xuống GPU.

## 12. Xử lý sự cố (Troubleshooting)
- **GUI khởi động chậm:** Thường do quá trình khởi chạy trực tiếp module `paddle` hoặc kiểm tra phần cứng. Đã được khắc phục hoàn toàn bằng cơ chế nạp tải chậm (lazy import).
- **Crash do lỗi import Paddle:** Quá trình tải gói phụ thuộc thất bại.
- **`compiled_with_cuda=False`:** Hệ thống đang chạy bằng CPU thay vì GPU do thiết lập gói cài đặt không tương thích bản CUDA.
- **`device_count=0`:** Driver GPU không tương thích, hoặc thư viện Paddle không nhận diện được card đồ hoạ NVIDIA.
- **Lỗi thiếu FFmpeg:** Không trích xuất được khung hình video từ bước khởi tạo.
- **Trình giả lập ảo/Cài nhầm:** Việc sử dụng global Python pip sẽ dẫn đến hàng loạt lỗi phát sinh.
- **Không sinh tệp đầu ra:** Lỗi ở pipeline hoặc ứng dụng gặp crash giữa chừng.
- **Nhiễu kết quả (Noisy OCR result):** Do model chưa nhận diện sạch văn bản.
- **GPU không hiện trên `nvidia-smi`:** Quá trình khởi chạy đang bỏ qua GPU hoặc bản thân module `paddle` không thể nạp kernel CUDA.

## 13. Nguyên tắc Phát triển Dành cho Chuyên Gia (Development Rules)
- Chế độ hoạt động cốt lõi bằng CPU tuyệt đối không được làm ảnh hưởng/ngưng trệ (must not be broken).
- Tuyệt đối không cài trộn lẫn (mix) các bản cài `paddlepaddle` CPU/GPU.
- Bắt buộc luôn dùng rõ ràng đường dẫn gọi trình thông dịch Python (explicit Python path).
- Chạy lệnh `pip check` để truy soát cấu trúc tệp tin.
- Luôn thử nghiệm việc lazy load các mô-đun hạng nặng.
- Không đưa bất kỳ môi trường cài đặt nội bộ ảo (virtual environments) lên kho lưu trữ trực tuyến (commit).
- Không commit các file phụ đề `.srt` rác nếu không cố tình dùng làm file hệ tiêu chuẩn (fixture).
- Nên dùng các đoạn video kích cỡ nhỏ để rà soát lỗi thay vì chạy cả băng video dài.

## 14. Bỏ qua tệp tin Git (Git Ignore / Repository Hygiene)
- Các cấu trúc lưu trữ `venv/` và `.venv-gpu/` tuyệt đối bị bỏ qua (ignored).
- Bất kỳ bộ nhớ cấu hình, kho tải tạm bộ đệm (cache folders) không được quyền đưa lên server lưu trữ.
- Các file sinh ra mặc định phải bị chặn trong `.gitignore`.

## 15. Quy trình Đề xuất (Suggested Workflow)
```text
1. Run CPU app
2. Verify CPU extraction
3. Check GPU env
4. Run GPU app
5. Select Accurate mode
6. Test on small video
7. Only then test larger videos
```

## 16. Giấy phép và Nguồn mở (License / Upstream Credit)
Dự án áp dụng theo quy chuẩn Apache License 2.0 (từ kho tàng upstream YaoFANGUK/video-subtitle-extractor).
