import os
import sys
import argparse

app_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, app_root)

os.environ.setdefault('PADDLEX_HOME', os.path.join(app_root, 'models', '.paddlex'))
# Prepend bundled FFmpeg to PATH so it finds it when running scripts
BUNDLED_FFMPEG = os.path.join(app_root, 'ffmpeg', 'bin')
if os.path.exists(BUNDLED_FFMPEG):
    os.environ['PATH'] = BUNDLED_FFMPEG + os.pathsep + os.environ.get('PATH', '')

from backend.tts.srt_tts_job import SrtTTSJob

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--srt', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--voice', default='vi-VN-HoaiMyNeural')
    parser.add_argument('--video', default=None)
    
    args = parser.parse_args()
    
    print(f"Starting test for SRT: {args.srt}")
    
    def cb(progress, text):
        print(f"[{progress}%] {text}")
        
    job = SrtTTSJob(
        srt_path=args.srt,
        output_dir=args.out,
        video_path=args.video,
        voice=args.voice,
        keep_original_audio=False,
        progress_callback=cb
    )
    
    result = job.run()
    print("Done!")
    print("Voice output:", result['voice_path'])

if __name__ == "__main__":
    main()
