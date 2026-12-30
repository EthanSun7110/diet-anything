"""Static + AST scanner tuned to avoid false positives on real frameworks."""

from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import tokenize
from pathlib import Path
from typing import Iterable

from .models import BloatFinding, ScanReport

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "out",
    "target",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".astro",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "coverage",
    ".idea",
    ".vscode",
    ".diet-sandbox",
}

# Directories whose files are invoked by frameworks, CLIs, or migration runners rather than direct imports
CONVENTION_DIRS = {
    "migrations",
    "alembic",
    "versions",
    "scripts",
    "bin",
    "cmd",
    "examples",
    "benchmarks",
    "docs",
    "fixtures",
    "commands",
    "management",
    "pages",
    "routes",
}

LANG_EXTS: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
}

# File stems commonly loaded automatically by web frameworks, build tools, or test runners
CONVENTION_STEMS = {
    "main",
    "index",
    "cli",
    "app",
    "server",
    "wsgi",
    "asgi",
    "manage",
    "setup",
    "conftest",
    "lib",
    "mod",
    "__init__",
    "__main__",
    # Next.js / Nuxt / SvelteKit / Remix / Astro file-system routing
    "page",
    "layout",
    "route",
    "loading",
    "error",
    "not-found",
    "template",
    "default",
    "middleware",
    "instrumentation",
    "opengraph-image",
    "robots",
    "sitemap",
    "+page",
    "+layout",
    "+server",
    "+error",
    # Django / Celery / FastAPI / pytest conventions
    "models",
    "views",
    "urls",
    "admin",
    "apps",
    "signals",
    "tasks",
    "celery",
    "settings",
    "forms",
    "serializers",
    "permissions",
    "gunicorn",
}

# Packages frequently referenced implicitly by bundlers, CSS pipelines, ORMs, or runtimes
IMPLICIT_NPM_PACKAGES = {
    "typescript",
    "tslib",
    "react",
    "react-dom",
    "next",
    "nuxt",
    "vite",
    "postcss",
    "autoprefixer",
    "tailwindcss",
    "sharp",
    "pg",
    "pg-hstore",
    "mysql2",
    "sqlite3",
    "better-sqlite3",
    "dotenv",
    "cross-env",
    "rimraf",
    "husky",
    "lint-staged",
    "prettier",
    "eslint",
}

EXEMPT_BASE_CLASSES = {
    "TestCase",
    "BaseModel",
    "TypedDict",
    "Protocol",
    "Enum",
    "IntEnum",
    "StrEnum",
    "ABC",
    "Exception",
    "RuntimeError",
    "ValueError",
}

DEBUG_JS_RE = re.compile(r"^\s*(console\.(log|debug)|fmt\.Print|dbg!|debugger\b)", re.MULTILINE)
TODO_TOKEN_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")
JS_IMPORT_RE = re.compile(
    r"""(?:import\s+[\s\S]*?\s+from\s+|import\s+|export\s+[\s\S]*?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]"""
)
JS_DYNAMIC_IMPORT_RE = re.compile(r"""import\s*\(\s*['"]([^'"]+)['"]\s*\)""")
JS_EXPORT_RE = re.compile(
    r"^\s*export\s+(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)


def _is_test_file(rel_path: str) -> bool:
    low = rel_path.lower().replace("\\", "/")
    parts = low.split("/")
    name = parts[-1]
    return (
        "test" in parts
        or "tests" in parts
        or "__tests__" in parts
        or "e2e" in parts
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("_test.go")
        or ".test." in name
        or ".spec." in name
    )


def _is_config_or_convention_file(rel_path: str) -> bool:
    low = rel_path.lower().replace("\\", "/")
    parts = low.split("/")
    name = parts[-1]
    stem = Path(name).stem

    if _is_test_file(rel_path):
        return True
    if stem in CONVENTION_STEMS:
        return True
    if any(p in CONVENTION_DIRS for p in parts[:-1]):
        return True
    if ".config." in name or name.startswith(".") or name.endswith("rc.js") or name.endswith("rc.cjs"):
        return True
    if name.endswith(".d.ts"):
        return True
    # Next.js App Router dynamic segments or route files inside app/
    if "app" in parts and stem in {"page", "layout", "route", "loading", "error", "template", "default"}:
        return True
    return False


def _iter_source_files(root: Path) -> Iterable[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".diet")]
        for fn in filenames:
            p = Path(dirpath) / fn
            if p.suffix.lower() in LANG_EXTS:
                yield p


