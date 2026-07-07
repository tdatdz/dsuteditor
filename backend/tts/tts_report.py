import os
import json
from datetime import datetime

def generate_report(data, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    
    json_path = os.path.join(output_dir, "tts_report.json")
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        
    txt_path = os.path.join(output_dir, "tts_report.txt")
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write("TTS Lồng tiếng Report\n")
        f.write("="*30 + "\n")
        f.write(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"SRT Path: {data.get('srt_path', '')}\n")
        f.write(f"Video Path: {data.get('video_path', 'None')}\n")
        f.write(f"Total subtitles: {data.get('total_items', 0)}\n")
        f.write(f"Warnings: {data.get('warning_count', 0)}\n\n")
        
        for item in data.get('items', []):
            if item.get('warning'):
                f.write(f"[WARNING] #{item.get('index')} {item.get('start_ms')}ms --> {item.get('end_ms')}ms\n")
                f.write(f"Warning: {item.get('warning')}\n")
                f.write(f"Text: {item.get('text')}\n")
                f.write("-"*30 + "\n")
                
    return json_path, txt_path
