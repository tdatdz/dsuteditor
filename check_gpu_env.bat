@echo off
cd /d D:\dat\appGITHUB\video-subtitle-extractor
set PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True
.venv-gpu\Scripts\python.exe -c "import paddle; print('paddle', paddle.__version__); print('compiled_with_cuda=', paddle.device.is_compiled_with_cuda()); print('device_count=', paddle.device.cuda.device_count() if paddle.device.is_compiled_with_cuda() else 0); paddle.utils.run_check()"
pause
