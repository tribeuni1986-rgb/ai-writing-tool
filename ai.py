"""Gemini API の呼び出し。"""

from collections.abc import Iterator

from google import genai
from google.genai import types

# モデルID -> 画面での表示名。先頭が既定のモデル。
MODELS = {
    "gemini-3.5-flash-lite": "3.5 Flash-Lite(高速)",
    "gemini-4-hydrogen": "4 Hydrogen(無料枠あり)",
    "gemini-4-carbon": "4 Carbon(有料のみ)",
}

TIMEOUT_MS = 180_000

BUSY_MESSAGE = (
    "選択したモデルが混み合っています。サイドバーで別のモデルに切り替えるか、"
    "少し待ってからお試しください。"
)


class GenerationError(Exception):
    """画面にそのまま表示できる、生成失敗のメッセージ。"""


def stream_text(api_key: str, model: str, system_instruction: str, prompt: str) -> Iterator[str]:
    """生成された文章を少しずつ返す。最後まで生成できなければ GenerationError を送出する。"""
    received = False
    status = None
    try:
        with genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_MS)
        ) as client:
            stream = client.interactions.create(
                model=model,
                system_instruction=system_instruction,
                input=prompt,
                stream=True,
                store=False,  # 後から取得するための保存は不要
            )
            for event in stream:
                if event.event_type == "step.delta" and event.delta.type == "text":
                    if event.delta.text:
                        received = True
                        yield event.delta.text
                elif event.event_type == "interaction.completed":
                    status = event.interaction.status
                elif event.event_type == "error":
                    # 混雑のエラーは、HTTPエラーではなくこのイベントで届くことがある
                    if event.error and event.error.code == "service_unavailable":
                        raise GenerationError(BUSY_MESSAGE)
                    detail = event.error.message if event.error else "詳細不明"
                    raise GenerationError(f"生成中にエラーが発生しました:{detail}")
    except GenerationError:
        raise
    except Exception as e:
        raise GenerationError(_describe(e)) from e

    if status != "completed":
        raise GenerationError("文章の生成が途中で終わりました。もう一度お試しください。")
    if not received:
        raise GenerationError("文章が返されませんでした。入力内容を変えてお試しください。")


def _describe(error: Exception) -> str:
    code = getattr(error, "status_code", None)
    if "API_KEY_INVALID" in str(error) or code == 401:
        return "APIキーが正しくありません。設定を確認してください。"
    if code == 403:
        return "このAPIキーには、選択したモデルを使う権限がありません。"
    if code == 404:
        return "選択したモデルが見つかりません。別のモデルをお試しください。"
    if code == 429:
        return "利用上限に達しました。しばらく待つか、別のモデルをお試しください。"
    if code == 503:
        return BUSY_MESSAGE
    if code is not None and code >= 500:
        return "Gemini側で障害が起きています。少し待ってからお試しください。"
    return f"Gemini APIの呼び出しに失敗しました:{error}"
