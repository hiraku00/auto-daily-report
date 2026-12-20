Macの画面を定期的にキャプチャして文字認識(OCR)を行い、作業ログを記録するツールです。Googleカレンダーの予定と合わせて、Claude（Claude Code の `claude -p`）に日報を自動生成させることができます。

## 特徴
- **自動記録**: 1分ごとに画面のテキストとアクティブなアプリ名を記録。
- **プライバシー重視**: スクリーンショット画像は保存せず、テキスト情報のみをローカルに保存します。
- **Googleカレンダー連携**: 今日の予定を取得し、作業ログとの乖離を確認できます。
- **完全自動化**: 蓄積したログを30分ごとに要約してプロンプトを作り、`claude -p` で日報を作成・保存します。ブラウザ操作は不要です。

## 必要要件
- macOS (Vision Frameworkを使用するため)
- Python 3.9以上
- Google Cloud Project (Calendar API用)
- Claude Code（`claude` コマンド）をインストールし、Claude のサブスクリプション（Pro / Max）でログイン済みであること

## セットアップ手順

### 1. 必要なライブラリのインストール

ターミナルで以下のコマンドを実行し、依存ライブラリをインストールしてください。

```bash
pip install -r requirements.txt
```

### 2. GoogleカレンダーAPIの設定

Googleカレンダーの予定を取得するために、以下の設定が必要です。

