import os
import pysrt
import logging
logger = logging.getLogger(__name__)

def parse_srt(file_path):
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"SRT file not found: {file_path}")
        
    encodings_to_try = ['utf-8-sig', 'utf-8', 'cp1258', 'latin-1']
    subs = None
    
    for encoding in encodings_to_try:
        try:
            subs = pysrt.open(file_path, encoding=encoding)
            # Check if it actually read something
            if len(subs) > 0:
                break
        except Exception:
            continue
            
    if subs is None or len(subs) == 0:
        raise ValueError(f"Could not parse SRT file or file is empty: {file_path}")

    items = []
    for sub in subs:
        text = sub.text.strip()
        if not text:
            continue
            
        start_ms = sub.start.ordinal
        end_ms = sub.end.ordinal
        
        if end_ms <= start_ms:
            logger.warning(f"Invalid timestamp in SRT (end <= start) at index {sub.index}. Skipping.")
            continue
            
        duration_ms = end_ms - start_ms
        
        items.append({
            "index": sub.index,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "duration_ms": duration_ms,
            "text": text
        })
        
    return items
