import os, re

MAX_LINES = 200
MAX_GREP_MATCHES = 50
MAX_CHARS = 4000

def add(a, b):
    return str(a + b)

'''
def repo_root():
    root = os.environ.get("HARNESS_REPO")
    if not root:
        raise RuntimeError("HARNESS_REPO is not set")
    return root
'''
    
def _safe(rel, root=None):
    if not root:
        raise ValueError("root is required")
    base = os.path.abspath(root)
    p = os.path.abspath(os.path.join(base, rel))
    if os.path.commonpath([base, p]) != base:
        raise ValueError(f"path escapes repo: {rel}")
    return p

def read_file(path, start=1, end=None, root=None):
    try:
        p = _safe(path, root=root)
        with open(p, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        if start < 1:
            start = 1
        if start > len(lines):
            return f"ERROR: start={start} beyond EOF (file has {len(lines)} lines)"
        if end is None or end < start:
            end = start + MAX_LINES - 1
        end = min(end, len(lines))
        out = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
        if end < len(lines):
            out.append(f"... (truncated; file has {len(lines)} lines)")
        return "\n".join(out)[:MAX_CHARS]
    except Exception as e:
        return f"ERROR: {e}"

def grep(pattern, path=".", root=None):
    try:
        rx = re.compile(pattern)
    except re.error as e:
        return f"ERROR: bad regex: {e}"
    try:
        base = _safe(path, root=root)
    except Exception as e:
        return f"ERROR: {e}"

    if os.path.isfile(base):
        files = [base]
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
            files += [os.path.join(dirpath, n) for n in filenames]

    hits = []
    base_abs = os.path.abspath(root)
    for fp in files:
        try:
            with open(fp, encoding="utf-8", errors="replace") as f:
                for lineno, line in enumerate(f, 1):
                    if rx.search(line):
                        rel = os.path.relpath(fp, base_abs).replace("\\", "/")
                        hits.append(f"{rel}:{lineno}: {line.rstrip()}")
                        if len(hits) >= MAX_GREP_MATCHES:
                            hits.append(f"... (truncated at {MAX_GREP_MATCHES} matches)")
                            return "\n".join(hits)[:MAX_CHARS]
        except (OSError, UnicodeError):
            continue
    return "\n".join(hits)[:MAX_CHARS] if hits else "no matches"


TOOLS = [
    {"type": "function", "function": {
        "name": "add",
        "description": "计算两个整数的和，需要做加法时调用它，不要自己心算。",
        "parameters": {"type": "object",
                       "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                       "required": ["a", "b"]}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "读取仓库内文件的指定行区间（行号从 1 开始），返回带行号的内容。",
        "parameters": {"type": "object",
                       "properties": {
                           "path": {"type": "string", "description": "相对仓库根目录的路径"},
                           "start": {"type": "integer", "description": "起始行，默认 1"},
                           "end": {"type": "integer", "description": "结束行（含），默认 start+199"}},
                       "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "grep",
        "description": "在仓库内用正则搜索文本，返回 file:line: content 列表。",
        "parameters": {"type": "object",
                       "properties": {
                           "pattern": {"type": "string"},
                           "path": {"type": "string", "description": "目录或文件，默认 ."}},
                       "required": ["pattern"]}}},
]

FUNCS = {"add": add, "read_file": read_file, "grep": grep}

_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool}

def dispatch(name, arguments, root=None):
    """把模型的 tool_call 派发到具体函数；出错时返回 ERROR 字符串，不抛异常。"""
    tool = next((t for t in TOOLS if t["function"]["name"] == name), None)
    if tool is None or name not in FUNCS:
        return f"ERROR: unknown tool '{name}'"
    if not isinstance(arguments, dict):
        return "ERROR: arguments must be a JSON object"

    params = tool["function"]["parameters"]
    for key in params.get("required", []):
        if key not in arguments:
            return f"ERROR: missing required argument '{key}'"
    for key, value in arguments.items():
        spec = params["properties"].get(key)
        if spec is None:
            return f"ERROR: unexpected argument '{key}'"
        expect = _TYPES.get(spec.get("type"))
        if expect and not isinstance(value, expect):
            return f"ERROR: argument '{key}' should be {spec['type']}"    
    try:
        if name in ("read_file", "grep"):
            return FUNCS[name](**arguments, root=root)
        return FUNCS[name](**arguments)
    except Exception as e:
        return f"ERROR: {e}"