def _count_python_lines_and_todos(text: str) -> tuple[int, int, int, int]:
    """Use Python's real tokenizer so string constants are NEVER miscounted as comments or TODOs."""
    non_empty_lines = {idx for idx, line in enumerate(text.splitlines(), start=1) if line.strip()}
    comment_lines: set[int] = set()
    todo_hits = 0

    # Collect true docstring line spans from AST (module / class / function docstrings only)
    try:
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    doc_node = node.body[0]
                    for ln in range(doc_node.lineno, (doc_node.end_lineno or doc_node.lineno) + 1):
                        if ln in non_empty_lines:
                            comment_lines.add(ln)
    except SyntaxError:
        pass

    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for tok_type, tok_str, start, _, _ in tokens:
            if tok_type == tokenize.COMMENT:
                if start[0] in non_empty_lines:
                    comment_lines.add(start[0])
                todo_hits += len(TODO_TOKEN_RE.findall(tok_str))
    except (tokenize.TokenError, IndentationError):
        pass

    total_non_empty = len(non_empty_lines)
    comment_loc = len(comment_lines)
    code_loc = max(0, total_non_empty - comment_loc)
    return total_non_empty, code_loc, comment_loc, todo_hits


def _count_generic_lines_and_todos(text: str) -> tuple[int, int, int, int]:
    total_non_empty = 0
    comment_loc = 0
    todo_hits = 0
    in_block = False
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        total_non_empty += 1
        if in_block:
            comment_loc += 1
            todo_hits += len(TODO_TOKEN_RE.findall(s))
            if "*/" in s:
                in_block = False
        elif s.startswith("//"):
            comment_loc += 1
            todo_hits += len(TODO_TOKEN_RE.findall(s))
        elif s.startswith("/*"):
            comment_loc += 1
            todo_hits += len(TODO_TOKEN_RE.findall(s))
            if "*/" not in s:
                in_block = True
    code_loc = max(0, total_non_empty - comment_loc)
    return total_non_empty, code_loc, comment_loc, todo_hits


def _grade_from_score(score: int) -> tuple[str, str]:
    if score <= 10:
        return "A+", "Lean"
    if score <= 22:
        return "A", "Clean"
    if score <= 38:
        return "B", "Mild bloat"
    if score <= 58:
        return "C", "Overweight"
    if score <= 78:
        return "D", "Heavy bloat"
    return "F", "Severe bloat"


class _PythonRepoIndex:
    """Repo-wide AST symbol reference index so strings/comments never fake symbol usage."""

    def __init__(self) -> None:
        self.trees: dict[str, ast.Module] = {}
        # symbol -> set of (rel_path, lineno) where referenced in Load/Attribute/Import
        self.refs: dict[str, list[tuple[str, int]]] = {}
        self.imported_modules: set[str] = set()
        self.exported_in_all: dict[str, set[str]] = {}
        self.print_calls: dict[str, int] = {}

    def add_file(self, rel_path: str, text: str) -> None:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return
        self.trees[rel_path] = tree
        exported: set[str] = set()
        prints = 0

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = alias.name.split(".")
                    self.imported_modules.update(parts)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    self.imported_modules.update(node.module.split("."))
                for alias in node.names:
                    self.imported_modules.add(alias.name)
                    self.refs.setdefault(alias.name, []).append((rel_path, node.lineno))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                self.refs.setdefault(node.id, []).append((rel_path, node.lineno))
                if node.id == "print":
                    prints += 1
            elif isinstance(node, ast.Attribute):
                self.refs.setdefault(node.attr, []).append((rel_path, node.lineno))
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id == "__all__":
                        if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                    exported.add(elt.value)
                                    self.imported_modules.add(elt.value)

        self.exported_in_all[rel_path] = exported
        self.print_calls[rel_path] = prints


def _base_name(expr: ast.expr) -> str:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    if isinstance(expr, ast.Subscript):
        return _base_name(expr.value)
    return ""


