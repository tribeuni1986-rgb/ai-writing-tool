# AIライティングツール

Gemini API を使った個人用のライティングツールです。

## 機能

ブログ記事の執筆 / メールの返信 / メールの新規作成 / 文章の要約 / 文章の校正 / リライト / 翻訳 / SNS投稿文 / タイトル・見出し案

生成した文章は、追加の指示で修正したり、1つ前の版に戻したりできます。
データベースは使わないため、ページを再読み込みすると入力と結果は消えます。

## 準備(PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

[Google AI Studio](https://aistudio.google.com/apikey) で API キーを取得し、`.env` の `GEMINI_API_KEY=` の後に貼り付けます。

## 起動

```powershell
.venv\Scripts\python -m streamlit run app.py
```

## テスト

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

模擬サーバーを使うため、API キーは不要で、利用枠も消費しません。

## 注意

Gemini API の無料枠では、入力内容が Google のサービス改善に使われることがあります。機密情報や他人の個人情報を含むメールなどは入力しないでください。

## ファイル構成

| ファイル | 役割 |
| --- | --- |
| `app.py` | 画面 |
| `tools.py` | 各ツールの入力項目とプロンプト(ツールの追加はここ) |
| `ai.py` | Gemini API の呼び出しとモデルの一覧 |
| `tests/` | 自動テスト |
