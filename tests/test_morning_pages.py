import argparse
import datetime
import json
import os
import sys

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import morning_pages
from src import morning_pages as mp

D = datetime.date

OLD_PAGE = """|   |   |
|---|---|
|時間|09:53 ~ 10:31(38 min)|
|場所|自宅（槻木）|
|モーニングページ|598日目|
|文字数||
> [!info] https://example.com/count

## 本文 :
昨日の22時くらいに帰ってきた。今日は洗濯物を干す。
[https://example.com/a](https://example.com/a)
ちょっと気になることがある。
"""


def write_page(base, date, text, month=None):
    folder = base / f"{date:%Y}" / (month or f"{date:%m}")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{date:%d}.md").write_text(text, encoding="utf-8")


def test_page_path_uses_english_months_for_old_folders_and_numbers_for_2026(tmp_path):
    write_page(tmp_path, D(2024, 4, 15), OLD_PAGE, month="Apr")
    write_page(tmp_path, D(2026, 2, 3), OLD_PAGE)
    assert mp.page_path(str(tmp_path), D(2024, 4, 15)).endswith("2024/Apr/15.md")
    assert mp.page_path(str(tmp_path), D(2026, 2, 3)).endswith("2026/02/03.md")
    # どちらも無い日は、存在しないパスを返す（呼び出し側が exists で判定する）
    assert not os.path.exists(mp.page_path(str(tmp_path), D(2024, 4, 16)))


def test_header_reads_time_and_place_and_drops_outliers():
    assert mp.parse_header(OLD_PAGE) == ("09:53", "10:31", 38, "自宅（槻木）")
    # 日付をまたいだような長い所要時間は、書き間違いとして使わない（時刻は残す）
    assert mp.parse_header("|時間|23:50 ~ 18:10 (x)|\n|場所|ホテル|\n") == ("23:50", "18:10", None, "ホテル")
    # 2026年の「9:( m)」のような壊れた欄は、読めない
    # 終了時刻を書き忘れたページは、開始時刻だけ読み、所要分は30分とみなす
    assert mp.parse_header("|時間|8:57 ~ 9:( m)|\n") == ("08:57", None, 30, "")
    assert mp.parse_header("|時間|8:57 ~ |\n") == ("08:57", None, 30, "")
    assert mp.parse_header("本文だけ") == (None, None, None, "")
    # 24時を超えた時刻は翌日の同じ時刻として読む(25:23 → 01:23)。所要分は書かれた時刻の差
    assert mp.parse_header("| 時間 | 25:23 ~ 25:48(23 min) |") == ("01:23", "01:48", 25, "")
    assert mp.parse_header("|時間|25:50 ~ 26:13(23 min)|") == ("01:50", "02:13", 23, "")
    assert mp.parse_header("|時間|25:10 ~ 25:( min)|") == ("01:10", None, 30, "")
    assert mp.parse_header("|時間|23:50 ~ 24:10(20 min)|") == ("23:50", "00:10", 20, "")
    # 複数の区間は、最初の開始・最後の終了・所要分の合計（2+40=42）。読めない区間は無視する
    assert mp.parse_header("| 時間 | 10:00 ~ 10:02(2 m)<br>10:10 ~ 10:50(40 m) |\n| 場所 | Focus3 |\n") == ("10:00", "10:50", 42, "Focus3")
    assert mp.parse_header("|時間|15:35 ~ 15:50(15 min) <br>16:06 ~ 16:21(15 min)|") == ("15:35", "16:21", 30, "")
    assert mp.parse_header("| 時間 | 10:36 ~ 10:56(20 m)<br>11: ~ 11:( m) |") == ("10:36", "10:56", 20, "")


def test_chars_count_the_body_without_url_lines_or_spaces():
    chars = mp.count_chars(OLD_PAGE)
    assert chars == len("昨日の22時くらいに帰ってきた。今日は洗濯物を干す。ちょっと気になることがある。")
    # 2023〜2025年の見出し「## 本文 :」でも、本文の前のヘッダーの表は数えない（上の assert が 40 字ちょうどであること）
    assert mp.count_chars("|時間|08:00 ~ 08:30|\n") is not None  # 見出しが無いページは全体を本文として数える


