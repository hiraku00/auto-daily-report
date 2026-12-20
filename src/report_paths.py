"""日報(daily_report_YYYY-MM-DD.md)の置き場所。outputs/daily/YYMM/ の年月フォルダに入れる(例: 2026-12-20 → outputs/daily/2612/)。
weekly・morning_pages も outputs/ の下で種類別に分け、その中を年月フォルダにする。

月が変わると、保存のときにフォルダを自動で作る。"""
import os
import re

REPORT_FILE_RE = re.compile(r"^daily_report_(\d{4}-\d{2}-\d{2})\.md$")
DAILY_SUBDIR = "daily"
MONTH_DIR_RE = re.compile(r"^\d{4}$")


def report_filename(date):
    return f"daily_report_{date.isoformat()}.md"


def report_path(date, output_dir="outputs"):
    return os.path.join(output_dir, DAILY_SUBDIR, f"{date:%y%m}", report_filename(date))


def month_dir_name(date_str):
    """'2026-12-20' → '2612'。"""
    return f"{date_str[2:4]}{date_str[5:7]}"


def log_path(date_str, log_dir="logs"):
    """作業ログ。logs/YYMM/daily_log_YYYY-MM-DD.jsonl。"""
    return os.path.join(log_dir, month_dir_name(date_str), f"daily_log_{date_str}.jsonl")


def report_files_by_date(output_dir="outputs"):
    """年月フォルダの中にある日報を {YYYY-MM-DD: パス} で返す。"""
    found = {}
    daily_dir = os.path.join(output_dir, DAILY_SUBDIR)
    try:
        names = os.listdir(daily_dir)
    except FileNotFoundError:
        return found
    for sub in names:
        directory = os.path.join(daily_dir, sub)
        if MONTH_DIR_RE.match(sub) and os.path.isdir(directory):
            for name in os.listdir(directory):
                match = REPORT_FILE_RE.match(name)
                if match:
                    found[match.group(1)] = os.path.join(directory, name)
    return found
