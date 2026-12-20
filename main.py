import time
import datetime
import json
import os
import sys

# Ensure src is in sys.path
sys.path.append(os.path.join(os.path.dirname(__file__), "src"))

from src.report_paths import log_path
from src.ocr_utils import get_screen_text
from src.app_utils import get_active_window_info

LOG_DIR = "logs"

def ensure_log_dir():
    if not os.path.exists(LOG_DIR):
        os.makedirs(LOG_DIR)

def get_log_filename():
    date_str = datetime.datetime.now().strftime("%Y-%m-%d")
    return log_path(date_str, LOG_DIR)

def append_log(app_name, text):
    filename = get_log_filename()
    os.makedirs(os.path.dirname(filename), exist_ok=True)  # 月が変わったら年月フォルダを作る
    
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    
    # Simple deduplication or cleanup could be added here
    # For now, we save everything as requested, but maybe truncate very long text
    text_summary = text.replace("\n", " ")[:500] # Limit to 500 chars for summary column

    log_entry = {
        'timestamp': timestamp,
        'app_name': app_name,
        'text_summary': text_summary
    }

    with open(filename, 'a', encoding='utf-8') as f:
        json.dump(log_entry, f, ensure_ascii=False)
        f.write('\n')
    
    print(f"[{timestamp}] Saved log for {app_name}")


INTERVAL_SECONDS = 60


def capture_once():
    """画面を1回読み、テキストがあればログに追記する。"""
    app_name = get_active_window_info()
    text = get_screen_text()
    if text.strip():  # Only log if there is text
        append_log(app_name, text)
    else:
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] No text detected in {app_name}")


def main_loop(sleep=time.sleep):
    print("Starting Auto Daily Report Tool...")
    print("Press Ctrl+C to stop.")
    ensure_log_dir()

    try:
        while True:
            # 1回の失敗(画面の読み取り・ファイルの書き込みなど)で常駐を止めず、次の回で続ける
            try:
                capture_once()
            except Exception as e:
                print(f"\n[{datetime.datetime.now().strftime('%H:%M:%S')}] An unexpected error occurred: {e}（次の回で続けます）")
            sleep(INTERVAL_SECONDS)
    except KeyboardInterrupt:
        print("\nStopping tool.")
        sys.exit(0)


if __name__ == "__main__":
    main_loop()
