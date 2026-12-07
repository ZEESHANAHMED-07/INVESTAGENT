import ast
import pathlib

USER = '"test-user"'
SERVICE_METHODS = {"ingest_pdf", "retrieve", "list_documents", "delete_document"}
FILES = ["tests/test_rag.py", "tests/eval/test_retrieval_eval.py"]


def patch(path):
    p = pathlib.Path(path)
    with p.open(encoding="utf-8", newline="") as fh:
        src = fh.read()
    lines = src.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))

    def pos(lineno, col):
        line = lines[lineno - 1]
        return starts[lineno - 1] + len(line.encode("utf-8")[:col].decode("utf-8"))

    edits = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        has_user = any(k.arg == "user_id" for k in node.keywords)
        is_method = isinstance(f, ast.Attribute) and f.attr in SERVICE_METHODS
        is_record = isinstance(f, ast.Name) and f.id == "DocumentRecord"
        if (is_method or is_record) and not has_user:
            close = pos(node.end_lineno, node.end_col_offset) - 1
            assert src[close] == ")", (path, node.lineno)
            j = close - 1
            while src[j].isspace():
                j -= 1
            if src[j] == "(":
                text = f"user_id={USER}"
            elif src[j] == ",":
                text = f" user_id={USER},"
            else:
                text = f", user_id={USER}"
            edits.append((j + 1, text))
        elif isinstance(f, ast.Attribute) and f.attr == "worker_documents" and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Dict):
                brace = pos(arg.lineno, arg.col_offset)
                body = src[brace: pos(arg.end_lineno, arg.end_col_offset)]
                if src[brace] == "{" and '"user_id"' not in body:
                    edits.append((brace + 1, f'"user_id": {USER}, '))
    for at, text in sorted(edits, reverse=True):
        src = src[:at] + text + src[at:]
    with p.open("w", encoding="utf-8", newline="") as fh:
        fh.write(src)
    print(path, "edits:", len(edits))


for f in FILES:
    patch(f)