def test_extraction_drops_no_entry_marks_and_the_concern_prefix():
    response = "### 昨日のこと\n- 22時ごろに帰宅した\n- 記載なし\n\n### 今日の予定\n- 洗濯物を干す\n\n### 気になったこと・考えたこと\n- [気がかり] 木漏れ日のメタファー\n- 記載なし。\n"
    assert mp.parse_extraction(response) == {"yesterday": ["22時ごろに帰宅した"], "plan": ["洗濯物を干す"], "notes": ["木漏れ日のメタファー"]}
    assert mp.parse_extraction("### 昨日のこと\n- 記載なし\n") == {"yesterday": [], "plan": [], "notes": []}
    long = "あ" * 1000
    assert len(mp.parse_extraction(f"### 今日の予定\n- {long}\n")["plan"][0]) == mp.MAX_ITEM_CHARS


def test_only_pages_before_the_daily_reports_are_extracted():
    assert mp.needs_extraction(D(2025, 12, 22))
    assert not mp.needs_extraction(D(2025, 12, 23))
    assert not mp.needs_extraction(D(2024, 4, 15), header_only=True)
    assert mp.needs_extraction(D(2026, 3, 1), extract_all=True)


EMPTY_LAYER = {"item": "", "brand": ""}


def test_outfit_splits_each_layer_into_item_and_brand():
    page = "| 場所 | Sky Lounge2 |\n| 服装 | 上:ストライプシャツ (UNIQLO)<br>中:Tシャツ (WHITESVILLE)<br>下:白デニム (UNIQLO) |\n| 文字数 | |\n"
    assert mp.parse_outfit(page) == {
        "top": {"item": "ストライプシャツ", "brand": "UNIQLO"},
        "middle": {"item": "Tシャツ", "brand": "WHITESVILLE"},
        "bottom": {"item": "白デニム", "brand": "UNIQLO"},
    }
    # 全角のコロン・括弧、括弧の無い値、順不同、欠けた段・空の段
    assert mp.parse_outfit("|服装|下：短パン<br/>上: Tシャツ（Uniqlo U）<br>中:|") == {
        "top": {"item": "Tシャツ", "brand": "Uniqlo U"}, "middle": EMPTY_LAYER, "bottom": {"item": "短パン", "brand": ""},
    }
    # 着ていない段: 「-」だけ・空欄・空の括弧は、書かなかった段と同じく空
    for middle in ["中:- (-)", "中:- ()", "中:－（ー）", "中:-", "中:", "中: ( )", "中:（）"]:
        outfit = mp.parse_outfit(f"| 服装 | 上:白シャツ (MB)<br>{middle}<br>下:カーゴショーツ (UNIQLO) |")
        assert outfit == {"top": {"item": "白シャツ", "brand": "MB"}, "middle": EMPTY_LAYER, "bottom": {"item": "カーゴショーツ", "brand": "UNIQLO"}}, middle
    # 品名の中のハイフンは消さない
    assert mp.parse_outfit("|服装|上:T-シャツ (-)|")["top"] == {"item": "T-シャツ", "brand": ""}
    assert mp.parse_outfit(OLD_PAGE) == {"top": EMPTY_LAYER, "middle": EMPTY_LAYER, "bottom": EMPTY_LAYER}
    assert mp.parse_outfit("|服装|上:" + "あ" * 150 + "|")["top"]["item"] == "あ" * mp.MAX_OUTFIT_CHARS


