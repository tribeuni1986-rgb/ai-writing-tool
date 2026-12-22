# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 概要

Python、Streamlit、Gemini API で作った個人用の AI ライティングツール。1 人が自分の PC で使う前提で、データベースと認証は意図的に入れていない。画面の文言、プロンプト、コメントは日本語で書く。

## コマンド(PowerShell)

```powershell
# 準備
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env   # 既に .env がある場合は実行しない(APIキーが消える)

# 起動(http://localhost:8501)
.venv\Scripts\python -m streamlit run app.py
```

テスト:

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt   # 初回のみ
.venv\Scripts\python -m pytest                                # すべて
.venv\Scripts\python -m pytest tests/test_app.py::test_refine_and_undo   # 1 つだけ
.venv\Scripts\python -m pytest -k email_reply                  # 特定のツールだけ
```

リンターとビルドの設定はない。

テストは本物の Gemini API に接続しない。`tests/conftest.py` の `gemini` フィクスチャが模擬サーバーを立て、`GOOGLE_GEMINI_BASE_URL` とダミーの `GEMINI_API_KEY` を設定する(`load_dotenv()` は既存の環境変数を上書きしないため、`.env` の本物のキーは使われない)。API を呼ぶテストでは必ずこのフィクスチャを使う。`TOOLS` に足したツールは自動でテスト対象になる。プロンプトの品質はテストでは確認できないので、変更したら実際に生成して確かめる。

## アーキテクチャ

`tools.py`(ツールの定義)→ `app.py`(画面)→ `ai.py`(API 呼び出し)の順にデータが流れる。

- **ツールは宣言的に定義する。** `tools.py` の `TOOLS` に `Tool` を足すと、`app.py` が `Field` から入力フォームを作る。ツールごとの分岐を `app.py` に書かない。
- **`Field.label` はプロンプトの一部でもある。** `build_prompt` が入力値を `<ラベル>…</ラベル>` で囲むため、ラベルを変えるとモデルへの入力も変わる。`instruction` の中でラベル名を参照しているツールもある(例:メールの返信の「返信で伝えたいこと」)。
- **`COMMON_RULES` は全ツールのシステム指示に付く。** 貼り付けられた文章内の指示に従わないことと、不明な情報を作らず `【要確認:〇〇】` と書くことを定めている。
- **修正依頼は会話履歴を使わない。** 元のプロンプト、現在の原稿、依頼文を 1 つのプロンプトにまとめて送り直す(`build_refine_prompt`)。

### Streamlit の状態

- 入力欄の `key` は `in_` で始める。Streamlit は表示されていないウィジェットの値を捨てるため、`app.py` の冒頭で `in_` の値を代入し直し、ツールを切り替えても入力が残るようにしている。ボタンには `in_` で始まるキーを付けない(Streamlit がボタンの値の代入を許さず、例外になる)。
- 生成結果は `st.session_state["results"][tool.id]` に、元のプロンプトと版のリストとして入る。ページを再読み込みすると消える。
- モデルの出力を表示するときは `to_markdown` を通す(改行の維持と、`$` が数式になるのを防ぐため)。コピー欄と保存ファイルには元の文章を使う。

### Gemini API

- `google-genai` の Interactions API(`client.interactions.create`)を使う。古い資料にある `generate_content` ではない。
- `stream_text` は、失敗をすべて `GenerationError` に変換する。そのメッセージは画面にそのまま表示されるので、利用者向けの日本語で書く。
- エラーは HTTP エラーのほか、ストリーム内の `error` イベントでも届く(混雑時の `service_unavailable` など)。両方を処理する必要がある。`interaction.completed` の `status` が `completed` でなければ、途中で切れたものとして扱う。
- `MODELS` の先頭が既定のモデル。`gemini-4-hydrogen` は混雑時にエラーが返るまで数十秒から 2 分ほどかかったため、応答の速い `gemini-3.5-flash-lite` を先頭にしている。
