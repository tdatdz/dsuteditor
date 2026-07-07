import os
from PySide6.QtCore import QThread, Signal
from backend.tts.srt_tts_job import SrtTTSJob
from backend.services.gemini_tts_optimizer import optimize_srt_for_tts

class TTSWorker(QThread):
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    
    def __init__(
        self,
        srt_path,
        output_dir,
        video_path=None,
        voice="vi-VN-HoaiMyNeural",
        provider="edge",
        keep_original_audio=False,
        max_speed_ratio=1.15,
        smart_timing=False,
        speech_rate=0,
        borrow_gap_ms=600,
        pitch=0,
        volume=0,
        original_audio_volume=18,
    ):
        super().__init__()
        self.srt_path = srt_path
        self.output_dir = output_dir
        self.video_path = video_path
        self.voice = voice
        self.provider = provider
        self.keep_original_audio = keep_original_audio
        self.max_speed_ratio = max_speed_ratio
        self.smart_timing = smart_timing
        self.speech_rate = speech_rate
        self.borrow_gap_ms = borrow_gap_ms
        self.pitch = pitch
        self.volume = volume
        self.original_audio_volume = original_audio_volume
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def _check_cancelled(self):
        if self._cancelled:
            raise RuntimeError("Đã dừng TTS.")
        
    def run(self):
        try:
            def cb(progress, text):
                self._check_cancelled()
                self.progress_signal.emit(progress, text)

            srt_path = self.srt_path
            optimized_srt_path = None
            self._check_cancelled()
            if self.smart_timing:
                self.progress_signal.emit(
                    2,
                    "AI đang tối ưu câu ở nhịp tự nhiên, trần 18,2 ký tự/giây",
                )
                optimized_srt_path = os.path.join(
                    self.output_dir, "tts_timeline_optimized.srt"
                )
                srt_path = optimize_srt_for_tts(
                    self.srt_path,
                    optimized_srt_path,
                    cancel_check=self._check_cancelled,
                )

            self._check_cancelled()
            job = SrtTTSJob(
                srt_path,
                self.output_dir, 
                self.video_path, 
                self.voice, 
                self.provider,
                self.keep_original_audio, 
                cb,
                self.max_speed_ratio,
                self.smart_timing,
                self.speech_rate,
                self.borrow_gap_ms,
                self.pitch,
                self.volume,
                self.original_audio_volume,
                self._check_cancelled,
            )
            result = job.run()
            result["optimized_srt_path"] = optimized_srt_path
            self.finished_signal.emit(True, "Thành công", result)
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.finished_signal.emit(False, str(e), {})