def test_habits_read_the_cumulative_count_and_streak_from_the_header():
    page = (
        "| モーニングページ | 1522日目<br>(音声 -  100日目) |\n| GitHub Push | 907日目 |\n| News 検索 | 705日目 |\n"
        "| 英語学習<br>(Anki,英会話) | 247日目<br>(朝Anki - 133日目)<br>(通算   - 494日目) |\n| 読書 | 0日目<br>(通算 105日目) |\n"
        "| 電気学習 | 37日目 (roadmap)<br>(通算 47日目) |\n| 筋トレ 記録 | 233日目 |\n| 場所 | 自宅 |"
    )
    assert mp.parse_habits(page) == {
        "morning_page": {"total": 1522, "streak": None}, "github_push": {"total": 907, "streak": None}, "news": {"total": 705, "streak": None},
        "english": {"total": 494, "streak": 247}, "reading": {"total": 105, "streak": 0}, "electric": {"total": 47, "streak": 37},
        "workout": {"total": 233, "streak": None},
    }
    # 古いページの別名と、スペース・区切りの違い
    old = "|GitHub|310日目|\n|Newsまとめ|180日目|\n|英会話(GPT,Bing)|120日目|\n|モーニングページ|1,006 日目|"
    assert mp.parse_habits(old) == {
        "github_push": {"total": 310, "streak": None}, "news": {"total": 180, "streak": None},
        "english": {"total": 120, "streak": None}, "morning_page": {"total": 1006, "streak": None},
    }
    assert mp.build_record(D(2026, 11, 28), page)["habits"][0] == {"key": "morning_page", "total": 1522, "streak": None}


def test_make_record_rereads_the_header_but_keeps_the_extraction(tmp_path, monkeypatch):
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2024, 4, 15), OLD_PAGE, month="Apr")
    monkeypatch.setattr(mp, "run_claude", lambda prompt, model=None: "### 今日の予定\n- 洗濯物を干す\n")
    assert mp.make_record(D(2024, 4, 15), str(base), cache_dir=cache)["outfit"]["top"] == EMPTY_LAYER
    write_page(base, D(2024, 4, 15), OLD_PAGE.replace("|文字数||", "|服装|上:シャツ (UNIQLO)|\n|文字数||"), month="Apr")
    monkeypatch.setattr(mp, "run_claude", lambda prompt, model=None: pytest.fail("取り出し済みなので呼ばない"))
    record = mp.make_record(D(2024, 4, 15), str(base), cache_dir=cache)
    assert record["outfit"]["top"] == {"item": "シャツ", "brand": "UNIQLO"} and record["plan"] == ["洗濯物を干す"]
    # ヘッダーだけの記録も、ページを書き足せば読み直す
    write_page(base, D(2026, 2, 3), "|時間|8:00 ~ 8:30|\n")
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache)["outfit"]["bottom"] == EMPTY_LAYER
    write_page(base, D(2026, 2, 3), "|時間|8:00 ~ 8:30|\n|服装|下:白デニム (UNIQLO)|\n")
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache)["outfit"]["bottom"] == {"item": "白デニム", "brand": "UNIQLO"}


def test_make_record_extracts_once_and_reuses_the_saved_result(tmp_path, monkeypatch):
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2024, 4, 15), OLD_PAGE, month="Apr")
    calls = []
    monkeypatch.setattr(mp, "run_claude", lambda prompt, model=None: calls.append(prompt) or "### 昨日のこと\n- 帰宅した\n### 今日の予定\n- 洗濯物を干す\n### 気になったこと・考えたこと\n- 記載なし\n")

    record = mp.make_record(D(2024, 4, 15), str(base), cache_dir=cache)
    assert record == {"date": "2024-04-15", "startedAt": "09:53", "endedAt": "10:31", "minutes": 38, "place": "自宅（槻木）", "chars": mp.count_chars(OLD_PAGE),
                      "outfit": {"top": EMPTY_LAYER, "middle": EMPTY_LAYER, "bottom": EMPTY_LAYER}, "habits": [{"key": "morning_page", "total": 598, "streak": None}], "yesterday": ["帰宅した"], "plan": ["洗濯物を干す"], "notes": [], "extracted": True}
    assert len(calls) == 1 and "example.com" not in calls[0]

    assert mp.make_record(D(2024, 4, 15), str(base), cache_dir=cache) == record
    assert len(calls) == 1  # 保存済みなので、Claude を呼ばない
    mp.make_record(D(2024, 4, 15), str(base), force=True, cache_dir=cache)
    assert len(calls) == 2
    assert mp.make_record(D(2024, 4, 16), str(base), cache_dir=cache) is None  # ページが無い日


