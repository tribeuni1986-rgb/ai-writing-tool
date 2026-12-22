"""Streamlit + LLM API アプリのセキュリティ上の手がかりを機械的に集める。

使い方: python scan.py [プロジェクトのフォルダ]  (省略時は現在のフォルダ)
標準ライブラリだけで動く。出力は手がかりであり、最終判断はコードを読んで行う。
秘密の値は出力しない(場所と種類だけを表示する)。
"""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {".venv", "venv", "env", ".git", "__pycache__", ".pytest_cache", ".claude", ".agents",
             "node_modules", ".mypy_cache", ".ruff_cache", "site-packages", "dist", "build"}
TEXT_SUFFIXES = {".py", ".md", ".toml", ".txt", ".json", ".yaml", ".yml", ".ini", ".cfg", ".example",
                 ".html", ".js", ".ts", ".sh", ".ps1", ".env", ".ipynb"}
TEXT_NAMES = {"Dockerfile", "Procfile", "Makefile", ".dockerignore", ".gitignore"}

# (種類, パターン)。値は表示しない。
KEY_PATTERNS = [
    ("Anthropic API キー", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI 形式の API キー", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("Google API キー", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("AWS アクセスキー", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub トークン", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}")),
    ("Slack トークン", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("Hugging Face トークン", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("秘密鍵", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----")),
]
# 変数名に key/token/secret/password を含む代入で、文字列リテラルの値が入っているもの
ASSIGN_SECRET = re.compile(
    r"""(?i)\b\w*(?:api_?key|secret|token|passwd|password)\w*\s*[:=]\s*(?:os\.getenv\([^)]*,\s*)?["']([^"'\s]{12,})["']""")
PLACEHOLDER_WORDS = ("your", "xxx", "dummy", "example", "changeme", "placeholder", "test", "sample", "***", "<", "...")

PROVIDERS = {
    "OpenAI": r"^\s*(?:from|import)\s+openai\b",
    "Anthropic": r"^\s*(?:from|import)\s+anthropic\b",
    "Google Gemini (google-genai / generativeai)": r"^\s*(?:from\s+google\s+import\s+genai|from\s+google\.genai|import\s+google\.generativeai|from\s+google\.generativeai)",
    "LangChain": r"^\s*(?:from|import)\s+langchain",
    "LlamaIndex": r"^\s*(?:from|import)\s+llama_index",
    "Hugging Face": r"^\s*(?:from|import)\s+(?:transformers|huggingface_hub)\b",
    "Cohere": r"^\s*(?:from|import)\s+cohere\b",
    "Mistral": r"^\s*(?:from|import)\s+mistralai\b",
    "Ollama(ローカル LLM)": r"^\s*(?:from|import)\s+ollama\b",
    "LiteLLM": r"^\s*(?:from|import)\s+litellm\b",
}

# (重大度, パターン, 説明)
CODE_PATTERNS = [
    ("高", r"unsafe_allow_html\s*=\s*True", "HTML を有効にした表示。LLM の出力や利用者の入力を表示していないか確認する"),
    ("高", r"\bst\.html\s*\(|components\.v1\.html|components\.html\s*\(", "HTML をそのまま表示する関数。LLM の出力や利用者の入力を表示していないか確認する"),
    ("高", r"(?<![\w.])(?:eval|exec)\s*\(", "eval/exec。LLM の出力や入力を実行していないか確認する"),
    ("高", r"shell\s*=\s*True|\bos\.system\s*\(|\bos\.popen\s*\(", "シェル経由のコマンド実行。入力や LLM の出力が渡らないか確認する"),
    ("高", r"PythonREPL|PythonAstREPL|python_repl|code_interpreter|create_pandas_dataframe_agent|create_python_agent",
     "LLM が生成したコードを実行する仕組み。実行環境が隔離されているか確認する"),
    ("中", r"\bsubprocess\.(?:run|Popen|call|check_output)\s*\(", "外部コマンドの実行。引数に入力や LLM の出力が入らないか確認する"),
    ("中", r"pickle\.loads?\s*\(|marshal\.loads?\s*\(|yaml\.load\s*\((?![^)]*SafeLoader)", "安全でないデータの読み込み。外部のデータを読んでいないか確認する"),
    ("中", r"(?:print|logging\.\w+|logger\.\w+|st\.write|st\.error|st\.code|st\.info|st\.warning)\s*\(.*(?:api_?key|secret|token|password)",
     "秘密らしき値を出力している可能性"),
    ("中", r"\bst\.exception\s*\(|showErrorDetails\s*=\s*true", "例外の詳細を画面に出している(内部情報の露出)"),
    ("中", r"verify\s*=\s*False", "TLS 証明書の検証を無効にしている"),
    ("中", r"cursor\.execute\s*\(\s*f[\"']|\.execute\s*\(\s*[\"'].*%s.*[\"']\s*%|\.execute\s*\(.*\.format\(", "文字列で組み立てた SQL。入力や LLM の出力が入らないか確認する"),
    ("低", r"store\s*=\s*True", "API 側に会話を保存する設定"),
]

FEATURE_PATTERNS = [
    ("ファイルのアップロード", r"st\.file_uploader|st\.camera_input|st\.audio_input", "拡張子、サイズ、中身の処理を確認(checklist 分野 6)"),
    ("URL の取得", r"requests\.(?:get|post)\s*\(|httpx\.(?:get|post|Client)|urllib\.request|aiohttp|WebBaseLoader|AsyncChromiumLoader",
     "取得先を利用者が指定できるか確認(SSRF。分野 6)"),
    ("共有キャッシュ", r"@st\.cache_(?:data|resource)|@st\.experimental_memo|@st\.experimental_singleton",
     "利用者のデータを引数や結果に持たないか確認(ユーザー間の混ざり。分野 5)"),
    ("ログイン", r"st\.login|st\.user\b|st\.experimental_user|streamlit_authenticator|hmac\.compare_digest|st\.secrets\[[\"']password",
     "認証の実装を確認(分野 2)"),
    ("ツール呼び出し", r"\btools\s*=\s*\[|function_call|bind_tools|AgentExecutor|create_react_agent|create_tool_calling_agent|@tool\b|mcp",
     "LLM が呼べるツールの権限を確認(分野 7)"),
    ("RAG・ベクトル検索", r"chroma|faiss|pinecone|qdrant|weaviate|pgvector|VectorStore|similarity_search|embeddings",
     "検索対象の文書が第三者の文章を含むか、アクセス制御があるか確認(分野 3、5)"),
    ("DB 接続", r"sqlite3\.connect|create_engine\(|psycopg|pymysql|SQLDatabase|st\.connection",
     "接続の権限、LLM が SQL を生成するか確認(分野 4)"),
    ("ファイルの書き込み", r"open\([^)]*[\"'][wa]b?[\"']|\.write_text\(|\.write_bytes\(|to_csv\(|to_json\(",
     "書き込み先に入力や LLM の出力が入らないか、機密を保存しないか確認(分野 5)"),
    ("グローバル変数への追加", r"^[A-Za-z_]\w*\s*=\s*(?:\[\]|\{\}|dict\(\)|list\(\))\s*$",
     "モジュール直下の変数に利用者のデータを追加すると、全員で共有される(分野 5)"),
]


def project_files(root: Path):
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS or part.endswith("-workspace") for part in rel.parts):
            continue
        if path.is_file() and (path.suffix in TEXT_SUFFIXES or path.name in TEXT_NAMES or path.name.startswith(".env")):
            yield path, rel


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def git(root: Path, *args: str):
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def gitignored(lines: list[str], names: tuple[str, ...]) -> bool:
    return any(l.strip().lstrip("/") in names for l in lines)


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    findings: list[tuple[str, str, str]] = []
    ok: list[str] = []
    unchecked: list[str] = []
    info: list[str] = []
    files = list(project_files(root))
    pyfiles = [(p, r) for p, r in files if p.suffix == ".py" and r.parts[0] not in ("tests", "test")]
    texts = {r.as_posix(): read(p) for p, r in files}

    # --- 対象の概要 ---
    uses_streamlit = any(re.search(r"^\s*(?:import streamlit|from streamlit)", t, re.M) for t in texts.values()) \
        or "streamlit" in texts.get("requirements.txt", "").lower()
    info.append(f"Streamlit を使用: {'はい' if uses_streamlit else 'いいえ(Streamlit のアプリではない可能性)'}")
    providers = sorted({name for name, pat in PROVIDERS.items()
                        for rel, t in texts.items() if rel.endswith(".py") and re.search(pat, t, re.M)})
    info.append("検出した LLM ライブラリ: " + (", ".join(providers) if providers else "なし(requirements や import を手で確認する)"))
    info.append("Dockerfile: " + ("あり" if any(r.name == "Dockerfile" for _, r in files) else "なし"))

    # --- 秘密の値 ---
    hits = []
    for rel, t in texts.items():
        if rel == ".env" or rel.endswith("secrets.toml"):
            continue  # 秘密の置き場所としては正しい。ただし .gitignore は別に調べる
        for no, line in enumerate(t.splitlines(), 1):
            for kind, pat in KEY_PATTERNS:
                if pat.search(line):
                    hits.append((f"{rel}:{no}", kind))
            m = ASSIGN_SECRET.search(line)
            if (m and rel.endswith(".py") and not any(w in m.group(1).lower() for w in PLACEHOLDER_WORDS)
                    and not any(pat.search(line) for _, pat in KEY_PATTERNS)):
                hits.append((f"{rel}:{no}", "秘密らしき変数に文字列が直接代入されている"))
    seen = set()
    for where, kind in hits:
        if (where, kind) in seen:
            continue
        seen.add((where, kind))
        findings.append(("緊急", where, f"{kind}(値は表示しない)。本物なら提供元の管理画面でキーを無効にして作り直す"))
    if not hits:
        ok.append("コード、README、設定に API キーらしき文字列は見つからなかった")

    # --- .gitignore と秘密のファイル ---
    ignore_lines = read(root / ".gitignore").splitlines()
    secret_files = [n for n in (".env", ".streamlit/secrets.toml") if (root / n).exists()]
    for name in secret_files:
        candidates = (name, name.split("/")[-1], ".env*", "*.env", "secrets.toml", ".streamlit/")
        if gitignored(ignore_lines, candidates):
            ok.append(f"{name} は .gitignore に入っている")
        else:
            findings.append(("高", ".gitignore", f"{name} が .gitignore にない。Git や Docker のイメージに秘密が入る"))
    for _, rel in files:
        if rel.name == ".env" or rel.as_posix().endswith(".streamlit/secrets.toml"):
            has_value = any(re.match(r"\s*[\w.]*(?:key|token|secret|password)[\w.]*\s*=\s*\S", l, re.I)
                            for l in read(root / rel).splitlines())
            info.append(f"{rel.as_posix()}: 秘密の値が{'設定されている' if has_value else '設定されていない'}(値は表示しない)")

    # --- Git ---
    if git(root, "rev-parse", "--is-inside-work-tree") is None:
        unchecked.append("Git の追跡状態と履歴(Git で管理されていない、または git が使えない)")
    else:
        tracked = (git(root, "ls-files", ".env", ".streamlit/secrets.toml") or "").split()
        for t in tracked:
            findings.append(("緊急", t, "秘密を含むファイルが Git で追跡されている。キーを作り直す"))
        past = (git(root, "log", "--all", "--oneline", "--", ".env", ".streamlit/secrets.toml") or "").strip()
        if past and not tracked:
            findings.append(("緊急", ".env / secrets.toml", "秘密を含むファイルが Git の履歴に残っている。キーを作り直す"))
        if not tracked and not past:
            ok.append(".env と secrets.toml は Git の追跡にも履歴にもない")

    # --- Streamlit の公開設定 ---
    config = root / ".streamlit" / "config.toml"
    server: dict = {}
    if config.exists():
        try:
            server = tomllib.loads(read(config)).get("server", {})
        except tomllib.TOMLDecodeError:
            findings.append(("低", ".streamlit/config.toml", "設定ファイルを読めない"))
    address = server.get("address")
    if address in ("localhost", "127.0.0.1", "::1"):
        ok.append(f"server.address = {address}(その PC からだけ開ける)")
    else:
        findings.append(("要確認", ".streamlit/config.toml",
                         f"server.address が {address or '未設定'}。同じネットワークからも開ける。認証なしなら API キーを使われる(公開範囲によって重大度が変わる)"))
    for name in ("enableXsrfProtection", "enableCORS"):
        if server.get(name) is False:
            findings.append(("中", ".streamlit/config.toml", f"{name} が無効になっている"))
    for rel, t in texts.items():
        for no, line in enumerate(t.splitlines(), 1):
            m = re.search(r"--server\.address[ =]+(\S+)", line)
            if m and m.group(1).strip("\"'`,") not in ("localhost", "127.0.0.1"):
                findings.append(("要確認", f"{rel}:{no}", f"起動コマンドで server.address を {m.group(1)} にしている"))
            if re.search(r"--server\.enable(?:Xsrf|CORS)\w*[ =]+false", line, re.I):
                findings.append(("中", f"{rel}:{no}", "XSRF/CORS の保護を無効にする起動オプション"))

    # --- Docker ---
    dockerfile = next(((p, r) for p, r in files if r.name == "Dockerfile"), None)
    if dockerfile:
        dtext = read(dockerfile[0])
        for no, line in enumerate(dtext.splitlines(), 1):
            if re.match(r"\s*(?:ENV|ARG)\s+\w*(?:KEY|TOKEN|SECRET|PASSWORD)\w*[ =]+\S", line, re.I):
                findings.append(("高", f"{dockerfile[1].as_posix()}:{no}", "ENV/ARG に秘密を埋め込んでいる(イメージの履歴に残る)"))
        if not re.search(r"^\s*USER\s+(?!root)\S+", dtext, re.M):
            findings.append(("低", dockerfile[1].as_posix(), "USER の指定がなく、root で動く"))
        di = read(root / ".dockerignore").splitlines()
        if not gitignored(di, (".env", ".env*", "*.env")):
            findings.append(("中", ".dockerignore", ".env が .dockerignore にない。COPY でイメージに入る可能性がある"))

    # --- コードの危険なパターンと機能 ---
    for path, rel in pyfiles:
        for no, line in enumerate(read(path).splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for sev, pat, msg in CODE_PATTERNS:
                if re.search(pat, line, re.I if "key" in pat else 0):
                    findings.append((sev, f"{rel.as_posix()}:{no}", msg))
    features: dict[str, list[str]] = {}
    for path, rel in pyfiles:
        for no, line in enumerate(read(path).splitlines(), 1):
            for name, pat, _ in FEATURE_PATTERNS:
                if re.search(pat, line, re.I if name == "ツール呼び出し" else 0):
                    features.setdefault(name, []).append(f"{rel.as_posix()}:{no}")

    # --- 依存ファイル ---
    reqs = [r for _, r in files if r.name in ("requirements.txt", "pyproject.toml", "Pipfile", "poetry.lock", "uv.lock")]
    info.append("依存ファイル: " + (", ".join(r.as_posix() for r in reqs) if reqs else "見つからない"))
    unpinned = [l.strip() for l in texts.get("requirements.txt", "").splitlines()
                if l.strip() and not l.startswith(("#", "-")) and "==" not in l]
    if unpinned:
        info.append(f"バージョンが固定されていない依存: {len(unpinned)} 件(範囲指定または指定なし)")
    unchecked.append("依存ライブラリの既知の脆弱性(pip-audit で別に確認する)")
    unchecked.append("プロンプトインジェクション、LLM の出力の扱い、認証の実装(コードを読んで確認する)")

    order = {"緊急": 0, "高": 1, "要確認": 2, "中": 3, "低": 4}
    findings.sort(key=lambda f: order.get(f[0], 5))
    print("## 自動スキャンの結果\n")
    print("### 対象の概要")
    for i in info:
        print(f"- {i}")
    print("\n### 要確認の項目(重大度は使われ方で決まる)")
    for sev, where, msg in findings or [("-", "-", "なし")]:
        print(f"- [{sev}] {where}: {msg}")
    print("\n### 検出した機能(該当する分野を checklist.md で確認する)")
    desc = {n: d for n, _, d in FEATURE_PATTERNS}
    if features:
        for name, locs in features.items():
            shown = ", ".join(locs[:4]) + (f" ほか{len(locs) - 4}件" if len(locs) > 4 else "")
            print(f"- {name}: {shown} → {desc[name]}")
    else:
        print("- なし")
    print("\n### 問題なし")
    for i in ok or ["(なし)"]:
        print(f"- {i}")
    print("\n### 自動では確認できなかった項目")
    for i in unchecked:
        print(f"- {i}")
    return 1 if any(f[0] in ("緊急", "高") for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
