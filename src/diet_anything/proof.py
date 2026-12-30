"""Safe-cut proof engine: isolate in git worktree or temp copy, cut atomically, revert on red."""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .models import BloatFinding, CutAttempt, ProofReport
from .scanner import IGNORED_DIRS, scan_repository

EMPTY_TEST_PATTERNS = (
    re.compile(r"Ran\s+0\s+tests", re.IGNORECASE),
    re.compile(r"no\s+tests\s+ran", re.IGNORECASE),
    re.compile(r"collected\s+0\s+items", re.IGNORECASE),
    re.compile(r"0\s+passing", re.IGNORECASE),
)

TRIVIAL_COMMANDS = {"true", "echo", "rem", ":", "exit 0"}


def _looks_like_empty_test_run(cmd: str, output: str) -> str:
    stripped = cmd.strip().lower()
    if stripped in TRIVIAL_COMMANDS or stripped.startswith("echo "):
        return f"Test command `{cmd}` does not execute real tests."
    for pat in EMPTY_TEST_PATTERNS:
        if pat.search(output):
            return "Test runner reported 0 tests executed."
    return ""


def _run_cmd(cmd: str, cwd: Path, timeout: int = 180) -> tuple[bool, int, str]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        ok = proc.returncode == 0
        out = (proc.stdout + "\n" + proc.stderr).strip()
        return ok, elapsed_ms, out[-600:]
    except subprocess.TimeoutExpired:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return False, elapsed_ms, "Command timed out"


def _has_clean_git_repo(root: Path) -> bool:
    """Use git worktree only when git exists AND working tree has a commit HEAD."""
    if shutil.which("git") is None:
        return False
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return False
    # If working tree has uncommitted edits, temp_copy tests the exact current files on disk
    dirty = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    return dirty.returncode == 0 and dirty.stdout.strip() == ""


SHARED_DIRS = ("node_modules", ".venv", "venv")


def _link_dir(src: Path, dst: Path) -> bool:
    try:
        os.symlink(src, dst, target_is_directory=True)
        return True
    except OSError:
        if os.name == "nt":
            r = subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], capture_output=True)
            return r.returncode == 0
        return False


def _prepare_sandbox_env(root: Path, sandbox: Path) -> list[Path]:
    """Link installed deps and copy .env files so the test command behaves like it does in the real repo."""
    links: list[Path] = []
    for name in SHARED_DIRS:
        src = root / name
        dst = sandbox / name
        if src.is_dir() and not dst.exists() and _link_dir(src, dst):
            links.append(dst)
    for p in root.glob(".env*"):
        if p.is_file() and not (sandbox / p.name).exists():
            shutil.copy2(p, sandbox / p.name)
    return links


def _remove_links(links: list[Path]) -> None:
    # Remove links first so cleanup never descends into the real node_modules / .venv
    for link in links:
        try:
            if link.is_symlink():
                link.unlink()
            else:
                os.rmdir(link)  # Windows junction: removes the link only
        except OSError:
            pass


def _copy_to_sandbox(src: Path, dst: Path) -> None:
    def _ignore(_dirpath: str, names: list[str]) -> set[str]:
        return {n for n in names if n in IGNORED_DIRS or n.startswith(".diet")}

    shutil.copytree(src, dst, ignore=_ignore, dirs_exist_ok=True)


def _remove_python_symbol(file_path: Path, symbol_name: str) -> tuple[bool, int]:
    """Remove a top-level function or class by exact AST line span."""
    try:
        text = file_path.read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (OSError, SyntaxError):
        return False, 0

    lines = text.splitlines(keepends=True)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol_name:
            start = node.lineno - 1
            if getattr(node, "decorator_list", None):
                start = min(start, min(d.lineno - 1 for d in node.decorator_list))
            end = node.end_lineno or node.lineno
            new_lines = lines[:start] + lines[end:]
            # If removing leaves file syntactically empty (e.g. nothing left), keep a module docstring or pass
            candidate = "".join(new_lines)
            try:
                ast.parse(candidate)
            except SyntaxError:
                return False, 0
            file_path.write_text(candidate, encoding="utf-8")
            return True, max(1, end - start)
    return False, 0