def test_header_only_record_is_upgraded_when_extraction_is_wanted(tmp_path, monkeypatch):
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2024, 4, 15), OLD_PAGE, month="Apr")
    monkeypatch.setattr(mp, "run_claude", lambda prompt, model=None: "### 今日の予定\n- 洗濯物を干す\n")
    assert mp.make_record(D(2024, 4, 15), str(base), header_only=True, cache_dir=cache)["extracted"] is False
    assert mp.make_record(D(2024, 4, 15), str(base), cache_dir=cache)["extracted"] is True


def test_cli_date_selection():
    def args(**kw):
        values = dict(date=None, date_from=None, date_to=None)
        values.update(kw)
        return argparse.Namespace(**values)

    assert morning_pages.target_dates(args(date=["240415,240416", "240415"])) == [D(2024, 4, 15), D(2024, 4, 16)]
    dates = morning_pages.target_dates(args(date_from="240430", date_to="240502"))
    assert dates == [D(2024, 4, 30), D(2024, 5, 1), D(2024, 5, 2)]
    assert morning_pages.target_dates(args())[0] == morning_pages.FIRST_PAGE
    with pytest.raises(SystemExit):
        morning_pages.target_dates(args(date_from="240502", date_to="240430"))


def test_drinking_is_no_without_keywords_and_asks_claude_only_when_a_sentence_matches(monkeypatch):
    from src import drinking
    asked = []
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: asked.append(prompt) or "判定: yes\nメモ: Leo 2本")
    header = "| 時間 | 8:50 ~ 9:32(42 m) |\n| 場所 | ビール横丁 |\n"
    assert drinking.judge_drinking(D(2026, 11, 27), D(2026, 11, 28), header + "昨日は薬局へ行った。夜は家で勉強した。") == {"status": "no", "note": ""}
    assert asked == []  # 語が無ければ Claude を呼ばない(表のヘッダー行の語も数えない)
    assert drinking.judge_drinking(D(2026, 11, 27), D(2026, 11, 28), "夜はLeoを飲んだ。早めに寝た。次の日は晴れ。さらに続く。") == {"status": "yes", "note": "Leo 2本"}
    assert len(asked) == 1 and "Leoを飲んだ" in asked[0] and "早めに寝た" in asked[0] and "さらに続く" not in asked[0]
    assert drinking.judge_drinking(D(2026, 11, 27), D(2026, 11, 28), None) is None  # 翌朝のページが無い
    assert drinking.judge_drinking(D(2026, 11, 27), D(2026, 11, 28), "ビールを飲んだ。", ask=False) is None  # Claude を使わない実行では決めない
    assert drinking.parse_drinking("判定: no") == {"status": "no", "note": ""}
    assert drinking.parse_drinking("よく分からない") == {"status": "no", "note": ""}


def test_make_record_judges_drinking_from_the_next_page_and_reuses_it(tmp_path, monkeypatch):
    from src import drinking
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2026, 2, 3), "| 時間 | 8:00 ~ 8:30(30 min) |\n\n# 【本文】\n\nおはよう。")
    assert "drinking" not in mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache)  # 翌朝のページが無い
    write_page(base, D(2026, 2, 4), "# 【本文】\n\n昨日はビールを飲んだ。")
    calls = []
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: calls.append(prompt) or "判定: yes\nメモ: ビール1缶")
    assert mp.make_record(D(2026, 2, 3), str(base), ask_drinking=False, cache_dir=cache).get("drinking") is None  # Claude を使わない実行
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache)["drinking"] == {"status": "yes", "note": "ビール1缶"}
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache)["drinking"]["status"] == "yes" and len(calls) == 1


