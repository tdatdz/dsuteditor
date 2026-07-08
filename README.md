# I'm Dsut - Video Editor v2.2.0

Tai lieu nay dung de cai va chay du an tren may moi. Muc tieu cua project la
uu tien tai nguyen nam trong thu muc app, khong phu thuoc vao repo dev ben
ngoai may.

## 1. Chon cach cai

### Cach A - Ban portable/thuong mai cho nguoi dung cuoi

Neu da dong goi dung, may khach khong can cai Python hay FFmpeg rieng.
Thu muc app phai co du cac thanh phan sau:

- `ImDsut.exe` hoac `I'm Dsut.exe` neu da build exe.
- `run.bat` neu chay bang source/runtime Python di kem.
- `ffmpeg/bin/ffmpeg.exe`
- `ffmpeg/bin/ffprobe.exe`
- `backend/models/V5/`
- `models/.paddlex/`
- `models/tts/`
- `runtime/tts/piper_runtime.py`
- `runtime/tts/.venv/` hoac `venv/` co san package TTS.
- `.env.example`; file `.env` chi can khi dung Gemini/AI.

Chay app:

```bat
run.bat
```

`run.bat` se tu uu tien exe neu tim thay. Neu khong co exe, no se chay
`venv/Scripts/python.exe gui.py`.

### Cach B - Cai tu source tren may moi

Dung cach nay khi clone/copy source va muon chay bang Python.

Yeu cau:

- Windows 10/11 64-bit.
- Python 3.11.x 64-bit.
- Ket noi internet lan dau de cai package bang pip.
- Dung luong trong khuyen nghi: toi thieu 8-15 GB.

Cai moi:

```bat
cd /d <project-root>
py -3.11 -m venv venv
venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
venv\Scripts\python.exe -m pip install -r requirements.txt
```

Cai runtime NghiTTS rieng trong app:

```bat
venv\Scripts\python.exe -m venv runtime\tts\.venv
runtime\tts\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
runtime\tts\.venv\Scripts\python.exe -m pip install -r runtime\tts\requirements.txt
```

Neu khong tao `runtime/tts/.venv`, app van co the dung `venv` cua project,
nhung ban thuong mai nen tach runtime TTS rieng de de dong goi va kiem soat.

Chay app:

```bat
run.bat
```

## 2. Tai nguyen bat buoc phai co trong app

### FFmpeg

Bat buoc co:

```text
ffmpeg/bin/ffmpeg.exe
ffmpeg/bin/ffprobe.exe
```

Khong nen bat nguoi dung cai FFmpeg global. Code da uu tien FFmpeg trong app.

### OCR/Paddle models

Bat buoc co de OCR local:

```text
backend/models/V5/
models/.paddlex/
```

Hien project da co cache/model local. Khi dong goi, khong duoc bo qua hai thu
muc nay neu muon may khach chay offline on dinh.

### VideoSubFinder

Bat buoc co neu dung luong Video OCR/SubFinder:

```text
backend/subfinder/windows/VideoSubFinderWXW.exe
backend/subfinder/windows/*.dll
backend/subfinder/windows/settings/
```

Khong xoa thu muc `backend/subfinder/windows`.

### NghiTTS local

Bat buoc co neu dung TTS local/offline:

```text
models/tts/vi/*.onnx
models/tts/vi/*.onnx.json
runtime/tts/piper_runtime.py
runtime/tts/.venv/
```

Them giong moi bang cach copy cap file:

```text
models/tts/<lang>/<voice>.onnx
models/tts/<lang>/<voice>.onnx.json
```

Trong do `<lang>` nen la `vi`, `en`, hoac `id` theo cau truc hien tai.

## 3. Cau hinh `.env`

Copy file mau:

```bat
copy .env.example .env
```

Neu chi dung OCR local, render local, NghiTTS local thi co the khong can key.
Neu dung cac tinh nang AI/Gemini thi phai dien:

```text
GEMINI_API_KEY=your_key_here
```

Khong commit file `.env` that co key.

## 4. Tinh nang online/optional

- Gemini AI/OCR/dich thong minh: can internet va `GEMINI_API_KEY`.
- Edge TTS: can internet va package `edge-tts`; khong phai TTS offline.
- VieNeu: hien la optional. Chi hien trong UI khi package/runtime duoc bundle
  trong app, vi du `runtime/tts/vieneu`.
- GPU: optional. Ban CPU mac dinh dung `requirements.txt`.

## 5. GPU runtime optional

Ban GPU khong nen cai lan vao `venv` CPU dang dung on dinh. Tao moi:

```bat
py -3.11 -m venv .venv-gpu
.venv-gpu\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.venv-gpu\Scripts\python.exe -m pip install -r requirements_gpu_runtime.txt
```

Sau do cai `paddlepaddle-gpu` dung CUDA cua may theo tai lieu Paddle chinh
thuc. Khong cai bua mot ban GPU khac CUDA, vi co the lam OCR loi hoac crash.

DirectML optional:

```bat
.venv-gpu\Scripts\python.exe -m pip install -r requirements_directml.txt
```

## 6. Lenh kiem tra sau khi cai

Kiem tra import package chinh:

```bat
venv\Scripts\python.exe -X utf8 -c "import PySide6, cv2, paddleocr, edge_tts, requests, chardet; print('runtime ok')"
```

Kiem tra FFmpeg trong app:

```bat
ffmpeg\bin\ffmpeg.exe -version
ffmpeg\bin\ffprobe.exe -version
```

Kiem tra NghiTTS runtime:

```bat
runtime\tts\.venv\Scripts\python.exe -X utf8 runtime\tts\piper_runtime.py --check-runtime
```

Neu dung fallback project `venv` cho TTS:

```bat
venv\Scripts\python.exe -X utf8 runtime\tts\piper_runtime.py --check-runtime
```

Kiem tra GUI smoke:

```bat
set IMDSUT_SMOKE_TEST=1
run.bat
set IMDSUT_SMOKE_TEST=
```

## 7. Cac loi thuong gap

### `Khong tim thay Python trong venv`

Chua tao `venv` hoac copy thieu thu muc `venv`. Tao lai:

```bat
py -3.11 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

### `thieu piper-tts/onnxruntime`

Chua cai runtime TTS:

```bat
runtime\tts\.venv\Scripts\python.exe -m pip install -r runtime\tts\requirements.txt
```

### OCR tu tai model hoac loi model tren may khach

Kiem tra da copy du:

```text
backend/models/V5/
models/.paddlex/
```

Voi ban thuong mai/offline, khong nen de may khach tu tai model lan dau.

### Gemini bao thieu key

Tao `.env` tu `.env.example` va dien `GEMINI_API_KEY`.

### Edge TTS khong tao duoc audio

Edge TTS la dich vu online. Kiem tra internet, proxy, firewall. Neu can offline,
dung NghiTTS local.

## 8. Checklist truoc khi dua sang may moi

- Da co `venv/` hoac exe portable.
- Da co `ffmpeg/bin/ffmpeg.exe` va `ffprobe.exe`.
- Da co `backend/models/V5/`.
- Da co `models/.paddlex/`.
- Da co `models/tts/` va it nhat mot cap `.onnx` + `.onnx.json`.
- Da co `runtime/tts/piper_runtime.py`.
- Da co `runtime/tts/.venv/` neu dong goi TTS tach rieng.
- Da tao `.env` neu can Gemini.
- Da test mot video OCR.
- Da test mot job NghiTTS.
- Da test tren may sach khong cai global Python/FFmpeg/repo dev.
