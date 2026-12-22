import pytest

from tools import COMMON_RULES, TOOLS, build_refine_prompt


def test_tool_ids_are_unique():
    assert len({t.id for t in TOOLS}) == len(TOOLS)


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.id)
def test_tool_definition(tool):
    assert len({f.key for f in tool.fields}) == len(tool.fields)
    assert any(f.required for f in tool.fields)
    assert all(f.kind in ("text", "area", "select") for f in tool.fields)
    assert all(f.options for f in tool.fields if f.kind == "select")
    assert COMMON_RULES in tool.system_instruction


def test_missing_treats_blank_as_empty():
    blog = TOOLS[0]
    assert blog.missing({"theme": " \n"}) == ["テーマ"]
    assert blog.missing({"theme": "猫"}) == []


def test_build_prompt_skips_empty_fields():
    prompt = TOOLS[0].build_prompt({"theme": " 猫 ", "reader": ""})
    assert "<テーマ>\n猫\n</テーマ>" in prompt
    assert "想定読者" not in prompt


def test_refine_prompt_contains_everything():
    prompt = build_refine_prompt("元の依頼", "原稿", " 短く ")
    assert all(s in prompt for s in ("元の依頼", "原稿", "<修正依頼>\n短く\n"))