def test_drinking_keywords_cover_party_words_and_long_sentences_keep_the_keyword():
    from src import drinking
    assert drinking.drink_sentences("昨日は久々のファイヤーチーム飲み会だった。") == ["昨日は久々のファイヤーチーム飲み会だった。"]
    long = "あ" * 500 + "飲み会" + "い" * 500
    assert "飲み会" in drinking.drink_sentences(long)[0] and len(drinking.drink_sentences(long)[0]) <= drinking.MAX_SENTENCE_CHARS


def test_old_rule_version_drinking_is_judged_again(tmp_path, monkeypatch):
    from src import drinking
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2026, 2, 3), "# 【本文】\n\nおはよう。")
    write_page(base, D(2026, 2, 4), "# 【本文】\n\n昨日は飲み会だった。")
    mp.save_cached({**mp.build_record(D(2026, 2, 3), "x"), "drinking": {"status": "no", "note": ""}}, cache)  # 版の無い(古い)判定
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: "判定: yes\nメモ: 飲み会")
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache)["drinking"] == {"status": "yes", "note": "飲み会"}


def test_drinking_sentences_include_the_neighbours_of_a_keyword_sentence():
    from src import drinking
    text = "散歩した。シャワー浴びて、飲み会の準備をして、少し遅れて到着。結局は22:30くらいまでは飲んでいたのか。さて、調べものをした。帰った。寝た。"
    found = drinking.drink_sentences(text)
    assert "結局は22:30くらいまでは飲んでいたのか。" in found and "散歩した。" not in found and "さて、調べものをした。" not in found


def test_days_without_a_daily_report_are_extracted_from_the_body():
    reports = {"2026-08-23", "2026-09-09"}
    assert mp.needs_extraction(D(2026, 8, 25), reports=reports) is True      # 日報の無い日(画面ログが無かった)
    assert mp.needs_extraction(D(2026, 8, 23), reports=reports) is False     # 日報のある日
    assert mp.needs_extraction(D(2026, 9, 10), reports=reports) is False     # 最新の日報より後は、これから日報ができる
    assert mp.needs_extraction(D(2026, 8, 25), header_only=True, reports=reports) is False
    assert mp.needs_extraction(D(2026, 8, 25)) is False                      # 日報が1件も無いときは判断しない


def test_drinking_on_a_day_without_a_page_comes_from_the_next_page_or_a_manual_mark(tmp_path, monkeypatch):
    from src import drinking
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2026, 8, 12), "# 【本文】\n\n昨日は二日酔いが酷く、明け方まで飲んだ。")
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: "判定: yes\nメモ: 明け方まで")
    record = mp.make_drinking_only_record(D(2026, 8, 11), str(base), cache_dir=cache, overrides={})
    assert record == {"date": "2026-08-11", "pageWritten": False, "drinking": {"status": "yes", "note": "明け方まで"}}
    assert mp.make_drinking_only_record(D(2026, 8, 12), str(base), cache_dir=cache, overrides={}) is None  # ページのある日は通常の記録
    assert mp.make_drinking_only_record(D(2026, 8, 20), str(base), cache_dir=cache, overrides={}) is None   # 翌朝のページも無い
    marked = mp.make_drinking_only_record(D(2026, 8, 20), str(base), cache_dir=cache, overrides={"2026-08-20": {"status": "yes", "note": "手で記録"}})
    assert marked["drinking"] == {"status": "yes", "note": "手で記録", "manual": True}  # 手で決めた値は判定より優先


