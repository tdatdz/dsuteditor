[简体中文](README_zh.md) | English

<p align="center"><img src="https://github.com/YaoFANGUK/video-subtitle-extractor/raw/main/design/icon_1024.png" alt="VSE Logo" width="128"/></p>

## Project Introduction

![License](https://img.shields.io/badge/License-Apache%202-red.svg)
![python version](https://img.shields.io/badge/Python-3.12+-blue.svg)
![support os](https://img.shields.io/badge/OS-Windows/macOS/Linux-green.svg)

Video-subtitle-extractor (VSE) is a software tool designed to extract hard-coded subtitles from videos into external subtitle files (SRT format).
The main features include:

- Extracting keyframes from videos
- Detecting the position of text within video frames
- Recognizing the text content within video frames
- Filtering out text in non-subtitle regions
- Removing watermarks, channel logo text, and original hard-coded video subtitles. Can be used in conjunction with: [video-subtitle-remover (VSR)](https://github.com/YaoFANGUK/video-subtitle-remover/tree/main)
- Removing duplicate subtitle lines and generating SRT/TXT files
- Supporting **batch extraction** of video subtitles
- Multilingual support: Supports subtitle extraction for **87 languages**, including **Simplified Chinese (bilingual Chinese/English)**, **Traditional Chinese**, **English**, **Japanese**, **Korean**, **Vietnamese**, **Arabic**, **French**, **German**, **Russian**, **Spanish**, **Portuguese**, **Italian**, etc.
- Multiple extraction modes:
  - **Fast**: (Recommended) Uses a lightweight model for quick subtitle extraction. May miss a small amount of subtitles and have minor typos.
  - **Auto**: (Recommended) Automatically determines the model. Uses a lightweight model on CPU and an accurate model on GPU. Subtitle extraction is slower, may miss a small amount of subtitles, but has almost no typos.
  - **Accurate**: (Not Recommended) Uses an accurate model with frame-by-frame detection on GPU. Does not miss subtitles and has almost no typos, but the speed is **very slow**.

> Please prioritize using the Fast/Auto mode. Only use the Accurate mode if the first two modes result in significant subtitle loss.

<p style="text-align:center;"><img src="design/demo.png" alt="demo.png"/></p>

**Project Highlights**:

- Utilizes local OCR recognition. No need to set up or call any APIs, and no need to connect to online OCR services like Baidu or Alibaba to complete text recognition locally.
- Supports GPU acceleration, which provides higher accuracy and faster extraction speeds.

**Instructions for Use**:

- For any usage questions, please join our QQ groups for discussion: 210150985 (Full), 806152575 (Full), 816881808 (Full), 295894827
- Click [Open] to select a video file, adjust the subtitle region, and click [Run].
  - Single file extraction: Select a **single** video when opening files.
  - **Batch extraction**: Select **multiple** videos when opening files, ensuring that the resolution and subtitle region of each video are consistent.

- Removing watermark text/replacing specific text:
  > If there is specific text in the video that needs to be deleted or replaced, you can edit the `backend/configs/typoMap.json` file to add the content you want to replace or remove.

```json
{
  "l'm": "I'm",
  "l just": "I just",
  "Let'sqo": "Let's go",
  "Iife": "life",
  "威筋": "威胁",
  "性感荷官在线发牌": ""
}
```

> This will replace all occurrences of "威筋" in the text with "威胁" and delete all occurrences of "性感荷官在线发牌".

- **Do not include Chinese characters or spaces** in the video or program paths, otherwise, unknown errors may occur!!!

> For example, the following paths for storing videos and code are invalid:
>
> D:\下载\vse\运行程序.exe (Path contains Chinese characters)
>
> E:\study\kaoyan\sanshang youya.mp4 (Path contains spaces)

- Directly download the compressed package, extract it, and run it. If it fails to run, try following the tutorial below to install the conda environment from the source code and run it.

**Download Link**: <a href="https://github.com/YaoFANGUK/video-subtitle-extractor/releases"> Release </a>

> **Please submit any improvement suggestions in ISSUES and DISCUSSION**

> NVIDIA provides a list of computing capabilities for various GPU models. You can refer to the link: [CUDA GPUs](https://developer.nvidia.com/cuda-gpus) to see which CUDA version is suitable for your GPU.

> NVIDIA RTX 50 series graphics cards require CUDA 12.8.0 or higher, but Paddle 3.3.1 does not support it yet. Therefore, it is recommended to use the universal DirectML version.

**Recognition Mode Selection Guide**:
| Mode Name | GPU | OCR Model Size | Subtitle Detection Engine | Notes |
|-----------|-----|----------------|---------------------------|-------|
| Fast | Yes/No | Mini | VideoSubFinder | |
| Auto | Yes | Large | VideoSubFinder | Recommended |
| Auto | No | Mini | VideoSubFinder | Recommended |
| Accurate | Yes/No | Large | VSE | Very slow |

> The subtitle detection engine under Windows/Linux/MacOS is VideoSubFinder.

## Demonstration

- GUI Version: [Click to view the installation and execution tutorial for the GPU version source code 👈](https://www.bilibili.com/video/bv11L4y1Y7Tj)

<p style="text-align:center;"><img src="https://github.com/YaoFANGUK/video-subtitle-extractor/raw/main/design/demo.gif" alt="demo.gif"/></p>

## Source Code Usage Instructions

#### 1. Install Python

Please ensure you have Python 3.12+ installed.

- Windows users can go to the [Python Official Website](https://www.python.org/downloads/windows/) to download and install Python.
- MacOS users can install using Homebrew:
  ```shell
  brew install python@3.12
  ```
- Linux users can install using a package manager, such as Ubuntu/Debian:
  ```shell
  sudo apt update && sudo apt install python3.12 python3.12-venv python3.12-dev
  ```

#### 2. Install Dependencies

Please use a virtual environment to manage project dependencies to avoid conflicts with the system environment.

(1) Create and activate a virtual environment

```shell
python -m venv videoEnv
```

- Windows:

```shell
videoEnv\Scripts\activate
```

- MacOS/Linux:

```shell
source videoEnv/bin/activate
```

#### 3. Navigate to the Project Directory

Switch to the directory where the source code is located:

```shell
cd <Source Code Directory>
```

> For example: If your source code is placed in the tools folder on drive D, and the source code folder is named video-subtitle-extractor, enter:
>
> ```shell
> cd D:/tools/video-subtitle-extractor-main
> ```

#### 4. Install the Appropriate Runtime Environment

This project supports four execution modes: CUDA (NVIDIA GPU acceleration), CPU (no GPU), DirectML (AMD, Intel, etc. GPU/APU acceleration), and ONNX.

##### (1) CUDA (For NVIDIA Graphics Card Users)

> Please ensure your NVIDIA graphics card driver supports the selected CUDA version.

- Recommended CUDA 11.8, corresponding to cuDNN 8.6.0.

- Install CUDA:
  - Windows: [CUDA 11.8 Download](https://developer.download.nvidia.com/compute/cuda/11.8.0/local_installers/cuda_11.8.0_522.06_windows.exe)
  - Linux:
    ```shell
    wget https://developer.download.nvidia.com/compute/cuda/11.8.0/local_installers/cuda_11.8.0_520.61.05_linux.run
    sudo sh cuda_11.8.0_520.61.05_linux.run
    ```
  - MacOS does not support CUDA.

- Install cuDNN (CUDA 11.8 corresponds to cuDNN 8.6.0):
  - [Windows cuDNN 8.6.0 Download](https://developer.download.nvidia.cn/compute/redist/cudnn/v8.6.0/local_installers/11.8/cudnn-windows-x86_64-8.6.0.163_cuda11-archive.zip)
  - [Linux cuDNN 8.6.0 Download](https://developer.download.nvidia.cn/compute/redist/cudnn/v8.6.0/local_installers/11.8/cudnn-linux-x86_64-8.6.0.163_cuda11-archive.tar.xz)
  - Please refer to the official NVIDIA documentation for installation instructions.

- Install PaddlePaddle GPU Version (CUDA 11.8):
  ```shell
  pip install paddlepaddle-gpu==3.3.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu118/
  pip install -r requirements.txt
  ```

##### (2) DirectML (For AMD, Intel, etc. GPU/APU Acceleration Card Users)

- Applicable to AMD/NVIDIA/Intel GPUs on Windows devices.
- Install ONNX Runtime DirectML version:
  ```shell
  pip install paddlepaddle==3.3.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
  pip install -r requirements.txt
  pip install -r requirements_directml.txt
  ```

##### (3) ONNX (Suitable for acceleration environments like macOS, AMD ROCm, etc. The basic environment is the same as the DirectML method, untested!)

- Please do not submit Issues if deploying using this method.
- Applicable to AMD/Metal GPU/Apple Silicon GPU on Linux or macOS devices.
- Install ONNX Runtime DirectML version:

  ```shell
  pip install paddlepaddle==3.3.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
  pip install -r requirements.txt

  # Read the documentation https://onnxruntime.ai/docs/execution-providers/
  # Choose the appropriate execution backend according to your device, and modify the dependencies in requirements_directml.txt to fit your environment.

  # For example:
  # requirements_coreml.txt
  #   paddle2onnx==1.3.1
  #   onnxruntime-coreml==1.13.1

  pip install -r requirements_coreml.txt
  ```

##### (4) CPU Execution (No GPU Acceleration)

- Applicable when there is no GPU or you do not wish to use a GPU.
- Directly install the CPU version of PaddlePaddle:
  ```shell
  pip install paddlepaddle==3.3.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
  pip install -r requirements.txt
  ```

#### 5. Run the Program

- Run the Graphical User Interface (GUI) version:

```shell
python gui.py
```

- Run the Command Line Interface (CLI) version:

```shell
python ./backend/main.py
```

## Common Questions and Solutions

#### 1. Program is not running properly/No results/CUDA and cuDNN issues

Solution: Install the corresponding CUDA and cuDNN based on your graphics card model and driver version.

#### 2. 7z file extraction error

Solution: Upgrade the 7-Zip extraction program to the latest version.

## Sponsorship

<img src="https://github.com/YaoFANGUK/video-subtitle-extractor/raw/main/design/sponsor.png" width="600">
