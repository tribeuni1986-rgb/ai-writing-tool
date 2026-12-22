from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tools import TOOLS

APP = str(Path(__file__).parent.parent / "app.py")


@pytest.fixture
def app(gemini):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception


def open_tool(at, tool):
    at.sidebar.radio[0].set_value(tool).run()
    assert not at.exception


def fill_required(at, tool):
    for f in tool.fields:
        if f.required:
            widgets = at.text_area if f.kind == "area" else at.text_input
            widgets(key=f"in_{tool.id}_{f.key}").set_value(f"入力{tool.id}")


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.id)
def test_generate(app, gemini, tool):
    open_tool(app, tool)
    fill_required(app, tool)
    click(app, "生成する")
    assert app.code[0].value == "生成文1"
    assert f"入力{tool.id}" in gemini.requests[0]["input"]


def test_required_field_is_checked_before_calling_api(app, gemini):
    click(app, "生成する")
    assert "テーマ" in app.warning[0].value
    assert not gemini.requests


def test_refine_and_undo(app, gemini):
    fill_required(app, TOOLS[0])
    click(app, "生成する")
    next(t for t in app.text_input if t.label == "修正を依頼する").set_value("短く")
    click(app, "修正する")
    assert app.code[0].value == "生成文2"
    assert "生成文1" in gemini.requests[1]["input"] and "短く" in gemini.requests[1]["input"]
    click(app, "1つ前の版に戻す")
    assert app.code[0].value == "生成文1"


def test_input_and_result_survive_switching_tools(app):
    fill_required(app, TOOLS[0])
    click(app, "生成する")
    open_tool(app, TOOLS[1])
    open_tool(app, TOOLS[0])
    assert app.text_input(key="in_blog_theme").value == "入力blog"
    assert app.code[0].value == "生成文1"


def test_error_is_shown_and_previous_result_is_kept(app, gemini):
    fill_required(app, TOOLS[0])
    click(app, "生成する")
    gemini.http_status = 403
    click(app, "生成する")
    assert "権限がありません" in app.error[0].value
    app.run()
    assert app.code[0].value == "生成文1"
