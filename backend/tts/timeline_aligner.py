import os
import shutil
from backend.tts.audio_utils import get_audio_duration_ms, change_audio_speed, trim_audio_to_duration
import logging
logger = logging.getLogger(__name__)

class TimelineAligner:
    def __init__(self, max_speed_ratio=1.15):
        self.max_speed_ratio = max(1.0, min(float(max_speed_ratio), 2.0))

    def align_audio(self, input_audio_path, output_audio_path, target_duration_ms):
        original_duration_ms = get_audio_duration_ms(input_audio_path)
        if original_duration_ms == 0:
            raise ValueError(f"Could not determine duration of {input_audio_path}")
            
        if original_duration_ms <= target_duration_ms:
            shutil.copy2(input_audio_path, output_audio_path)
            return {
                "final_path": output_audio_path,
                "original_duration_ms": original_duration_ms,
                "final_duration_ms": original_duration_ms,
                "speed_ratio": 1.0,
                "status": "padded",
                "warning": ""
            }
            
        speed_ratio = original_duration_ms / target_duration_ms
        warning = ""
        
        if speed_ratio <= self.max_speed_ratio:
            status = "speed_up"
            actual_ratio = speed_ratio
            change_audio_speed(input_audio_path, output_audio_path, actual_ratio)
            trim_audio_to_duration(output_audio_path, output_audio_path + ".tmp.wav", target_duration_ms)
            os.replace(output_audio_path + ".tmp.wav", output_audio_path)
            final_duration_ms = target_duration_ms
        else:
            status = "warning_too_long"
            actual_ratio = self.max_speed_ratio
            warning = (
                "Text too long for timeline. "
                f"Speed needed: {speed_ratio:.2f}x, "
                f"max allowed: {self.max_speed_ratio:.2f}x"
            )
            logger.warning(warning)
            
            change_audio_speed(input_audio_path, output_audio_path, actual_ratio)
            trim_audio_to_duration(output_audio_path, output_audio_path + ".tmp.wav", target_duration_ms)
            os.replace(output_audio_path + ".tmp.wav", output_audio_path)
            final_duration_ms = target_duration_ms
            
        return {
            "final_path": output_audio_path,
            "original_duration_ms": original_duration_ms,
            "final_duration_ms": final_duration_ms,
            "speed_ratio": actual_ratio,
            "status": status,
            "warning": warning
        }
