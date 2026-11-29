"""モーニングページから、ある日(D)に酒を飲んだかを判定する。

D 日のことは、翌朝(D+1)のページの本文・サマリに「昨日」の話として書かれる。そこで D+1 のページから、酒に関わる語を含む文だけを抜き出す。
- 語を含む文が無ければ、飲んでいない(no)。Claude は使わない。
- 含む文があれば、その文だけを Claude に渡して「D 日に飲んだか」を判定させる。言い切れないときは no。
- D+1 のページが無い日は判定しない(None。飲んでいない日には数えない)。
"""

import re

from src.claude_runner import run_claude
from src.morning_page import RETRO_RE, heading_date_matches, level2_sections

DRINK_RE = re.compile(
    r"飲酒|お酒|酒|飲み会|飲み屋|飲みに|飲み放題|居酒屋|二次会|打ち上げ|酔|アルコール|ジョッキ|パブ|ハッピーアワー|ビール|ワイン|ハイボール|晩酌|焼酎|日本酒|チューハイ|酎ハイ|サワー|ウイスキー|ウィスキー|カクテル|乾杯|二日酔い|"
    r"Chang|Leo(?![A-Za-z])|Singha|シンハ|チャーン|レオビア|beer|wine",
    re.IGNORECASE,
)
MAX_SENTENCES = 20
# 語を含む文の前後に付ける文の数(飲んだことは、語の無い次の文に書かれることがある)
CONTEXT_BEFORE = 0
CONTEXT_AFTER = 1
MAX_SENTENCE_CHARS = 300
# 判定の規則の版。語の一覧などを変えたら上げる(保存済みの判定のうち、古い版のものは判定し直す)
RULES_VERSION = 5
MAX_NOTE_CHARS = 100
HEADER_ROW_RE = re.compile(r"^\s*\|")

DRINKING_PROMPT = """次は、モーニングページ（翌朝の {next_date} に書いたもの）のうち、酒に関わる語を含む文と、その前後の文です。
**{date}（{weekday}曜日）の1日**に酒を飲んだかを判定してください。文は {next_date} の朝に話したものです。「今日」は {next_date}（{date} の翌日）で、その日の予定・飲み会は {date} の飲酒ではありません。「昨日」は {date} です。「月曜」「火曜」などは {next_date} から見た曜日で読み替えてください。ほかの日の飲酒は無視します。

- {date} に酒を飲んだ、または飲み会・飲みに参加した（行った・乾杯した）と読めるなら yes。飲んだ量や種類が書かれていなくても、参加した事実があれば yes。
- 二日酔い・「飲酒の影響で朝が遅れた」は、その朝の前日の飲酒の手がかりです。{next_date} の朝の二日酔いは {date} の飲酒の手がかりですが、{date} の朝の二日酔いは {date} の飲酒ではありません（その前日の話）。
- 次のどれかだけなら no: 飲まなかったと書かれている、飲む予定・誘われた・店を探した・調べただけ、料理・店のメニューや候補として酒の名前を挙げただけ（「昼生ビール」とランチの候補を並べているなど）、{date} 以外の日の話、酒屋や料理に使う酒、本当に何も読み取れない。
- 出力は次の2行だけ。前置き・説明は書かない。

判定: yes または no
メモ: yes のときだけ、何をどれくらい飲んだかを30字以内で。no のときは空

# 文

{sentences}
"""


def drink_sentences(text):
    """ページから、酒に関わる語を含む文と、その前後の文(「少し遅れて到着。結局は22:30くらいまでは飲んでいた」のように、
    語の無い文に飲んだことが書かれるため)を、重複なしで返す。表のヘッダー行は除く。"""
    found = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if HEADER_ROW_RE.match(line):
            continue
        sentences = [x.strip().lstrip("-*・ ") for x in re.split(r"(?<=[。！？!?])", line) if x.strip().lstrip("-*・ ")]
        for index, sentence in enumerate(sentences):
            match = DRINK_RE.search(sentence)
            if not match:
                continue
            for near in range(max(0, index - CONTEXT_BEFORE), min(len(sentences), index + CONTEXT_AFTER + 1)):
                text_part = _window(sentences[near], match.start() if near == index else 0)
                if text_part not in found:
                    found.append(text_part)
    return found[:MAX_SENTENCES]


def _window(sentence, at):
    """長い文(音声を文字にした本文は句点が少ない)は、語の前後を残して切る。"""
    if len(sentence) <= MAX_SENTENCE_CHARS:
        return sentence
    start = max(0, min(at - MAX_SENTENCE_CHARS // 2, len(sentence) - MAX_SENTENCE_CHARS))
    return sentence[start : start + MAX_SENTENCE_CHARS]


def parse_drinking(response):
    """Claude の回答から {"status", "note"} を読む。yes と読めなければ no。"""
    verdict = re.search(r"判定\s*[:：]\s*(yes|no)", response, flags=re.IGNORECASE)
    if not verdict or verdict.group(1).lower() != "yes":
        return {"status": "no", "note": ""}
    note = re.search(r"メモ\s*[:：]\s*(.*)", response)
    return {"status": "yes", "note": (note.group(1).strip() if note else "")[:MAX_NOTE_CHARS]}


def retro_text(date, text):
    """翌朝のページに整理された「昨日（M/D）の振り返り」の節があれば、その本文だけを返す(2026-09-05 以降のページ)。無ければ None。
    節の見出しの日付が date でないとき(前の日にページを書かなかったなど)は、date の話ではないので空文字を返す。"""
    for title, body in level2_sections(text):
        if RETRO_RE.search(title) and body:
            return body if heading_date_matches(title, date) else ""
    return None


def _ask(date, next_date, sentences, model):
    prompt = DRINKING_PROMPT.replace("{weekday}", "月火水木金土日"[date.weekday()]).replace("{date}", date.isoformat()).replace("{next_date}", next_date.isoformat())
    prompt = prompt.replace("{sentences}", "\n".join(f"- {s}" for s in sentences))
    return parse_drinking(run_claude(prompt, model=model))


def judge_drinking(date, next_date, next_text, model=None, ask=True):
    """date(D 日)の飲酒を、翌朝のページの本文 next_text から判定する。

    next_text が None(翌朝のページが無い)なら None。語を含む文が無ければ no。
    あるのに ask=False(Claude を使わない実行)なら、決められないので None。
    整理された「昨日の振り返り」の節があるページは、まずその節だけを見る(予定・候補・二日酔いの話が混ざらない)。
    節に飲んだ記述が無いときは、整理で落ちたことがあるので、本文の語を含む文も見て判定する。"""
    if next_text is None:
        return None
    retro = retro_text(date, next_text)
    stages = [drink_sentences(next_text)] if retro is None else [drink_sentences(retro), drink_sentences(next_text)]
    if retro == "":  # 見出しの日付が違う(date の話ではない)
        stages = [[]]
    if not any(stages):
        return {"status": "no", "note": ""}
    if not ask:
        return None
    for sentences in stages:
        if sentences:
            result = _ask(date, next_date, sentences, model)
            if result["status"] == "yes":
                return result
    return {"status": "no", "note": ""}
