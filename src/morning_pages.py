"""モーニングページ1枚ごとの記録を作る(日報とは別の入れ物。dashboard の「モーニングページ」画面用)。

- ヘッダーの表(時間・場所・服装)は Claude を使わずに読む。文字数は本文から数える(ヘッダーの「文字数」は3割のページにしか無いため)。
- 作業日報(画面記録)の無い期間(DAILY_REPORT_START より前)は、そのページに書かれた「昨日のこと・今日の予定・気になったこと」を
  Claude で取り出す。日報のある期間は、予定と実績を日報の6節目で読めるので、ヘッダーだけにする。
- 本文そのものは送らない。取り出した短い箇条書きとヘッダーの値だけを送る。
"""

import datetime
import json
import os
import re

from src.claude_runner import run_claude
from src.drinking import RULES_VERSION as DRINKING_RULES_VERSION, judge_drinking
from src.report_paths import month_dir_name, report_files_by_date
from src.morning_page import page_body, page_path

# 作業日報(画面記録)の最初の日。これより前のページだけ、本文から取り出す
DAILY_REPORT_START = datetime.date(2025, 12, 23)
CACHE_DIR = os.path.join("cache", "morning_pages")  # Obsidian のページから取り出した結果の使い回し(成果物の outputs/ とは分ける)
# 1ページの所要時間がこれを超えるときは、ヘッダーの書き間違い（日付をまたぐなど）として使わない
MAX_MINUTES = 240
# 終了時刻を書き忘れた(「8:57 ~ 9:( m)」のような)ページの所要時間。開始時刻だけ残し、終了は不明のままにする
MISSING_END_MINUTES = 30
MAX_ITEMS = 16
MAX_ITEM_CHARS = 400
MAX_BODY_CHARS = 14000
# 服装の欄の品名・ブランドそれぞれの長さの上限
MAX_OUTFIT_CHARS = 100
OUTFIT_LAYERS = {"上": "top", "中": "middle", "下": "bottom"}
# 「中:- (-)」のように、着ていない段を埋める記号だけの値(半角・全角のハイフン、長音、ダッシュ)
OUTFIT_BLANK_RE = re.compile(r"[-－ー―‐–—]*")
# ヘッダーの習慣の欄(「◯日目」の累計)。欄の名前は時期で変わるので、別名をまとめて1つの習慣として読む
HABIT_LABELS = {
    "github_push": ("GitHub Push", "GitHub"),
    "news": ("News 検索", "Newsまとめ"),
    "english": ("英語学習", "英会話"),
    "reading": ("読書",),
    "electric": ("電気学習",),
    "workout": ("筋トレ",),
    "morning_page": ("モーニングページ",),
}

EXTRACT_PROMPT = """あなたは、本人が朝に書いた（話した）モーニングページ1枚から、書かれていることを整理するアシスタントです。
出力は次の3つの小見出しだけ。前置き・説明・コードブロックは書かない。日本語で、書かれていないことを推測で足さない。

### 昨日のこと
- 本文が振り返っている**前日の出来事**を、時間帯や場所が分かれば添えて **0〜8個** の箇条書きで。無ければ「- 記載なし」。

### 今日の予定
- 本文に書かれた**そのページの日にやるつもりのこと**を **0〜8個** の箇条書きで。無ければ「- 記載なし」。

### 気になったこと・考えたこと
- 気がかり・悩み・考えたことを **0〜5個**、各行の先頭に `[気がかり]` を付けて。無ければ「- 記載なし」。

# モーニングページの本文（{date}）

{body}
"""


def parse_header(text):
    """ヘッダーの表から (開始, 終了, 所要分, 場所) を読む。読めない値は None / 空文字。
    「時間」の欄が `10:00 ~ 10:02(2 m)<br>10:10 ~ 10:50(40 m)` のように複数の区間なら、開始は最初の区間、終了は最後の区間、
    所要分は区間の合計(2+40=42)。読めない区間は無視する。
    終了時刻が書かれていない(書きかけの)区間は、所要分を MISSING_END_MINUTES とみなす(終了は不明のまま)。
    「25:23 ~ 25:48」のように24時を超えた時刻(深夜の続きの書き方)は、翌日の同じ時刻(01:23)として読む。
    どれかの区間が MAX_MINUTES を超えるときは、書き間違いとして所要分だけ使わない(時刻は残す)。"""
    started = ended = minutes = None
    cell = re.search(r"\|\s*時間\s*\|([^|\n]*)", text)
    spans = []
    for part in re.split(r"<br\s*/?>", cell.group(1)) if cell else []:
        match = re.match(r"\s*(\d{1,2}):(\d{2})\s*~\s*(?:(\d{1,2}):(\d{2}))?", part)
        if not match:
            continue
        sh, sm = int(match.group(1)), int(match.group(2))
        if sh >= 48 or sm >= 60:
            continue
        start = f"{sh % 24:02d}:{sm:02d}"
        if match.group(3) is None:
            spans.append((start, None, MISSING_END_MINUTES))
            continue
        eh, em = int(match.group(3)), int(match.group(4))
        if eh >= 48 or em >= 60:
            continue
        span = ((eh * 60 + em) - (sh * 60 + sm)) % 1440
        spans.append((start, f"{eh % 24:02d}:{em:02d}", span if span <= MAX_MINUTES else None))
    if spans:
        started, ended = spans[0][0], spans[-1][1]
        minutes = None if any(span[2] is None for span in spans) else sum(span[2] for span in spans)
    place = re.search(r"\|\s*場所\s*\|\s*([^|]*?)\s*\|", text)
    return started, ended, minutes, place.group(1).strip() if place else ""