def _remove_python_unused_import(file_path: Path, symbol_name: str) -> tuple[bool, int]:
    """Remove a single-target unused top-level import via AST."""
    try:
        text = file_path.read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (OSError, SyntaxError):
        return False, 0

    lines = text.splitlines(keepends=True)
    for node in tree.body:
        if isinstance(node, ast.Import) and len(node.names) == 1:
            bound = node.names[0].asname or node.names[0].name.split(".")[0]
            if bound == symbol_name:
                start = node.lineno - 1
                end = node.end_lineno or node.lineno
                candidate = "".join(lines[:start] + lines[end:])
                file_path.write_text(candidate, encoding="utf-8")
                return True, max(1, end - start)
        elif isinstance(node, ast.ImportFrom) and len(node.names) == 1:
            bound = node.names[0].asname or node.names[0].name
            if bound == symbol_name:
                start = node.lineno - 1
                end = node.end_lineno or node.lineno
                candidate = "".join(lines[:start] + lines[end:])
                file_path.write_text(candidate, encoding="utf-8")
                return True, max(1, end - start)
    return False, 0


def _remove_package_json_dep(file_path: Path, dep_name: str) -> tuple[bool, int]:
    try:
        pkg = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False, 0
    deps = pkg.get("dependencies")
    if isinstance(deps, dict) and dep_name in deps:
        del deps[dep_name]
        file_path.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
        return True, 1
    return False, 0


def _apply_finding(sandbox: Path, finding: BloatFinding) -> tuple[bool, int, bytes | None]:
    target = sandbox / finding.path
    if not target.is_file():
        return False, 0, None

    backup = target.read_bytes()

    if finding.category == "orphan_file":
        loc = finding.estimated_loc
        target.unlink()
        return True, loc, backup

    if finding.category == "dead_code" and target.suffix.lower() == ".py" and finding.symbol:
        ok, removed = _remove_python_symbol(target, finding.symbol)
        return ok, removed, backup

    if finding.category == "unused_import" and target.suffix.lower() == ".py" and finding.symbol:
        ok, removed = _remove_python_unused_import(target, finding.symbol)
        return ok, removed, backup

    if finding.category == "unused_dep" and target.name == "package.json" and finding.symbol:
        ok, removed = _remove_package_json_dep(target, finding.symbol)
        return ok, removed, backup

    return False, 0, None


def _revert_finding(sandbox: Path, finding: BloatFinding, backup: bytes | None) -> None:
    if backup is None:
        return
    target = sandbox / finding.path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(backup)