def test_page_written_after_a_drinking_only_record_is_read_normally(tmp_path, monkeypatch):
    # ページ無しの日の飲酒だけを保存した後で、その日のページを書き足しても落ちない("extracted" が無いキャッシュ)
    from src import drinking
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2026, 8, 12), "# 【本文】\n\n昨日はビールを飲んだ。")
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: "判定: yes\nメモ: ビール")
    assert mp.make_drinking_only_record(D(2026, 8, 11), str(base), cache_dir=cache, overrides={})["pageWritten"] is False
    write_page(base, D(2026, 8, 11), "|時間|8:00 ~ 8:30|\n")
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: pytest.fail("判定済みなので呼ばない"))
    record = mp.make_record(D(2026, 8, 11), str(base), cache_dir=cache, overrides={})
    assert record["startedAt"] == "08:00" and record["drinking"] == {"status": "yes", "note": "ビール"}


def test_removing_a_manual_mark_brings_back_the_judgement(tmp_path, monkeypatch):
    from src import drinking
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2026, 2, 3), "# 【本文】\n\nおはよう。")
    write_page(base, D(2026, 2, 4), "# 【本文】\n\n昨日はビールを飲んだ。")
    calls = []
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: calls.append(prompt) or "判定: yes\nメモ: ビール")
    marked = {"2026-02-03": {"status": "no", "note": "ノンアル"}}
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache, overrides=marked)["drinking"] == {"status": "no", "note": "ノンアル", "manual": True}
    assert "manual" not in json.dumps(mp.load_cached(D(2026, 2, 3), cache), ensure_ascii=False)  # 手の値はキャッシュに入れない
    # override を消すと判定に戻る
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache, overrides={})["drinking"] == {"status": "yes", "note": "ビール"}
    # 判定の結果は、override がある間も保存したまま使い回す
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache, overrides=marked)["drinking"]["manual"] is True
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache, overrides={})["drinking"] == {"status": "yes", "note": "ビール"}
    assert len(calls) == 1


def test_manual_values_saved_by_older_versions_are_not_reused_as_judgements(tmp_path, monkeypatch):
    from src import drinking
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    write_page(base, D(2026, 2, 3), "# 【本文】\n\nおはよう。")
    write_page(base, D(2026, 2, 4), "# 【本文】\n\n昨日はビールを飲んだ。")
    # 以前の版は、手で決めた値を今の規則の版の判定としてキャッシュに入れていた
    mp.save_cached({**mp.build_record(D(2026, 2, 3), "x"), "drinking": {"status": "no", "note": "", "manual": True}, "drinkingRules": drinking.RULES_VERSION}, cache)
    monkeypatch.setattr(drinking, "run_claude", lambda prompt, model=None: "判定: yes\nメモ: ビール")
    assert mp.make_record(D(2026, 2, 3), str(base), cache_dir=cache, overrides={})["drinking"] == {"status": "yes", "note": "ビール"}


def test_save_override_keeps_dates_sorted(tmp_path):
    path = str(tmp_path / "o.json")
    mp.save_override(D(2026, 8, 22), "yes", "昼から", path)
    mp.save_override(D(2026, 8, 11), "yes", "", path)
    assert list(mp.load_overrides(path)) == ["2026-08-11", "2026-08-22"]


