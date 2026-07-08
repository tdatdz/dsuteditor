import os
import time
from backend.tts.srt_parser import parse_srt
from backend.tts.provider_edge import EdgeTTSProvider
from backend.tts.provider_nghitts import NghiTTSProvider
from backend.tts.provider_vieneu import VieNeuTTSProvider
from backend.tts.timeline_aligner import TimelineAligner
from backend.tts.audio_utils import (
    concat_audio_files,
    merge_voice_with_video,
    create_silence_wav,
    pad_audio_to_duration,
    trim_audio_silence,
)
from backend.tts.tts_report import generate_report
from backend.services.video_metadata_service import probe_video
import logging
from backend.tts.audio_utils import get_audio_duration_ms
from backend.services.gemini_tts_optimizer import (
    rewrite_line_for_measured_duration,
)
from backend.services.subtitle_service import SubtitleEntry, write_srt
logger = logging.getLogger(__name__)


class TTSCancelled(RuntimeError):
    pass


class SrtTTSJob:
    def __init__(
        self,
        srt_path,
        output_dir,
        video_path=None,
        voice="vi-VN-HoaiMyNeural",
        provider="edge",
        keep_original_audio=False,
        progress_callback=None,
        max_speed_ratio=1.15,
        smart_timing=False,
        speech_rate=0,
        borrow_gap_ms=600,
        pitch=0,
        volume=0,
        original_audio_volume=18,
        cancel_check=None,
    ):
        self.srt_path = srt_path
        self.output_dir = output_dir
        self.video_path = video_path
        self.voice = voice
        self.provider_name = provider or "edge"
        self.keep_original_audio = keep_original_audio
        self.progress_callback = progress_callback
        self.smart_timing = smart_timing
        self.speech_rate = int(speech_rate)
        self.borrow_gap_ms = max(0, int(borrow_gap_ms))
        self.pitch = int(pitch)
        self.volume = int(volume)
        self.original_audio_volume = max(
            0.0, min(1.0, float(original_audio_volume) / 100.0)
        )
        self.cancel_check = cancel_check
        
        self.provider = self._create_provider(self.provider_name)
        self.aligner = TimelineAligner(max_speed_ratio)
        self.work_dir = os.path.join(output_dir, f"temp_tts_{int(time.time())}")

    @staticmethod
    def _create_provider(provider_name: str):
        if provider_name == "nghitts":
            return NghiTTSProvider()
        if provider_name == "vieneu":
            return VieNeuTTSProvider()
        return EdgeTTSProvider()

    def _check_cancelled(self):
        if self.cancel_check:
            try:
                self.cancel_check()
            except Exception as exc:
                raise TTSCancelled(str(exc) or "Đã dừng TTS.") from exc

    def run(self):
        self._check_cancelled()
        if self.progress_callback: self.progress_callback(0, "Parsing SRT")
        items = parse_srt(self.srt_path)
        total_items = len(items)
        if total_items == 0:
            raise ValueError("No valid subtitles found in SRT")
            
        os.makedirs(self.work_dir, exist_ok=True)
        
        report_data = {
            "srt_path": self.srt_path,
            "video_path": self.video_path,
            "total_items": total_items,
            "warning_count": 0,
            "items": []
        }
        
        audio_sequence = []
        current_timeline_ms = 0
        video_duration_ms = (
            round(probe_video(self.video_path).duration * 1000)
            if self.video_path and os.path.exists(self.video_path)
            else None
        )
        
        for i, item in enumerate(items):
            self._check_cancelled()
            next_start_ms = (
                items[i + 1]["start_ms"]
                if i + 1 < total_items
                else min(
                    video_duration_ms or item["end_ms"] + self.borrow_gap_ms,
                    item["end_ms"] + self.borrow_gap_ms,
                )
            )
            available_until_next = max(
                item["duration_ms"], next_start_ms - item["start_ms"]
            )
            target_duration_ms = min(
                available_until_next,
                item["duration_ms"] + self.borrow_gap_ms,
            )
            item_progress = 5 + int((i / total_items) * 75)
            if self.progress_callback:
                self.progress_callback(
                    item_progress, f"Đang tạo giọng {i+1}/{total_items}"
                )
            
            gap = item["start_ms"] - current_timeline_ms
            if gap > 0:
                silence_path = os.path.join(self.work_dir, f"gap_{i}.wav")
                create_silence_wav(gap, silence_path)
                audio_sequence.append(silence_path)
            elif gap < 0:
                warning = f"Overlap detected before index {item['index']}. Expected {current_timeline_ms}, got {item['start_ms']}"
                logger.warning(warning)
                item["warning"] = warning
                report_data["warning_count"] += 1
                
            raw_tts_path = os.path.join(self.work_dir, f"raw_{i}.wav")
            try:
                self._check_cancelled()
                self._synthesize(item["text"], raw_tts_path)
                self._check_cancelled()
                if self.smart_timing:
                    for rewrite_attempt in range(2):
                        self._check_cancelled()
                        measured = get_audio_duration_ms(raw_tts_path)
                        if measured <= target_duration_ms * self.aligner.max_speed_ratio:
                            break
                        rewritten = rewrite_line_for_measured_duration(
                            item["text"],
                            target_duration_ms,
                            measured,
                            self.aligner.max_speed_ratio,
                            cancel_check=self._check_cancelled,
                        )
                        if not rewritten or rewritten == item["text"]:
                            break
                        item["original_text"] = item.get(
                            "original_text", item["text"]
                        )
                        item["text"] = rewritten
                        self._synthesize(item["text"], raw_tts_path)
                        self._check_cancelled()
                        if self.progress_callback:
                            self.progress_callback(
                                item_progress,
                                f"AI rút gọn lại câu {i+1} "
                                f"(lần {rewrite_attempt+1})",
                            )
            except TTSCancelled:
                raise
            except Exception as e:
                logger.error(f"TTS failed for {item['index']}: {e}")
                create_silence_wav(item["duration_ms"], raw_tts_path)
                item["warning"] = str(item.get("warning", "")) + f" TTS failed: {e}"
                report_data["warning_count"] += 1

            if self.progress_callback:
                self.progress_callback(
                    5 + int(((i + 0.5) / total_items) * 75),
                    f"Đang khớp timeline {i+1}/{total_items}",
                )
            
            aligned_path = os.path.join(self.work_dir, f"aligned_{i}.wav")
            self._check_cancelled()
            align_result = self.aligner.align_audio(
                raw_tts_path, aligned_path, target_duration_ms
            )
            
            if align_result["warning"]:
                item["warning"] = str(item.get("warning", "")) + " " + align_result["warning"]
                report_data["warning_count"] += 1
                
            audio_sequence.append(align_result["final_path"])
            
            shortfall = (
                target_duration_ms - align_result["final_duration_ms"]
            )
            if shortfall > 0:
                silence_pad_path = os.path.join(self.work_dir, f"pad_{i}.wav")
                create_silence_wav(shortfall, silence_pad_path)
                audio_sequence.append(silence_pad_path)
                
            current_timeline_ms = item["start_ms"] + target_duration_ms
            
            item.update({
                "target_duration_ms": target_duration_ms,
                "original_duration_ms": align_result["original_duration_ms"],
                "final_duration_ms": align_result["final_duration_ms"] + (shortfall if shortfall > 0 else 0),
                "speed_ratio": align_result["speed_ratio"],
                "status": align_result["status"],
            })
            report_data["items"].append(item)

        final_script_path = os.path.join(
            self.output_dir, "tts_final_script.srt"
        )
        write_srt(
            [
                SubtitleEntry(
                    item["start_ms"] / 1000,
                    item["end_ms"] / 1000,
                    item["text"],
                )
                for item in items
            ],
            final_script_path,
        )
        report_data["final_script_path"] = final_script_path

        # Keep the dubbed audio stream alive until the actual end of the video.
        # Without this pad, players report an audio track that stops at the last
        # subtitle (132.8 s in the supplied 195.6 s sample).
        if self.video_path and os.path.exists(self.video_path):
            if video_duration_ms > current_timeline_ms:
                tail_path = os.path.join(self.work_dir, "tail_silence.wav")
                create_silence_wav(
                    video_duration_ms - current_timeline_ms, tail_path
                )
                audio_sequence.append(tail_path)
                current_timeline_ms = video_duration_ms
            report_data["video_duration_ms"] = video_duration_ms

        self._check_cancelled()
        if self.progress_callback: self.progress_callback(85, "Concatenating audio")
        voice_only_path = os.path.join(self.output_dir, "voice_only.wav")
        concat_audio_files(audio_sequence, voice_only_path)
        self._check_cancelled()
        if video_duration_ms:
            exact_voice_path = os.path.join(
                self.work_dir, "voice_video_duration.wav"
            )
            pad_audio_to_duration(
                voice_only_path, exact_voice_path, video_duration_ms
            )
            os.replace(exact_voice_path, voice_only_path)
        report_data["output_voice_path"] = voice_only_path
        
        output_video_path = None
        if self.video_path and os.path.exists(self.video_path):
            if self.progress_callback: self.progress_callback(95, "Merging with video")
            output_video_path = os.path.join(self.output_dir, "video_with_tts.mp4")
            self._check_cancelled()
            merge_voice_with_video(
                self.video_path,
                voice_only_path,
                output_video_path,
                self.keep_original_audio,
                original_volume=self.original_audio_volume,
            )
            report_data["output_video_path"] = output_video_path
            
        self._check_cancelled()
        if self.progress_callback: self.progress_callback(98, "Generating report")
        generate_report(report_data, self.output_dir)
        
        try:
            import shutil
            shutil.rmtree(self.work_dir, ignore_errors=True)
        except Exception:
            pass
        if hasattr(self.provider, "close"):
            self.provider.close()
            
        if self.progress_callback: self.progress_callback(100, "Done")
        
        return {
            "voice_path": voice_only_path,
            "video_path": output_video_path,
            "final_script_path": final_script_path,
            "report_data": report_data
        }

    def _synthesize(self, text, output_path):
        rate = f"{self.speech_rate:+d}%"
        pitch = f"{self.pitch:+d}Hz"
        volume = f"{self.volume:+d}%"
        downloaded_path = output_path + ".download"
        self.provider.synthesize(
            text,
            downloaded_path,
            self.voice,
            rate=rate,
            volume=volume,
            pitch=pitch,
        )
        trimmed_path = output_path + ".trimmed.wav"
        trim_audio_silence(downloaded_path, trimmed_path)
        os.replace(trimmed_path, output_path)
        try:
            os.remove(downloaded_path)
        except OSError:
            pass
        return output_path