def run_diet_proof(
    root_dir: str | Path,
    test_command: str,
    apply_changes: bool = False,
    max_cuts: int = 40,
    allow_empty_tests: bool = False,
) -> ProofReport:
    """Run an isolated safe-cut session and return a ProofReport."""
    root = Path(root_dir).resolve()
    before_scan = scan_repository(root)

    use_git = _has_clean_git_repo(root)
    sandbox_mode = "git_worktree" if use_git else "temp_copy"
    tmp_parent = Path(tempfile.mkdtemp(prefix="diet-anything-"))
    sandbox = tmp_parent / "sandbox"
    links: list[Path] = []

    try:
        if use_git:
            proc = subprocess.run(
                ["git", "worktree", "add", "--detach", str(sandbox)],
                cwd=str(root),
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                sandbox_mode = "temp_copy"
                _copy_to_sandbox(root, sandbox)
        else:
            _copy_to_sandbox(root, sandbox)

        links = _prepare_sandbox_env(root, sandbox)

        baseline_ok, baseline_ms, baseline_out = _run_cmd(test_command, sandbox)
        empty_warning = _looks_like_empty_test_run(test_command, baseline_out)

        if not baseline_ok or (empty_warning and not allow_empty_tests):
            reason = empty_warning if empty_warning else "Baseline test command failed before any edits."
            return ProofReport(
                repo_name=before_scan.repo_name,
                test_command=test_command,
                sandbox_mode=sandbox_mode,
                baseline_passed=False,
                final_passed=False,
                before_loc=before_scan.total_loc,
                after_loc=before_scan.total_loc,
                before_files=before_scan.total_files,
                after_files=before_scan.total_files,
                before_grade=before_scan.grade,
                after_grade=before_scan.grade,
                before_score=before_scan.bloat_score,
                after_score=before_scan.bloat_score,
                cuts_attempted=0,
                cuts_kept=0,
                cuts_reverted=0,
                unused_deps_removed=0,
                dead_files_removed=0,
                dead_symbols_removed=0,
                attempts=[],
                baseline_duration_ms=baseline_ms,
                warning=reason,
            )

        priority = {"orphan_file": 0, "dead_code": 1, "unused_import": 2, "unused_dep": 3}
        candidates = [f for f in before_scan.findings if f.safe_auto_cut]
        # Within the same file, cut bottom-up by line number so AST cuts stay clean
        candidates.sort(key=lambda f: (priority.get(f.category, 9), f.path, -(f.line or 0)))

        attempts: list[CutAttempt] = []
        dead_files_removed = 0
        dead_symbols_removed = 0
        unused_deps_removed = 0
        kept_findings: list[BloatFinding] = []

        for finding in candidates[:max_cuts]:
            applied, loc_delta, backup = _apply_finding(sandbox, finding)
            if not applied:
                continue

            passed, duration_ms, out_tail = _run_cmd(test_command, sandbox)
            if passed and not _looks_like_empty_test_run(test_command, out_tail):
                kept_findings.append(finding)
                if finding.category == "orphan_file":
                    dead_files_removed += 1
                elif finding.category in {"dead_code", "unused_import"}:
                    dead_symbols_removed += 1
                elif finding.category == "unused_dep":
                    unused_deps_removed += 1
                note = "kept"
            else:
                passed = False
                _revert_finding(sandbox, finding, backup)
                first_err = next(
                    (ln.strip() for ln in reversed(out_tail.splitlines()) if ln.strip()),
                    "test failed",
                )
                note = f"reverted ({first_err[:72]})"

            label = f"{finding.path}:{finding.symbol}" if finding.symbol else finding.path
            attempts.append(
                CutAttempt(
                    target=label,
                    category=finding.category,
                    loc_delta=loc_delta if passed else 0,
                    kept=passed,
                    test_passed=passed,
                    duration_ms=duration_ms,
                    note=note,
                )
            )

        final_ok, _, _ = _run_cmd(test_command, sandbox)
        after_scan = scan_repository(sandbox)

        if apply_changes and final_ok:
            for finding in kept_findings:
                _apply_finding(root, finding)

        return ProofReport(
            repo_name=before_scan.repo_name,
            test_command=test_command,
            sandbox_mode=sandbox_mode,
            baseline_passed=True,
            final_passed=final_ok,
            before_loc=before_scan.total_loc,
            after_loc=after_scan.total_loc,
            before_files=before_scan.total_files,
            after_files=after_scan.total_files,
            before_grade=before_scan.grade,
            after_grade=after_scan.grade,
            before_score=before_scan.bloat_score,
            after_score=after_scan.bloat_score,
            cuts_attempted=len(attempts),
            cuts_kept=sum(1 for a in attempts if a.kept),
            cuts_reverted=sum(1 for a in attempts if not a.kept),
            unused_deps_removed=unused_deps_removed,
            dead_files_removed=dead_files_removed,
            dead_symbols_removed=dead_symbols_removed,
            attempts=attempts,
            baseline_duration_ms=baseline_ms,
            warning=empty_warning,
        )
    finally:
        _remove_links(links)
        if sandbox_mode == "git_worktree":
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(sandbox)],
                cwd=str(root),
                capture_output=True,
            )
        shutil.rmtree(tmp_parent, ignore_errors=True)