def test_drinking_reads_the_retrospective_section_first_and_the_body_only_when_the_section_has_nothing(monkeypatch):
    from src import drinking
    asked = []

    def fake(prompt, model=None):
        asked.append(prompt.split("# 文")[1])
        return "判定: yes\nメモ: ハイボール" if "ハイボールを飲んだ" in asked[-1] else "判定: no"

    monkeypatch.setattr(drinking, "run_claude", fake)
    page = (
        "# 【本文】\n\n昼生ビールとランチの候補を並べた。今日は夜は飲み会がある。\n\n# 【サマリ】\n\n"
        "## 昨日（2/3）の振り返り\n\n- 夜は「東京ハイボール」でハイボールを飲んだ。\n\n## 今日（2/4）の状況\n\n- 夜は飲み会の予定。\n"
    )
    assert drinking.judge_drinking(D(2026, 2, 3), D(2026, 2, 4), page) == {"status": "yes", "note": "ハイボール"}
    assert len(asked) == 1 and "東京ハイボール" in asked[0] and "昼生ビール" not in asked[0] and "飲み会の予定" not in asked[0]  # 節で yes なら、本文は見ない

    asked.clear()
    # 節に飲んだ記述が無い(整理で落ちた)ときは、本文の語を含む文も見る
    dropped = "# 【本文】\n\n夜は缶ハイボールを飲んだ。\n\n## 昨日（2/3）の振り返り\n\n- お酒の飲める店で食事した。\n"
    assert drinking.judge_drinking(D(2026, 2, 3), D(2026, 2, 4), dropped) == {"status": "yes", "note": "ハイボール"}
    assert len(asked) == 2 and "缶ハイボール" in asked[1]

    asked.clear()
    assert drinking.judge_drinking(D(2026, 2, 3), D(2026, 2, 4), "## 昨日（2/3）の振り返り\n\n- 家で勉強した。\n") == {"status": "no", "note": ""}  # どちらにも語が無い
    assert asked == []
    other_day = "## 昨日（2/2）の振り返り\n\n- 飲み会に参加した。\n"
    assert drinking.judge_drinking(D(2026, 2, 3), D(2026, 2, 4), other_day) == {"status": "no", "note": ""}  # 見出しの日付が違う


FRAME = """---
created: 2026-12-19
---

| 時間 | : ~ :( m) |
|---|---|
| 場所 |  |
| モーニングページ | 1540日目<br>(音声 -  118日目) |
| 服装 | {outfit} |
| 文字数 |  |

# 【本文】

# 【サマリ】
"""


def test_a_template_frame_is_only_an_outfit_day_and_sends_nothing_else(tmp_path, monkeypatch):
    base, cache = tmp_path / "pages", str(tmp_path / "cache")
    monkeypatch.setattr(mp, "run_claude", lambda prompt, model=None: pytest.fail("枠だけのページは Claude を使わない"))
    monkeypatch.setattr(mp, "report_dates", lambda output_dir="outputs": set())  # 実際の outputs/ の日報に左右されない
    write_page(base, D(2026, 12, 17), FRAME.format(outfit="上:白シャツ(MB)<br>中:<br>下:カーゴショーツ(UNIQLO)"))
    record = mp.make_record(D(2026, 12, 17), str(base), cache_dir=cache, ask_drinking=False)
    assert record == {"date": "2026-12-17", "outfitOnly": True, "yesterday": [], "plan": [], "notes": [], "extracted": False,
                      "outfit": {"top": {"item": "白シャツ", "brand": "MB"}, "middle": EMPTY_LAYER, "bottom": {"item": "カーゴショーツ", "brand": "UNIQLO"}}}
    assert "habits" not in record and "chars" not in record
    # 服装も空の枠は、ページ無しと同じ(飲酒だけの記録の対象にもなる)
    write_page(base, D(2026, 12, 18), FRAME.format(outfit="上:<br>中:<br>下:"))
    assert mp.make_record(D(2026, 12, 18), str(base), cache_dir=cache, ask_drinking=False) is None
    # 書き足せば、普通のページになる
    write_page(base, D(2026, 12, 17), FRAME.format(outfit="上:白シャツ(MB)").replace(": ~ :( m)", "08:00 ~ 08:30(30 m)"))
    again = mp.make_record(D(2026, 12, 17), str(base), cache_dir=cache, ask_drinking=False)
    assert "outfitOnly" not in again and again["startedAt"] == "08:00"


def test_frame_detection_ignores_headings_but_not_a_body_or_a_place():
    assert mp.is_frame_only(FRAME.format(outfit=""))
    assert not mp.is_frame_only(FRAME.format(outfit="").replace("# 【サマリ】", "# 【サマリ】\n- 今日は洗濯"))
    assert not mp.is_frame_only(FRAME.format(outfit="").replace("| 場所 |  |", "| 場所 | 自宅 |"))