def parse_outfit(text):
    """ヘッダーの表の「服装」を、上・中・下の段ごとに品名とブランドに分けて読む。
    欄は `上:ストライプシャツ (UNIQLO)<br>中:Tシャツ (WHITESVILLE)<br>下:白デニム (UNIQLO)` の形(コロン・括弧は全角でもよい)。
    末尾の括弧の中をブランドとし、括弧が無ければブランドは空。欄・段が無ければどちらも空文字。
    「中:- (-)」「中:- ()」のように「-」だけの品名・ブランドも空にする(着ていない段。空欄と同じ扱い)。"""
    outfit = {layer: {"item": "", "brand": ""} for layer in OUTFIT_LAYERS.values()}
    cell = re.search(r"\|\s*服装\s*\|([^|\n]*)", text)
    for part in re.split(r"<br\s*/?>", cell.group(1)) if cell else []:
        match = re.match(r"\s*([上中下])\s*[:：]\s*(.*?)\s*$", part)
        if not match or not match.group(2):
            continue
        value = match.group(2)
        branded = re.fullmatch(r"(.*?)\s*[(（]\s*([^()（）]*?)\s*[)）]", value)
        item, brand = (_outfit_text(branded.group(1)), _outfit_text(branded.group(2))) if branded else (_outfit_text(value), "")
        outfit[OUTFIT_LAYERS[match.group(1)]] = {"item": item[:MAX_OUTFIT_CHARS], "brand": brand[:MAX_OUTFIT_CHARS]}
    return outfit


def parse_habits(text):
    """ヘッダーの表の習慣の欄を {habit: {"total": 累計, "streak": 連続日数 or None}} で読む。欄が無い習慣は含めない。
    欄は `907日目` や `0日目<br>(通算 105日目)`、`37日目 (roadmap)<br>(通算 47日目)` の形。
    「通算」があればそれが累計で、先頭の数は連続日数(streak)。無ければ先頭の数が累計(streak は None)。
    「その日にやったか」はここでは決めない(前後のページの累計の差で、dashboard が決める)。"""
    habits = {}
    for row in re.finditer(r"^\|\s*([^|\n]*?)\s*\|([^|\n]*)\|", text, flags=re.MULTILINE):
        label = re.sub(r"<br\s*/?>.*", "", row.group(1)).strip()
        key = next((k for k, names in HABIT_LABELS.items() if any(label.startswith(n) for n in names)), None)
        if key is None or key in habits:
            continue
        cell = row.group(2)
        first = re.match(r"\s*(\d[\d,]*)\s*日目", cell)
        total = re.search(r"通算\s*[-ー:：]?\s*(\d[\d,]*)\s*日目", cell)
        if total:
            habits[key] = {"total": int(total.group(1).replace(",", "")), "streak": int(first.group(1).replace(",", "")) if first else None}
        elif first:
            habits[key] = {"total": int(first.group(1).replace(",", "")), "streak": None}
    return habits


def _outfit_text(value):
    """服装の品名・ブランドの1つ。「-」だけなら空文字"""
    value = value.strip()
    return "" if OUTFIT_BLANK_RE.fullmatch(value) else value


def count_chars(text):
    """本文(URL だけの行を除く)の、空白を除いた文字数。本文が無ければ None。"""
    body = page_body(text, limit=10**7)
    return len(re.sub(r"\s+", "", body)) if body else None


