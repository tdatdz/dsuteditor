# Build and Release Guide

This document describes how to package the Subtitle-OCR project into a portable Windows application.

## Prerequisites
1. Windows 10/11
2. A working Python virtual environment (`venv` for CPU, `.venv-gpu` for GPU)
3. Installed dependencies (see `requirements.txt`)

## Bundling FFmpeg
Before building, ensure that FFmpeg is bundled locally:
1. Run `python build/download_ffmpeg.py`
2. This will download and extract FFmpeg to `ffmpeg/bin/ffmpeg.exe`.
3. The packaged app will automatically prepend this local path to the system `PATH` so users do not need to install FFmpeg globally.

## Models
The application relies on PaddleOCR models. These models are automatically downloaded to `models/.paddlex` during the first run in development mode.
Before packaging, run the application once in development mode and perform a sample extraction to ensure all required models are cached locally.
The PyInstaller script will automatically bundle the `models/` directory.

## Building CPU Release
To build the CPU-only portable release:
1. Open Command Prompt in the project root.
2. Run `build\build_cpu.bat`.
3. The build script will use `PyInstaller` in `--onedir` mode to compile the application.
4. Once completed, the output will be available in `build\dist\SubtitleOCR`.

## Building GPU Release
*(Note: GPU build script `build_gpu.bat` should be created similarly, targeting `.venv-gpu` instead of `venv`)*
1. Ensure your `.venv-gpu` is healthy and contains `paddlepaddle-gpu`.
2. Run `build_gpu.bat` (to be created).
3. The GPU package will be much larger due to CUDA DLLs.

## Post-Build Steps
After the build is complete:
1. Test the `.exe` in the `build/dist/SubtitleOCR` folder.
2. Ensure that it successfully runs the GUI.
3. Zip the folder and distribute it.