1. [Google Cloud Console](https://console.cloud.google.com/) で新しいプロジェクトを作成します。
2. 「**API とサービス**」 > 「**ライブラリ**」から **Google Calendar API** を検索し、有効化します。
3. 「**API とサービス**」 > 「**認証情報**」で **OAuth クライアント ID** を作成します（アプリケーションの種類は **デスクトップ アプリ**）。
4. クライアントIDを作成したら、JSON形式の認証情報をダウンロードし、ファイル名を `credentials.json` に変更して、このプロジェクトのルートディレクトリに配置してください。

> **注意**: 初回実行時にブラウザが立ち上がり、Googleアカウントへのアクセス許可が求められます。

### 3. Macの権限設定

このツールは画面の内容を読み取るため、以下の権限が必要です。

- **画面収録 (Screen Recording)**: ターミナル（または実行するIDE）に許可を与えてください。
  - 「システム設定」 > 「プライバシーとセキュリティ」 > 「画面収録」
- **アクセシビリティ (Accessibility)**: 必要に応じて許可してください。

### 4. dashboard への送信設定（任意）

日報を dashboard（Cloudflare Workers + D1）へ送る場合は、`.env.example` を `.env` にコピーし、dashboard のURLと Cloudflare Access の service token を設定します。`.env` は `.gitignore` の対象です。

```bash
cp .env.example .env
```

### 5. モーニングページの読み込み設定（任意）

Obsidian のモーニングページ（`YYYY/MM/DD.md` の形で日ごとに置いたノート）から、日報に6節目「予定と振り返り」を書き足す場合は、`.env` の `MORNING_PAGE_DIR` にそのフォルダ（年のフォルダが並んでいるところ）を書きます。未設定なら6節目は付けません。

## 使い方

### 記録の開始 (常駐プロセス)

朝、業務を開始する際に以下のコマンドでログ記録を開始します。終了は `Ctrl+C` です。

```bash
python main.py
```

実行中は `logs/YYMM/`（月が変わると自動で作成）に `daily_log_YYYY-MM-DD.jsonl` が生成され、1分ごとに追記されます。

### 日報の生成 (業務終了時)

翌朝（または1日の終わり）に以下のコマンドを実行します。日付を省略すると前日の日報を作ります。

```bash
# 前日の日報を作成する場合
python daily_report.py

# 今日の日報を作成する場合（例: 2026年10月30日）
python daily_report.py --date 261030

# 過去の日付（例: 2024年12月24日）の日報を作成する場合
python daily_report.py --date 241224

# 飛び飛びの日付をまとめて作成する場合（スペースかカンマ区切り）
python daily_report.py --date 261103 261105 261107

# 作り忘れた何日か分をまとめて作成する場合（両端を含む。--to を省略すると前日まで）
python daily_report.py --from 261020 --to 261024
```

* 複数の `--date` や `--from`/`--to` では古い日から順に1日ずつ作ります。日報が既にある日は飛ばし（`--force` で作り直し）、ログが無いなどで作れない日があっても残りの日は続けて、最後に作成・省略・失敗の件数を表示します。失敗した日があると終了コードは 1 です。
* 期間に日曜や月末が入っていれば、その日の日報を作った時点で週・月のサマリも作ります。

1. その日のログ（`logs/YYMM/daily_log_YYYY-MM-DD.jsonl`）を30分ごとに要約し、カレンダー予定と合わせて `templates/report_prompt_template.md` からプロンプトを作ります。記録期間・キャプチャ回数・ログ欠落はプログラムが正確に計算します。
2. `claude -p` にプロンプトを渡し、日報の本文（`## 1.`〜`## 5.`）を書かせます（1〜2分程度）。
3. 見出しを付けます。
4. `MORNING_PAGE_DIR` があれば、できた日報とモーニングページを `claude -p` に渡し、6節目「予定と振り返り」だけを書かせて末尾に付けます（下の「モーニングページの6節目」）。書けなくても1〜5節の日報はそのまま保存します。
5. `outputs/daily/YYMM/daily_report_YYYY-MM-DD.md`（例: 2026年12月なら `outputs/daily/2612/`。月が変わると自動でフォルダを作る）に保存し、dashboard へ送ります（`.env` が未設定、または送信に失敗しても日報は保存されたままです。`--no-sync` で送信しません）。
6. `MORNING_PAGE_DIR` があれば、翌朝（D+1）のモーニングページの記録（時間・場所・服装・文字数）も作り、dashboard の「モーニングページ」画面へ送ります（下の「モーニングページ1枚ごとの記録」）。`--morning-only` で6節目を付け直したときも作り直すので、翌朝のページを書き足した後の時間・文字数が反映されます。
7. 日曜の日報ならその週、月末の日報ならその月のサマリを作って dashboard へ送ります（下の「週・月のサマリ」）。その日の日報を作り忘れても、次に日報を作ったときに、終わった直前の週・月のサマリがまだ無ければ作ります。`--no-summary` で作りません。

* 作業ログ（jsonl）のうち日報に入れたくない行は、`daily_report.py` を実行する前に `logs/YYMM/daily_log_YYYY-MM-DD.jsonl` から消してください。Claude にはログの要約を渡し、dashboard には日報とサマリの Markdown だけを送ります（jsonl は送りません）。

* `claude -p` はログイン中のサブスクリプションで動くため、API の従量課金はかかりません（サブスクリプションの使用量には数えられます）。環境変数 `ANTHROPIC_API_KEY` は渡さないようにしています。
* Claude Code の通常のログインは、ときどき `OAuth session expired and could not be refreshed` で切れます。切れないようにするには、長期トークン（約1年有効）を作って macOS のキーチェーンに保存しておきます。`daily_report.py` はキーチェーンにトークンがあれば `CLAUDE_CODE_OAUTH_TOKEN` として `claude` に渡します（環境変数で渡したときはそちらが優先）。トークンはこのマシンのキーチェーンにだけ置かれ、リポジトリには入りません。

  ```bash
  claude setup-token
  # 表示されたトークンを、聞かれたところに貼り付けます（2回）
  security add-generic-password -U -a "$USER" -s auto-daily-report-claude-oauth-token -w
  ```

  トークンを作り直したときは同じコマンドで上書きされます。消すときは `security delete-generic-password -s auto-daily-report-claude-oauth-token` です。
* 同じ日付の日報が既にあるときは止まります。作り直すときは `--force` を付けます。
* `--model sonnet` のようにモデルを指定できます。`--dry-run` を付けると、送らずにプロンプトを表示します。

### モーニングページの6節目

画面ログの日報は PC の作業しか分かりません。モーニングページには、前日の振り返り（食事・外出・睡眠など PC の外のこと）とその日の予定が書かれているので、D 日の日報には次の2つを使って、`## 6. 予定と振り返り` を書き足します。

| 使うページ | 使う節 | 6節目での役割 |
|---|---|---|
| D 日のページ | 「今日の予定」 | 予定と実績の比べ（`### 予定と実績`） |
| D+1 日のページ | 「昨日の振り返り」「気になること・考えたこと」 | PC の外の活動・気がかり（`### PCの外の活動`、`### 気になったこと・持ち越し`） |

* 使うのは整理済みの節（`## 昨日（11/20・金）の振り返り` のような見出しの下）だけで、音声をそのまま文字にした本文は使いません。見出しに日付があって D 日と合わないとき（前の日にページを書かなかったなど）は使いません。
* 1〜5節は画面ログから作ったまま変えません（段1）。6節目は別の `claude -p` で書かせ（段2、テンプレートは `templates/morning_prompt_template.md`）、6節目の先頭に使ったページを `> モーニングページ: 当日朝（11/20）の予定・翌朝（11/21）の振り返り` の形で付けます。
* 6節目は dashboard が表として読むので、`### 予定と実績`（`| 予定 | 結果 | 状態 |`）・`### PCの外の活動`（`| 時刻 | 活動 | 種類 |`）・`### 気になったこと・持ち越し`（`- [持ち越し] …` / `- [気がかり] …`）の決まった形で書かせます。状態・種類の語はテンプレートに書いた語だけを使います。
* 朝、モーニングページの振り返りを整理し終える前に日報を作ったときは、振り返りなしで6節目を書きます。整理し終えたら、6節目だけを書き直して送り直します（1〜5節は変わりません）。

  ```bash
  python daily_report.py --date 261120 --morning-only            # 6節目だけ付け直して dashboard へ送る
  python daily_report.py --date 261120 --morning-only --dry-run  # 段2のプロンプトを表示するだけ
  python daily_report.py --no-morning                            # 6節目を付けずに日報を作る
  ```

* 整理された節（「今日の予定」「昨日の振り返り」）が無い古いページ（2026年8月以前など）は、`--raw-morning` を付けると本文そのものから6節目を書かせます。URL だけの行は除き、プロンプトに「当日朝の本文からは今日の予定だけ、翌朝の本文からは昨日のことだけを拾う」という注意を足します。6節目の先頭は `> モーニングページ: 当日朝（1/15）の本文・翌朝（1/16）の本文から` になります。毎朝の実行では使いません（サマリを貼る前の、音声のままの本文を使ってしまうため）。

  ```bash
  python daily_report.py --from 260101 --to 260831 --morning-only --raw-morning
  ```

* dashboard には6節目も含めた日報の Markdown を送り、「振り返り」タブで読めます。モーニングページのファイルそのものは送りません。

### モーニングページ1枚ごとの記録（日報の無い期間も）

日報のある期間（2025-12-23 以降）のページは、`daily_report.py` が日報を作るたびに、翌朝のページの記録（ヘッダーだけ）を作って送ります（当日朝のページは前日の日報を作ったときに送り済みのため）。日報を作らなかった日の翌朝の分は `morning_pages.py --date` で送ってください。手で実行するのは、過去の期間をまとめて作るときです。

日報の6節目は、日報（画面ログ）のある 2025-12-23 以降しか付けられません。それより前のモーニングページ（Obsidian に2023年6月からあります）は、日報とは別に、1ページごとの記録として dashboard の「モーニングページ」画面に送ります。

```bash
python morning_pages.py --dry-run                       # 対象のページ数と、Claude を使う日数を見るだけ
python morning_pages.py --header-only --from 230601     # Claude を使わず、時間・場所・文字数だけ（すぐ終わる）
python morning_pages.py --from 230601 --to 251222       # 日報の無い期間を、本文から取り出して送る（1ページ10秒ほど、885ページで2時間前後）
python morning_pages.py --date 240415                   # 1日だけ
```

* **ヘッダー**（Claude を使わない）: 表の「時間」（開始・終了・所要分。4時間を超えるものは書き間違いとして使いません）と「場所」、「服装」（`上:ストライプシャツ (UNIQLO)<br>中:Tシャツ (WHITESVILLE)<br>下:白デニム (UNIQLO)` の上・中・下を段ごとに、品名と末尾の括弧のブランドに分けて。括弧が無ければブランドは空、無い段は両方空。`中:- (-)` のように `-` だけの品名・ブランドも空）。ヘッダーは毎回ページから読み直し、本文からの取り出しだけを `cache/morning_pages/` に保存して使い回します。文字数は、ヘッダーの欄が3割のページにしか無いので、本文から数えます（URL だけの行と空白は除く）。
* **習慣**（Claude を使わない）: ヘッダーの「GitHub Push」「News 検索」「英語学習」「読書」「電気学習」「筋トレ 記録」「モーニングページ」の「◯日目」（累計）を、`habits`（`key`・`total`・`streak`）として送ります。「通算」があればそれが累計、無ければ先頭の数が累計です。欄の名前が変わった古いページ（`GitHub`・`Newsまとめ`・`英会話(GPT,Bing)`）も同じ習慣として読みます。「その日にやったか」はここでは決めず、dashboard が翌ページの累計の増えで決めます。
* **飲酒**: D 日の飲酒を、翌朝（D+1）のページから判定して `drinking`（`yes`/`no` とメモ）を D 日の記録に付けます。酒に関わる語（酒・ビール・飲み会・居酒屋など）を含む文が無ければ `no`（Claude は使わない）、あればその文だけを Claude に渡して判定させ、言い切れなければ `no` です。語を含む文の前後の文も渡します（「飲み会に到着。結局22:30くらいまで飲んでいた」のように、飲んだことが語の無い次の文に書かれるため）。翌朝のページが無い日は判定せず、付けません。その日のページが無い日（書かなかった日）の飲酒も、翌朝のページがあれば判定でき、`--drinking-no-page` を付けると `{pageWritten: false}` の記録として送ります。判定を手で直すときは `--mark-drinking YYMMDD [--drinking-status no] [--note …]` で、`cache/morning_pages/drinking_overrides.json` に書きます（判定より優先）。判定は `cache/morning_pages/` に保存して使い回し、語の一覧を変えたら `src/drinking.py` の `RULES_VERSION` を上げると判定し直します。`--no-drinking` で Claude を使いません。
* **本文から取り出す**（2025-12-22 以前のページ。`--extract-all` で以降も）: そのページに書かれた「昨日のこと」「今日の予定」「気になったこと」を、短い箇条書きとして `claude -p` で取り出します。日報のある期間は、予定と実績を日報の6節目で読めるので、ヘッダーだけにします。ただし、画面ログが無く日報が作られなかった日（旅行中など。日報のある期間の中の日報の無い日）は、6節目が無いので本文から取り出します。
* 2023〜2025年のフォルダは月が `Jan`〜`Dec`、2026年は数字です。どちらも読みます。
* 取り出した結果は `cache/morning_pages/YYMM/YYYY-MM-DD.json` に1ページずつ保存し、20ページごとに送ります。途中で止まっても、もう一度実行すれば、保存済みのページは Claude を使わずに続きから送ります（`--force` でやり直し）。Claude が失敗したページは送らず、最後に一覧を出します。
* 送るのはヘッダーの値と取り出した箇条書きだけで、本文は送りません。`--no-sync` で送りません。

### dashboard への送信

`daily_report.py` を通さずに作成・編集した日報は、手で送ります。内容が変わっていない日報は dashboard 側で何も書かれないので、何度送り直しても問題ありません。送るのは日報の Markdown だけで、作業ログ（`logs/`）は送りません。

```bash
python sync_dashboard.py 261021          # 指定した日付（複数可）
python sync_dashboard.py --all           # outputs/ の全日報
python sync_dashboard.py --all --dry-run # 送る対象を表示するだけ
python sync_dashboard.py --summaries     # outputs/weekly/・outputs/monthly/ の週・月のサマリをすべて送る
python sync_dashboard.py --delete 261023 # 間違って送った日報を dashboard から消す（outputs/ のファイルは残る）
python sync_dashboard.py --reparse       # dashboard 側の解析の規則を変えた後、登録済みの日報を作り直させる
```

### dashboard から日報を消す

間違った日付で作った日報や、送るべきでなかった日報は `--delete` で dashboard から消します。dashboard の画面には削除ボタンがありません。削除 API（`DELETE /api/daily-reports/:date`）は送信と同じ service token でしか呼べないので、消すときはこのコマンドを使います。

```bash
python sync_dashboard.py --delete 261023 --dry-run # 消す対象を表示するだけ
python sync_dashboard.py --delete 261023           # 2026-10-23 の日報を消す
python sync_dashboard.py --delete 261022 261023    # 複数の日付をまとめて消す
```

* 日報の本文と一緒に、作業項目・アプリ使用状況・時間帯・知見・タグと、上書き前の原本（改訂）も消えます。元に戻せないので、先に `--dry-run` で日付を確かめてください。
* 消すのは dashboard 側だけです。手元の `outputs/daily/YYMM/daily_report_YYYY-MM-DD.md` は残るので、不要ならファイルも消してください。残したまま `--all` を実行すると、その日報はもう一度送られます。
* dashboard に無い日付は `not found` と表示するだけで、エラーにはしません。日付ごとに `deleted` / `not found` を表示し、最後に件数をまとめます。
* 全件を消す事故を防ぐため、`--all` と一緒には使えません。
* 日付を直して作り直すときは、間違った日付を `--delete` で消してから、`python daily_report.py --date YYMMDD` で正しい日付の日報を作ります。
* 週・月のサマリは `--delete` の対象外です。サマリを消す API（`DELETE /api/daily-report-summaries/:kind/:periodStart`）はありますが、CLI はまだ対応していません。

### 週・月のサマリ

期間内の日報を読み直して、「何をして何が進んだか」の振り返りを `claude -p` に書かせ、`outputs/weekly/`・`outputs/monthly/` に保存して dashboard へ送ります（`--no-sync` で送りません）。週末・月末は `daily_report.py` が自動で作るので、手で実行するのは作り直すときや過去の期間を作るときです。時間や回数の集計は dashboard（D1）で出せますが、文章のまとめはこちらで作ります。日数・記録時間・ログ欠落の合計はプログラムが計算してプロンプトに渡します。

```bash
python summarize.py week               # 直近の終わった週（月曜〜日曜）→ weekly_YYYY-MM-DD.md（週の初日）
python summarize.py week 261015        # 2026-10-15 を含む週
python summarize.py month              # 直近の終わった月 → monthly_YYYY-MM.md
python summarize.py month 2610         # 2026年10月
```

* 週次は各日の「メイン作業・作業詳細・知見・作業中だったファイル」を、月次はプロンプトが大きくなりすぎないよう「メイン作業・知見」だけを渡します。
* 日報に6節目「予定と振り返り」（モーニングページから書き足したもの）がある期間は、サマリにも反映します。週次は6節目の全文を、月次は持ち越し・気がかりの箇条書きだけを渡し、予定の達成（済の割合）・PCの外の活動の種類別の件数・持ち越しと気がかりの件数は、プログラムが `src/reflection_stats.py` で計算して「期間の集計」に入れます。Claude は、これを使ってサマリの末尾に `## 6. 予定と振り返り`（`### 予定の達成`・`### 繰り返し持ち越されたこと`・`### PCの外の様子`）を書きます。6節目の無い期間は、今までどおり5節です。過去のサマリを6節目入りに作り直すには `python summarize.py week 261104 --force` のように実行します。
* 同じ期間のサマリが既にあるときは止まります。作り直すときは `--force`。`--model`、`--dry-run` も使えます。
* 形式は `templates/summary_prompt_template.md` で決めます。

## ファイル構成

- `main.py`: ログ記録用スクリプト
- `daily_report.py`: 日報生成・自動化スクリプト
- `sync_dashboard.py`: 日報を dashboard へ送る・dashboard から消すスクリプト
- `summarize.py`: 週・月のサマリを作るスクリプト
- `morning_pages.py`: モーニングページ1枚ごとの記録を作って送るスクリプト
- `src/`: 
    - `report_generator.py`: プロンプトの作成と、回答から日報への仕上げ
    - `morning_page.py`: モーニングページから予定・振り返りの節を取り出す
    - `morning_pages.py`: モーニングページ1枚ごとの記録（ヘッダー読みと、本文からの取り出し）
    - `reflection.py`: 6節目「予定と振り返り」のプロンプトの作成と、日報への追記
    - `log_digest.py`: 作業ログの要約、記録期間・ログ欠落の計算
    - `claude_runner.py`: `claude -p` の呼び出し
    - `dashboard_sync.py`: dashboard の API（`POST /api/daily-reports`、`POST /api/daily-report-summaries`）への送信
    - `reflection_stats.py`: 6節目の表を読み、期間の集計（予定の達成・活動の種類別・持ち越し）を作る
    - `summary_generator.py`: 週・月の期間、集計、サマリの作成、週末・月末に作る期間の判定
    - `ocr_utils.py`: 画面OCR処理
    - `app_utils.py`: アプリ名取得
    - `calendar_utils.py`: カレンダー連携
- `templates/report_prompt_template.md`: 日報のプロンプトのテンプレート（日報の形式はここで決める）
- `templates/summary_prompt_template.md`: 週・月のサマリのプロンプトのテンプレート
- `templates/morning_prompt_template.md`: 6節目「予定と振り返り」のプロンプトのテンプレート
- `.env.example`: dashboard への送信設定の雛形
- `outputs/`: 生成された日報の保存先（`outputs/daily/YYMM/` の年月フォルダ。週次サマリは `outputs/weekly/YYMM/`、月次は `outputs/monthly/`）
- `cache/morning_pages/`: Obsidian のモーニングページから取り出した結果のキャッシュ（手で直した飲酒の値 `drinking_overrides.json` も置く）（`YYMM/` の年月フォルダ。`.gitignore` で Git の管理対象外）
- `logs/`: 作業ログ保存先（`logs/YYMM/` の年月フォルダ）（`.gitignore` で Git の管理対象外）
- `tests/`: `pytest tests/` で実行するテスト

* VS Code の検索は `.gitignore` の対象を検索しないため、`logs/` の jsonl が検索に出ません。検索に含めたいときは、ルートに `.ignore` を作って `!logs/` と書きます（`.ignore` 自体も `.gitignore` の対象なので、Git には上がりません）。
