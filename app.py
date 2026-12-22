"""AIライティングツールの画面。起動: streamlit run app.py"""

import os

import streamlit as st
from dotenv import load_dotenv

from ai import MODELS, GenerationError, stream_text
from tools import TOOLS, Field, Tool, build_refine_prompt

load_dotenv()
st.set_page_config(page_title="AIライティングツール", page_icon="✍️", layout="wide")

# Streamlit は表示されていない入力欄の値を破棄する。ツールを切り替えても
# 入力が残るように、毎回代入し直して保持する。
for state_key in list(st.session_state):
    if str(state_key).startswith("in_"):
        st.session_state[state_key] = st.session_state[state_key]

# ツールID -> {"prompt": 元のプロンプト, "versions": [生成文, 修正版1, ...]}
results: dict[str, dict] = st.session_state.setdefault("results", {})


def to_markdown(text: str) -> str:
    """改行を保ち、$ が数式として扱われないようにする。"""
    return text.replace("$", r"\$").replace("\n", "  \n")


def render_field(tool: Tool, field: Field) -> str:
    key = f"in_{tool.id}_{field.key}"
    label = f"{field.label} *" if field.required else field.label
    if field.kind == "select":
        return st.selectbox(label, field.options, key=key)
    if field.kind == "area":
        return st.text_area(label, key=key, placeholder=field.placeholder, height=field.height)
    return st.text_input(label, key=key, placeholder=field.placeholder)


def generate(tool: Tool, prompt: str) -> str | None:
    """生成中の文章を表示しながら全文を返す。失敗時はエラーを表示して None を返す。"""
    if not api_key:
        st.error("Gemini APIキーが設定されていません。サイドバーで入力してください。")
        return None
    placeholder = st.empty()
    placeholder.info("生成しています…(モデルが混み合っていると、数分かかることがあります)")
    text = ""
    try:
        for chunk in stream_text(api_key, model, tool.system_instruction, prompt):
            text += chunk
            placeholder.markdown(to_markdown(text) + " ▌")
    except GenerationError as e:
        # 途中まで届いた文章は、コピーできるように画面に残す
        if text:
            placeholder.markdown(to_markdown(text))
        else:
            placeholder.empty()
        st.error(str(e))
        return None
    placeholder.empty()
    return text


with st.sidebar:
    st.title("✍️ AIライティング")
    tool = st.radio(
        "ツール", TOOLS, format_func=lambda t: f"{t.icon} {t.name}", label_visibility="collapsed"
    )
    st.divider()
    model = st.selectbox("モデル", list(MODELS), format_func=MODELS.get)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        api_key = st.text_input(
            "Gemini APIキー", type="password", key="in_api_key",
            help=".env に GEMINI_API_KEY を設定すると、入力を省略できます。",
        ).strip()
        st.caption("[APIキーを取得する](https://aistudio.google.com/apikey)")

st.header(f"{tool.icon} {tool.name}")
st.caption(tool.description)

input_col, output_col = st.columns(2, gap="large")

with input_col:
    with st.form(f"form_{tool.id}", border=False):
        values = {f.key: render_field(tool, f) for f in tool.fields}
        submitted = st.form_submit_button("生成する", type="primary", width="stretch")

with output_col:
    if submitted:
        missing = tool.missing(values)
        if missing:
            st.warning(f"入力してください:{'、'.join(missing)}")
        else:
            prompt = tool.build_prompt(values)
            text = generate(tool, prompt)
            if text is None:
                st.stop()
            results[tool.id] = {"prompt": prompt, "versions": [text]}

    result = results.get(tool.id)
    if not result:
        st.info("左の項目を入力して「生成する」を押すと、ここに結果が表示されます。")
        st.stop()

    current = result["versions"][-1]
    preview_tab, copy_tab = st.tabs(["プレビュー", "コピー用テキスト"])
    with preview_tab:
        st.markdown(to_markdown(current))
    with copy_tab:
        st.code(current, language=None, wrap_lines=True)

    st.caption(f"{len(''.join(current.split())):,} 文字(空白を除く)")
    download_col, undo_col = st.columns(2)
    download_col.download_button(
        "ファイルに保存", current, file_name=f"{tool.id}.md", mime="text/markdown", width="stretch"
    )
    if undo_col.button("1つ前の版に戻す", disabled=len(result["versions"]) < 2, width="stretch"):
        result["versions"].pop()
        st.rerun()

    with st.form(f"refine_{tool.id}", clear_on_submit=True):
        request = st.text_input("修正を依頼する", placeholder="例:もっと短く、やわらかい表現にして")
        refine = st.form_submit_button("修正する")
    if refine and request.strip():
        revised = generate(tool, build_refine_prompt(result["prompt"], current, request))
        if revised is not None:
            result["versions"].append(revised)
            st.rerun()
