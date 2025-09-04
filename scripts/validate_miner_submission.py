import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SUBMISSIONS_DIR = (
    ROOT / "src" / "hfp_challenge" / "challenge" / "fingerprinter" / "src" / "submissions"
)

REQUIRED_FILES = {
    "initializer.py": {"initialize_db": 1},
    "metrics_collector.py": {"preprocess_metrics": 1},
    "linker.py": {"generate_fingerprint": 1, "generate_and_link": 2},
}

LINE_LIMIT = 1000
ALLOWED_TOP_LEVEL_MODULES = {
    "sqlite3",
    "logging",
    "pathlib",
    "typing",
    "hashlib",
    "json",
}


def _get_top_level_imports(tree: ast.AST) -> set[str]:
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module.split(".")[0])
    return imports


def _check_file(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.exists():
        return [f"Missing required file: {path.name}"]

    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) > LINE_LIMIT:
        errors.append(f"{path.name} exceeds line limit ({len(lines)} > {LINE_LIMIT})")

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as exc:
        errors.append(f"{path.name} has syntax error: {exc}")
        return errors

    imports = _get_top_level_imports(tree)
    disallowed = sorted(imports - ALLOWED_TOP_LEVEL_MODULES)
    if disallowed:
        errors.append(f"{path.name} uses disallowed imports: {', '.join(disallowed)}")

    fn_arity = REQUIRED_FILES[path.name]
    defined = {
        node.name: len(node.args.args)
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }
    for fn_name, arity in fn_arity.items():
        if fn_name not in defined:
            errors.append(f"{path.name} missing required function: {fn_name}")
        elif defined[fn_name] != arity:
            errors.append(
                f"{path.name} function {fn_name} has wrong arity "
                f"({defined[fn_name]} != {arity})"
            )

    return errors


def main() -> None:
    errors: list[str] = []
    for file_name in REQUIRED_FILES:
        errors.extend(_check_file(SUBMISSIONS_DIR / file_name))

    if errors:
        print("FAILED")
        for err in errors:
            print(f"- {err}")
        raise SystemExit(1)

    print("PASS")
    print("Submission package is contract-ready.")


if __name__ == "__main__":
    main()
