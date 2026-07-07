import os
import asyncio
import edge_tts
from backend.tts.provider_base import TTSProvider
import logging
import time
logger = logging.getLogger(__name__)

class EdgeTTSProvider(TTSProvider):
    def synthesize(
        self,
        text,
        output_path,
        voice="vi-VN-HoaiMyNeural",
        rate="+0%",
        volume="+0%",
        pitch="+0Hz",
    ):
        if not text:
            raise ValueError("Text cannot be empty")
            
        async def _synthesize():
            try:
                communicate = edge_tts.Communicate(
                    text,
                    voice,
                    rate=rate,
                    volume=volume,
                    pitch=pitch,
                )
                await communicate.save(output_path)
            except edge_tts.exceptions.NoAudioReceived:
                raise ValueError(f"No audio received from edge-tts for voice {voice}")
            except Exception as e:
                raise Exception(f"EdgeTTS failed: {str(e)}")

        last_error = None
        for attempt in range(3):
            try:
                asyncio.run(_synthesize())
                last_error = None
                break
            except Exception as e:
                last_error = e
                logger.warning(
                    "EdgeTTS attempt %s/3 failed: %s", attempt + 1, e
                )
                if attempt < 2:
                    time.sleep(0.6 * (attempt + 1))
        if last_error is not None:
            logger.error(f"Failed to synthesize TTS: {last_error}")
            raise last_error
            
        if not os.path.exists(output_path):
            raise FileNotFoundError(f"Failed to generate TTS audio at {output_path}")
            
        return output_path