def parse_extraction(response):
    """Claude の回答から (昨日のこと, 今日の予定, 気がかり) の箇条書きを取り出す。「記載なし」は除く。"""
    sections = {"yesterday": [], "plan": [], "notes": []}
    current = None
    for line in response.replace("\r\n", "\n").split("\n"):
        heading = re.match(r"^#{2,4}\s*(.*)$", line)
        if heading:
            title = heading.group(1)
            current = "yesterday" if "昨日" in title else "plan" if "予定" in title else "notes" if re.search(r"気にな|考え|気がかり", title) else None
            continue
        bullet = re.match(r"^\s*[-*・]\s+(.*\S)\s*$", line)
        if current and bullet:
            text = re.sub(r"^[\[［]気がかり[\]］]\s*", "", bullet.group(1)).strip()
            if text and not re.fullmatch(r"記載なし。?", text):
                sections[current].append(text[:MAX_ITEM_CHARS])
    return {key: items[:MAX_ITEMS] for key, items in sections.items()}


def extract_page(date, text, model=None):
    """そのページの本文から、昨日のこと・今日の予定・気がかりを Claude で取り出す。本文が無ければ空。"""
    body = page_body(text, limit=MAX_BODY_CHARS)
    if not body:
        return {"yesterday": [], "plan": [], "notes": []}
    return parse_extraction(run_claude(EXTRACT_PROMPT.replace("{date}", date.isoformat()).replace("{body}", body), model=model))


def is_frame_only(text):
    """時間・場所・本文のどれも書かれていない、枠(テンプレート)だけのページか。見出しの行は本文に数えない。"""
    started, ended, minutes, place = parse_header(text)
    if started or ended or minutes or place:
        return False
    return not re.sub(r"^#{1,6}.*$", "", page_body(text, limit=10**7), flags=re.MULTILINE).strip()


def build_outfit_only_record(date, text):
    """枠だけのページの記録。服装を書いていれば、服装だけを送る({outfitOnly: true})。書いていなければ None(書かなかった日)。
    枠の習慣の累計・文字数は、前の日のテンプレートの値が残っているだけなので送らない。"""
    outfit = parse_outfit(text)
    if not any(layer["item"] or layer["brand"] for layer in outfit.values()):
        return None
    return {"date": date.isoformat(), "outfitOnly": True, "outfit": outfit, "yesterday": [], "plan": [], "notes": [], "extracted": False}


def build_record(date, text, extraction=None):
    """dashboard へ送る1ページ分。extraction が None ならヘッダーだけ(extracted=False)。"""
    started, ended, minutes, place = parse_header(text)
    record = {
        "date": date.isoformat(), "startedAt": started, "endedAt": ended, "minutes": minutes, "place": place,
        "chars": count_chars(text), "outfit": parse_outfit(text), "habits": [{"key": k, **v} for k, v in parse_habits(text).items()],
        "yesterday": [], "plan": [], "notes": [], "extracted": extraction is not None,
    }
    if extraction is not None:
        record.update(extraction)
    return record


def cache_path(date, cache_dir=CACHE_DIR):
    return os.path.join(cache_dir, f"{date:%y%m}", f"{date.isoformat()}.json")


