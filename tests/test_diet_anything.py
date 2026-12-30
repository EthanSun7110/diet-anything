"""Unit and integration tests for diet-anything, including framework false-positive guards."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from diet_anything.demo import _create_bloated_fixture, run_builtin_demo
from diet_anything.installer import install_skills
from diet_anything.proof import run_diet_proof
from diet_anything.scanner import scan_repository
from diet_anything.scorecard import render_html_report, render_pr_markdown, render_proof_svg


class TestDietAnything(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="diet-test-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_scan_detects_bloat_and_respects_implicit_deps(self) -> None:
        repo = self.tmp / "sample"
        _create_bloated_fixture(repo)
        report = scan_repository(repo)

        cats = report.category_counts
        self.assertGreaterEqual(cats.get("orphan_file", 0), 3)
        self.assertGreaterEqual(cats.get("dead_code", 0), 3)
        self.assertGreaterEqual(cats.get("unused_import", 0), 2)
        # moment & lodash.debounce flagged, but typescript (used in build script / implicit) MUST NOT be flagged
        unused_deps = {f.symbol for f in report.findings if f.category == "unused_dep"}
        self.assertEqual(unused_deps, {"moment", "lodash.debounce"})

    def test_dynamic_import_triggers_auto_revert_and_preserves_runtime(self) -> None:
        repo = self.tmp / "sample_dynamic"
        _create_bloated_fixture(repo)
        py = f'"{sys.executable}"'
        proof = run_diet_proof(
            repo,
            test_command=f"{py} -m unittest discover -s tests",
            apply_changes=True,
        )

        self.assertTrue(proof.baseline_passed)
        self.assertTrue(proof.final_passed)
        self.assertGreaterEqual(proof.cuts_kept, 7)
        # stripe_hook.py is loaded via importlib -> static scan flags it, test fails when cut, proof MUST revert it!
        self.assertEqual(proof.cuts_reverted, 1)
        self.assertTrue((repo / "billing_api" / "plugins" / "stripe_hook.py").is_file())
        # Genuine dead backup files must be deleted
        self.assertFalse((repo / "billing_api" / "pricing_v1_backup.py").is_file())
        self.assertFalse((repo / "billing_api" / "abstract_strategy_bridge.py").is_file())

    def test_framework_routes_nextjs_pages_and_dunder_all_not_falsely_flagged(self) -> None:
        repo = self.tmp / "web_app"
        (repo / "app" / "dashboard").mkdir(parents=True)
        (repo / "migrations").mkdir(parents=True)
        (repo / "api").mkdir(parents=True)

        # Next.js App Router page & config
        (repo / "app" / "dashboard" / "page.tsx").write_text(
            "export default function DashboardPage() { return <div>ok</div>; }\n",
            encoding="utf-8",
        )
        (repo / "next.config.mjs").write_text("export default { reactStrictMode: true };\n", encoding="utf-8")

        # Database migration
        (repo / "migrations" / "0001_initial.py").write_text(
            "def upgrade():\n    return True\n",
            encoding="utf-8",
        )

        # FastAPI route decorated with @router.get and public __all__ symbol
        (repo / "api" / "routes.py").write_text(
            '''__all__ = ["public_sdk_helper"]

class DummyRouter:
    def get(self, _path: str):
        def wrap(fn):
            return fn
        return wrap

router = DummyRouter()

@router.get("/health")
def healthcheck_endpoint():
    return {"ok": True}

def public_sdk_helper(x: int) -> int:
    return x + 1
''',
            encoding="utf-8",
        )
        (repo / "main.py").write_text("from api import routes\napp = routes.router\n", encoding="utf-8")

        report = scan_repository(repo)
        flagged_paths = {f.path for f in report.findings}
        flagged_symbols = {f.symbol for f in report.findings if f.symbol}

        self.assertNotIn("app/dashboard/page.tsx", flagged_paths)
        self.assertNotIn("next.config.mjs", flagged_paths)
        self.assertNotIn("migrations/0001_initial.py", flagged_paths)
        self.assertNotIn("healthcheck_endpoint", flagged_symbols)
        self.assertNotIn("public_sdk_helper", flagged_symbols)

    def test_empty_test_suite_refuses_blind_deletion(self) -> None:
        repo = self.tmp / "untested"
        (repo / "pkg").mkdir(parents=True)
        (repo / "tests").mkdir(parents=True)
        (repo / "pkg" / "dead.py").write_text("def unused():\n    return 1\n", encoding="utf-8")

        py = f'"{sys.executable}"'
        proof = run_diet_proof(
            repo,
            test_command=f"{py} -m unittest discover -s tests",
            apply_changes=True,
        )
        self.assertFalse(proof.baseline_passed)
        self.assertIn("0 tests", proof.warning)
        self.assertTrue((repo / "pkg" / "dead.py").is_file())

    def test_self_scan_has_zero_embarrassing_false_positives(self) -> None:
        report = scan_repository(ROOT)
        self.assertEqual(report.grade, "A+")
        # No dead_code, unused_import, comment_bloat, or debug_clutter on our own codebase
        bad = [
            f
            for f in report.findings
            if f.category in {"dead_code", "unused_import", "comment_bloat", "debug_clutter"}
        ]
        self.assertEqual(bad, [], f"Unexpected self-scan findings: {bad}")

    def test_terminal_svg_html_and_pr_markdown(self) -> None:
        scan, proof = run_builtin_demo()
        svg = render_proof_svg(proof)
        html_doc = render_html_report(scan, proof)
        md = render_pr_markdown(proof)

        self.assertIn("[keep]", svg)
        self.assertIn("[revert]", svg)
        self.assertIn("<!doctype html>", html_doc)
        self.assertIn("Code cleanup", md)

    def test_node_modules_visible_in_sandbox_and_untouched_after(self) -> None:
        repo = self.tmp / "js_like"
        dep = repo / "node_modules" / "leftpad"
        dep.mkdir(parents=True)
        (dep / "index.js").write_text("module.exports = 1;\n", encoding="utf-8")
        (repo / "main.py").write_text("x = 1\n", encoding="utf-8")

        py = f'"{sys.executable}"'
        check = "import os,sys; sys.exit(0 if os.path.isfile('node_modules/leftpad/index.js') else 1)"
        proof = run_diet_proof(repo, test_command=f'{py} -c "{check}"')

        self.assertTrue(proof.baseline_passed, proof.warning)
        self.assertTrue((dep / "index.js").is_file())

    def test_install_skills_all_agents(self) -> None:
        target = self.tmp / "workspace"
        target.mkdir()
        written = install_skills(target, agent="all")
        self.assertEqual(len(written), 4)


if __name__ == "__main__":
    unittest.main()