def _analyze_python_files(py_index: _PythonRepoIndex, findings: list[BloatFinding]) -> None:
    all_global_exports = set().union(*py_index.exported_in_all.values()) if py_index.exported_in_all else set()

    for rel_path, tree in py_index.trees.items():
        if _is_test_file(rel_path):
            continue
        norm_parts = rel_path.lower().replace("\\", "/").split("/")
        if any(p in {"migrations", "alembic", "versions"} for p in norm_parts[:-1]):
            continue

        file_exports = py_index.exported_in_all.get(rel_path, set())
        stem = Path(rel_path).stem

        # 1. Unused top-level single imports (skip __init__.py re-export files)
        if stem != "__init__":
            used_names_in_file: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    used_names_in_file.add(node.id)
                elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    used_names_in_file.add(node.value.id)

            for node in tree.body:
                if isinstance(node, ast.Import) and len(node.names) == 1:
                    alias = node.names[0]
                    bound = alias.asname or alias.name.split(".")[0]
                    if bound not in used_names_in_file and bound not in file_exports and not bound.startswith("_"):
                        loc = (node.end_lineno or node.lineno) - node.lineno + 1
                        if loc == 1:
                            findings.append(
                                BloatFinding(
                                    category="unused_import",
                                    severity="medium",
                                    path=rel_path,
                                    line=node.lineno,
                                    symbol=bound,
                                    estimated_loc=1,
                                    message=f"Unused import `{bound}`.",
                                    safe_auto_cut=True,
                                )
                            )
                elif isinstance(node, ast.ImportFrom) and node.module != "__future__" and len(node.names) == 1:
                    alias = node.names[0]
                    if alias.name == "*":
                        continue
                    bound = alias.asname or alias.name
                    if bound not in used_names_in_file and bound not in file_exports and not bound.startswith("_"):
                        loc = (node.end_lineno or node.lineno) - node.lineno + 1
                        if loc == 1:
                            findings.append(
                                BloatFinding(
                                    category="unused_import",
                                    severity="medium",
                                    path=rel_path,
                                    line=node.lineno,
                                    symbol=bound,
                                    estimated_loc=1,
                                    message=f"Unused import `{bound}` from `{node.module or '.'}`.",
                                    safe_auto_cut=True,
                                )
                            )

        top_defs = [
            n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]

        # 2. Single-function pass-through wrapper detection
        if len(top_defs) == 1 and isinstance(top_defs[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn = top_defs[0]
            if not fn.decorator_list:
                body = [
                    stmt
                    for stmt in fn.body
                    if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
                ]
                if len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Call):
                    loc = max(1, (fn.end_lineno or fn.lineno) - fn.lineno + 1)
                    findings.append(
                        BloatFinding(
                            category="thin_wrapper",
                            severity="medium",
                            path=rel_path,
                            line=fn.lineno,
                            symbol=fn.name,
                            estimated_loc=loc + 2,
                            message=f"Pass-through wrapper `{fn.name}()` only forwards to another call.",
                            safe_auto_cut=False,
                        )
                    )

        # 3. Unused top-level functions & classes (exempt decorated routes/hooks, __all__, schema/model classes)
        for node in top_defs:
            name = node.name
            if name.startswith("__") or name in {"main", "setup", "teardown"}:
                continue
            if name in file_exports or name in all_global_exports:
                continue
            # Never mark decorated functions/classes as dead (FastAPI @app.get, @pytest.fixture, @celery.task, etc.)
            if getattr(node, "decorator_list", None):
                continue
            # Exempt schema/enum/test/exception subclasses often used for declarative registration
            if isinstance(node, ast.ClassDef):
                bases = {_base_name(b) for b in node.bases}
                if bases & EXEMPT_BASE_CLASSES:
                    continue

            refs = py_index.refs.get(name, [])
            # Filter out recursive self-calls inside the definition's own line span
            start_ln = node.lineno
            end_ln = node.end_lineno or node.lineno
            external_refs = [
                (p, ln) for (p, ln) in refs if not (p == rel_path and start_ln <= ln <= end_ln)
            ]
            if not external_refs:
                loc = max(1, end_ln - start_ln + 1)
                findings.append(
                    BloatFinding(
                        category="dead_code",
                        severity="high",
                        path=rel_path,
                        line=node.lineno,
                        symbol=name,
                        estimated_loc=loc,
                        message=f"`{name}` is defined at top level but never referenced anywhere in the repo.",
                        safe_auto_cut=True,
                    )
                )


def _detect_duplicates(file_texts: dict[str, str], window_size: int = 8) -> list[BloatFinding]:
    seen: dict[str, list[tuple[str, int]]] = {}
    for rel_path, text in file_texts.items():
        if _is_test_file(rel_path):
            continue
        norm_lines: list[tuple[int, str]] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            s = re.sub(r"\s+", " ", line.strip())
            if not s or s.startswith(("#", "//", "/*", "*", "import ", "from ")):
                continue
            norm_lines.append((idx, s))
        if len(norm_lines) < window_size:
            continue
        for i in range(0, len(norm_lines) - window_size + 1, window_size):
            chunk = "\n".join(line for _, line in norm_lines[i : i + window_size])
            if len(chunk) < 150:
                continue
            digest = hashlib.md5(chunk.encode("utf-8")).hexdigest()
            seen.setdefault(digest, []).append((rel_path, norm_lines[i][0]))

    findings: list[BloatFinding] = []
    reported: set[tuple[str, int]] = set()
    for locs in seen.values():
        if len(locs) < 2:
            continue
        first_path, first_line = locs[0]
        for dup_path, dup_line in locs[1:]:
            if (dup_path, dup_line) in reported:
                continue
            reported.add((dup_path, dup_line))
            findings.append(
                BloatFinding(
                    category="duplicate_block",
                    severity="medium",
                    path=dup_path,
                    line=dup_line,
                    estimated_loc=window_size,
                    message=f"Duplicate {window_size}+ line block matches `{first_path}:{first_line}`.",
                    safe_auto_cut=False,
                )
            )
            if len(findings) >= 25:
                return findings
    return findings


def _check_unused_package_json_deps(root: Path, source_corpus: str) -> list[BloatFinding]:
    pkg_path = root / "package.json"
    if not pkg_path.is_file():
        return []
    try:
        pkg_raw = pkg_path.read_text(encoding="utf-8", errors="ignore")
        pkg = json.loads(pkg_raw)
    except (OSError, json.JSONDecodeError):
        return []

    deps = pkg.get("dependencies", {})
    if not isinstance(deps, dict) or not deps:
        return []

    # Also read config, CSS, HTML, YAML, and package.json scripts so build/CSS deps aren't falsely accused
    extra_parts = [json.dumps(pkg.get("scripts", {}))]
    config_exts = {".json", ".js", ".cjs", ".mjs", ".ts", ".css", ".scss", ".html", ".yml", ".yaml"}
    for p in root.iterdir():
        if p.is_file() and p.name != "package.json" and p.suffix.lower() in config_exts and p.stat().st_size < 200_000:
            try:
                extra_parts.append(p.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    full_corpus = source_corpus + "\n" + "\n".join(extra_parts)

    findings: list[BloatFinding] = []
    for dep_name in deps:
        if dep_name in IMPLICIT_NPM_PACKAGES or dep_name.startswith("@types/"):
            continue
        short = dep_name.split("/")[-1]
        if dep_name not in full_corpus and short not in full_corpus:
            findings.append(
                BloatFinding(
                    category="unused_dep",
                    severity="high",
                    path="package.json",
                    symbol=dep_name,
                    estimated_loc=1,
                    message=f"`{dep_name}` in dependencies is not referenced in source, scripts, or configs.",
                    safe_auto_cut=True,
                )
            )
    return findings


def scan_repository(root_dir: str | Path) -> ScanReport:
    """Scan a repository and return a ScanReport."""
    root = Path(root_dir).resolve()
    files = sorted(_iter_source_files(root))

    file_texts: dict[str, str] = {}
    file_stats: dict[str, tuple[int, int, int, int]] = {}
    lang_breakdown: dict[str, int] = {}
    total_loc = 0
    total_code = 0
    total_comments = 0

    py_index = _PythonRepoIndex()

    for fp in files:
        rel = fp.relative_to(root).as_posix()
        try:
            text = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        ext = fp.suffix.lower()
        file_texts[rel] = text
        if ext == ".py":
            stats = _count_python_lines_and_todos(text)
            py_index.add_file(rel, text)
        else:
            stats = _count_generic_lines_and_todos(text)

        file_stats[rel] = stats
        non_empty, code_loc, comment_loc, _ = stats
        total_loc += non_empty
        total_code += code_loc
        total_comments += comment_loc
        lang = LANG_EXTS[ext]
        lang_breakdown[lang] = lang_breakdown.get(lang, 0) + non_empty

    findings: list[BloatFinding] = []
    _analyze_python_files(py_index, findings)

    all_imported_tokens: set[str] = set(py_index.imported_modules)
    all_corpus = "\n".join(file_texts.values())

    # JS/TS imports & exports + generic per-file checks
    for rel, text in file_texts.items():
        ext = Path(rel).suffix.lower()
        non_empty, code_loc, comment_loc, todo_hits = file_stats[rel]

        if ext in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
            for match in JS_IMPORT_RE.findall(text) + JS_DYNAMIC_IMPORT_RE.findall(text):
                all_imported_tokens.add(Path(match).stem)
                all_imported_tokens.add(match)
            if not _is_config_or_convention_file(rel):
                for sym in JS_EXPORT_RE.findall(text):
                    if len(re.findall(rf"\b{re.escape(sym)}\b", all_corpus)) <= 1:
                        findings.append(
                            BloatFinding(
                                category="dead_code",
                                severity="medium",
                                path=rel,
                                symbol=sym,
                                estimated_loc=8,
                                message=f"Exported `{sym}` is not referenced elsewhere in the repository.",
                                safe_auto_cut=False,
                            )
                        )

        # Comment wall check (only real comments/docstrings, >= 40 lines, >= 55% comments)
        if non_empty >= 40 and comment_loc / max(1, non_empty) >= 0.55 and not _is_test_file(rel):
            findings.append(
                BloatFinding(
                    category="comment_bloat",
                    severity="low",
                    path=rel,
                    estimated_loc=int(comment_loc * 0.5),
                    message=f"{int((comment_loc / non_empty) * 100)}% of non-empty lines are comments/docstrings.",
                    safe_auto_cut=False,
                )
            )

        if code_loc >= 600 and not _is_test_file(rel):
            findings.append(
                BloatFinding(
                    category="mega_file",
                    severity="medium",
                    path=rel,
                    estimated_loc=int(code_loc * 0.15),
                    message=f"Large file ({code_loc} code LOC) — check for accumulated dead branches.",
                    safe_auto_cut=False,
                )
            )

        if not _is_test_file(rel) and Path(rel).stem.lower() not in {"cli", "demo", "main", "logger", "console"}:
            debug_hits = (
                py_index.print_calls.get(rel, 0)
                if ext == ".py"
                else len(DEBUG_JS_RE.findall(text))
            )
            if debug_hits >= 4 or todo_hits >= 5:
                findings.append(
                    BloatFinding(
                        category="debug_clutter",
                        severity="low",
                        path=rel,
                        estimated_loc=debug_hits + todo_hits,
                        message=f"Leftover debug noise ({debug_hits} print/log calls, {todo_hits} TODO/FIXME comments).",
                        safe_auto_cut=False,
                    )
                )

    # Orphan file check (skipping framework routes, configs, migrations, entrypoints)
    # If the project has a pyproject.toml / setup.py declaring a library package under src/<pkg>/,
    # its top-level modules may be public API, but internal unimported modules are still candidates.
    for rel, text in file_texts.items():
        if _is_config_or_convention_file(rel):
            continue
        stem = Path(rel).stem
        other_refs = sum(
            1
            for other_rel, other_text in file_texts.items()
            if other_rel != rel and re.search(rf"\b{re.escape(stem)}\b", other_text)
        )
        if stem not in all_imported_tokens and other_refs == 0:
            non_empty = file_stats[rel][0]
            findings.append(
                BloatFinding(
                    category="orphan_file",
                    severity="high",
                    path=rel,
                    estimated_loc=non_empty,
                    message=f"`{rel}` ({non_empty} LOC) is never imported or mentioned by any other file.",
                    safe_auto_cut=True,
                )
            )

    findings.extend(_detect_duplicates(file_texts))
    findings.extend(_check_unused_package_json_deps(root, all_corpus))

    raw_cuttable = sum(f.estimated_loc for f in findings)
    estimated_cuttable = min(int(total_loc * 0.85), raw_cuttable) if total_loc > 0 else 0

    if total_loc == 0:
        bloat_score = 0
    else:
        ratio_score = (estimated_cuttable / total_loc) * 110.0
        high_bonus = sum(4 for f in findings if f.severity == "high")
        bloat_score = max(0, min(100, int(round(ratio_score + min(24, high_bonus)))))

    grade, verdict = _grade_from_score(bloat_score)

    return ScanReport(
        root=str(root),
        repo_name=root.name,
        total_files=len(file_texts),
        total_loc=total_loc,
        code_loc=total_code,
        comment_loc=total_comments,
        bloat_score=bloat_score,
        grade=grade,
        verdict=verdict,
        estimated_cuttable_loc=estimated_cuttable,
        findings=findings,
        language_breakdown=lang_breakdown,
    )
