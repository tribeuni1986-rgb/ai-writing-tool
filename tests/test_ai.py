import pytest
from conftest import completed_event, text_event

from ai import BUSY_MESSAGE, GenerationError, stream_text


def run() -> list[str]:
    return list(stream_text("dummy", "test-model", "システム指示", "入力"))


def test_streams_text(gemini):
    assert "".join(run()) == "生成文1"
    request = gemini.requests[0]
    assert request["model"] == "test-model"
    assert request["system_instruction"] == "システム指示"
    assert request["store"] is False


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}, "APIキーが正しくありません"),
        (403, {}, "権限がありません"),
        (404, {}, "モデルが見つかりません"),
    ],
)
def test_http_errors(gemini, status, body, expected):
    gemini.http_status, gemini.error_body = status, body
    with pytest.raises(GenerationError, match=expected):
        run()


def test_busy_error_inside_stream(gemini):
    gemini.events = [
        {"event_type": "error", "error": {"code": "service_unavailable", "message": "high demand"}}
    ]
    with pytest.raises(GenerationError) as e:
        run()
    assert str(e.value) == BUSY_MESSAGE


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ([text_event("途中"), completed_event("incomplete")], "途中で終わりました"),
        ([text_event("途中")], "途中で終わりました"),
        ([completed_event()], "文章が返されませんでした"),
    ],
)
def test_unfinished_or_empty_output(gemini, events, expected):
    gemini.events = events
    with pytest.raises(GenerationError, match=expected):
        run()