def load_cached(date, cache_dir=CACHE_DIR):
    try:
        with open(cache_path(date, cache_dir), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_cached(record, cache_dir=CACHE_DIR):
    path = os.path.join(cache_dir, month_dir_name(record["date"]), f"{record['date']}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)


def report_dates(output_dir="outputs"):
    """outputs/ にある日報の日付の集合(YYYY-MM-DD)。"""
    return set(report_files_by_date(output_dir))


def lacks_report(date, reports):
    """日報のある期間(最初の日〜最新の日報)なのに、その日の日報が無い日か。
    画面ログが無かった日(旅行中など)は日報が作られず、予定と実績を日報の6節目で読めないので、本文から取り出す。
    最新の日報より後の日(これから日報を作る日)は、あとで日報ができるので含めない。"""
    return bool(reports) and DAILY_REPORT_START <= date and date.isoformat() <= max(reports) and date.isoformat() not in reports


def needs_extraction(date, header_only=False, extract_all=False, reports=frozenset()):
    """Claude で取り出すページか。日報のある日は、予定と実績を日報の6節目で読めるのでヘッダーだけ。日報が無い日は本文から取り出す。"""
    return not header_only and (extract_all or date < DAILY_REPORT_START or lacks_report(date, reports))


def make_record(date, base_dir, *, header_only=False, extract_all=False, force=False, model=None, cache_dir=CACHE_DIR, ask_drinking=True, overrides=None):
    """1ページ分の記録を作る(取り出し済みのキャッシュがあれば、取り出しはやり直さない)。ページが無ければ None。"""
    path = page_path(base_dir, date)
    if not os.path.exists(path):
        return None
    want = needs_extraction(date, header_only, extract_all, report_dates())
    cached = load_cached(date, cache_dir)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # 枠だけのページ(時間・場所・本文が空): 服装があれば服装だけ送り、無ければ書かなかった日として扱う(Claude も使わない)
    if is_frame_only(text):
        record = build_outfit_only_record(date, text)
        if record is None:
            return None
        drinking, judged = _drinking_for(date, base_dir, cached, force=force, ask=ask_drinking, model=model, overrides=overrides)
        if drinking is not None:
            record["drinking"] = drinking
        save_cached(_with_judgement(record, judged), cache_dir)
        return record
    # ページ無しの飲酒だけの記録(make_drinking_only_record)を保存した日は、"extracted" が無い
    if cached and not force and cached.get("extracted"):
        # 取り出し(Claude)の結果だけを使い回し、ヘッダーは毎回読み直す(あとで足した服装などを反映する)
        extraction = {key: cached[key] for key in ("yesterday", "plan", "notes")}
    elif want:
        extraction = extract_page(date, text, model=model)
    else:
        extraction = None
    record = build_record(date, text, extraction)
    drinking, judged = _drinking_for(date, base_dir, cached, force=force, ask=ask_drinking, model=model, overrides=overrides)
    if drinking is not None:
        record["drinking"] = drinking
    save_cached(_with_judgement(record, judged), cache_dir)
    return record


OVERRIDES_PATH = os.path.join(CACHE_DIR, "drinking_overrides.json")


def load_overrides(path=OVERRIDES_PATH):
    """手で決めた飲酒日 {YYYY-MM-DD: {"status": "yes"|"no", "note": 文字列}}。判定より優先する。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_override(date, status, note="", path=OVERRIDES_PATH):
    overrides = load_overrides(path)
    overrides[date.isoformat()] = {"status": status, "note": note}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(overrides.items())), f, ensure_ascii=False, indent=1)


def make_drinking_only_record(date, base_dir, *, force=False, ask=True, model=None, cache_dir=CACHE_DIR, overrides=None):
    """その日のページが無い日の飲酒の記録 {"date", "pageWritten": False, "drinking"}。翌朝のページ(または手で決めた値)が無ければ None。
    モーニングページを書かなかった日でも、翌朝のページに前日の飲酒が書かれていることがある。"""
    path = page_path(base_dir, date)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        # 枠だけで服装も無いページは、書かなかった日と同じに扱う
        if not (is_frame_only(text) and build_outfit_only_record(date, text) is None):
            return None
    drinking, judged = _drinking_for(date, base_dir, load_cached(date, cache_dir), force=force, ask=ask, model=model, overrides=overrides)
    if drinking is None:
        return None
    record = {"date": date.isoformat(), "pageWritten": False, "drinking": drinking}
    if judged is not None:
        save_cached(_with_judgement(record, judged), cache_dir)
    return record


def _with_judgement(record, judged):
    """キャッシュに保存する形。飲酒は判定の結果だけを入れ、手で決めた値(override)は入れない。
    override を入れると、drinking_overrides.json から消しても、キャッシュの手の値が判定として使われ続けるため。"""
    saved = {key: value for key, value in record.items() if key != "drinking"}
    if judged is not None:
        saved.update(drinking=judged, drinkingRules=DRINKING_RULES_VERSION)
    return saved


def _cached_judgement(cached, force):
    """保存済みの判定のうち、今の規則の版で判定したもの。手で決めた値(以前の版はキャッシュに入れていた)は使わない。"""
    if force or not cached or cached.get("drinkingRules") != DRINKING_RULES_VERSION:
        return None
    drinking = cached.get("drinking")
    return drinking if drinking and not drinking.get("manual") else None


def _drinking_for(date, base_dir, cached, *, force, ask, model, overrides=None):
    """date の飲酒を (送る値, 判定の結果) で返す。手で決めた値があれば、送る値はそれ(判定の結果は保存済みのものだけ)。
    判定は翌朝のページから行い、判定済みの結果は使い回す。翌朝のページが無ければ判定の結果は None。"""
    overrides = load_overrides() if overrides is None else overrides
    judged = _cached_judgement(cached, force)
    override = overrides.get(date.isoformat())
    if override is not None:
        return {**override, "manual": True}, judged  # dashboard は manual: true を、画面から手で直した値として保存する
    if judged is not None:
        return judged, judged
    next_day = date + datetime.timedelta(days=1)
    path = page_path(base_dir, next_day)
    next_text = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            next_text = f.read()
    judged = judge_drinking(date, next_day, next_text, model=model, ask=ask)
    return judged, judged
