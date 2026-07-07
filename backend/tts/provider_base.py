from abc import ABC, abstractmethod

class TTSProvider(ABC):
    @abstractmethod
    def synthesize(self, text, output_path, voice, **kwargs):
        """
        Synthesize text to audio file.
        :param text: Text to synthesize
        :param output_path: Output audio file path (wav or mp3)
        :param voice: Voice name
        :return: output_path
        """
        pass
