"""CLI for diet-anything."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .demo import run_builtin_demo
from .installer import install_skills
from .models import ProofReport, ScanReport
from .proof import run_diet_proof
from .scanner import scan_repository
from .scorecard import render_html_report, render_pr_markdown, render_proof_svg, render_scan_svg


def _print_scan_summary(report: ScanReport) -> None:
    cut_pct = round((report.estimated_cuttable_loc / max(1, report.total_loc)) * 100.0, 1)
    print(f"diet-anything scan: {report.repo_name}")
    print(
        f"  files: {report.total_files}  |  loc: {report.total_loc:,} "
        f"(code {report.code_loc:,}, comments {report.comment_loc:,})"
    )
    print(
        f"  grade: {report.grade} ({report.verdict}, score {report.bloat_score}/100)  |  "
        f"removable estimate: ~{report.estimated_cuttable_loc:,} LOC ({cut_pct}%)"
    )
    if report.findings:
        print(f"\nfindings ({len(report.findings)}):")
        for f in report.findings[:20]:
            loc_tag = f":{f.line}" if f.line else ""
            auto = " [auto]" if f.safe_auto_cut else ""
            print(f"  [{f.severity:6}] {f.category:15} {f.path}{loc_tag} (~{f.estimated_loc} LOC){auto}")
            print(f"           {f.message}")
    else:
        print("\n0 findings.")


def _print_proof_summary(proof: ProofReport) -> None:
    print(f"diet-anything proof: {proof.repo_name}")
    print(f"  sandbox:   {proof.sandbox_mode}")
    if proof.warning:
        print(f"  aborted:   {proof.warning}")
        return
    if not proof.baseline_passed:
        print("  baseline:  FAIL (fix test suite before running diet-anything)")
        return

    base_s = f"{proof.baseline_duration_ms / 1000:.2f}s"
    print(f"  baseline:  PASS ({base_s}) | {proof.before_loc:,} LOC across {proof.before_files} files")
    if proof.attempts:
        print("")
        for att in proof.attempts:
            tag = "[keep]  " if att.kept else "[revert]"
            t_s = f"{max(0.01, att.duration_ms / 1000):.2f}s"
            delta = f"-{att.loc_delta} LOC" if (att.kept and att.category != "unused_dep") else (
                "-1 dep" if att.kept else "0 LOC"
            )
            state = f"tests green ({t_s})" if att.kept else f"failed -> rolled back ({t_s})"
            print(f"  {tag}  {att.target:<46} {delta:>8}  {state}")
        print("")

    status = "PASS (0 regressions)" if proof.final_passed else "FAIL"
    print(
        f"  diff:      -{proof.loc_removed:,} lines "
        f"({proof.before_loc:,} -> {proof.after_loc:,} LOC, -{proof.reduction_pct}%)"
    )
    print(
        f"  result:    {proof.cuts_kept} kept, {proof.cuts_reverted} reverted | "
        f"final suite: {status}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="diet-anything",
        description="Delete dead code in an isolated worktree, running your test suite after every cut.",
    )
    parser.add_argument("--version", action="version", version=f"diet-anything {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan a repository for unreferenced files, symbols, and unused deps")
    p_scan.add_argument("path", nargs="?", default=".", help="Repository path (default: .)")
    p_scan.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")
    p_scan.add_argument("--svg", type=Path, help="Write terminal scan SVG to path")
    p_scan.add_argument("--html", type=Path, help="Write HTML report to path")

    p_proof = sub.add_parser("proof", help="Test atomic deletions in an isolated sandbox and revert any cut that breaks tests")
    p_proof.add_argument("path", nargs="?", default=".", help="Repository path (default: .)")
    p_proof.add_argument("--cmd", required=True, help="Test/build command (e.g. 'pytest -q' or 'npm test')")
    p_proof.add_argument("--apply", action="store_true", help="Apply verified cuts to the working tree")
    p_proof.add_argument("--max-cuts", type=int, default=40, help="Maximum cuts to test in one run")
    p_proof.add_argument("--allow-empty-tests", action="store_true", help="Allow commands that report 0 tests executed")
    p_proof.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")
    p_proof.add_argument("--svg", type=Path, help="Write terminal transcript SVG to path")
    p_proof.add_argument("--html", type=Path, help="Write HTML report to path")
    p_proof.add_argument("--pr-md", action="store_true", help="Print Markdown table for PR descriptions")

    p_demo = sub.add_parser("demo", help="Run a local demo on a sample service (includes a dynamic-import auto-revert)")
    p_demo.add_argument("--svg", type=Path, help="Write terminal transcript SVG to path")
    p_demo.add_argument("--html", type=Path, help="Write HTML report to path")

    p_skill = sub.add_parser("install-skill", help="Copy the diet-anything SKILL.md into agent skill folders")
    p_skill.add_argument("path", nargs="?", default=".", help="Project root (default: .)")
    p_skill.add_argument(
        "--agent",
        default="all",
        choices=["all", "claude", "codex", "cursor", "antigravity"],
        help="Target coding agent (default: all)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        report = scan_repository(args.path)
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(render_scan_svg(report), encoding="utf-8")
        if args.html:
            args.html.parent.mkdir(parents=True, exist_ok=True)
            args.html.write_text(render_html_report(report), encoding="utf-8")
        if args.as_json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            _print_scan_summary(report)
        return 0

    if args.command == "proof":
        scan = scan_repository(args.path)
        proof = run_diet_proof(
            args.path,
            test_command=args.cmd,
            apply_changes=args.apply,
            max_cuts=args.max_cuts,
            allow_empty_tests=args.allow_empty_tests,
        )
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(render_proof_svg(proof), encoding="utf-8")
        if args.html:
            args.html.parent.mkdir(parents=True, exist_ok=True)
            args.html.write_text(render_html_report(scan, proof), encoding="utf-8")
        if args.as_json:
            print(json.dumps(proof.to_dict(), indent=2))
        elif args.pr_md:
            print(render_pr_markdown(proof))
        else:
            _print_proof_summary(proof)
        return 0 if proof.final_passed else 1

    if args.command == "demo":
        _, proof = run_builtin_demo(svg_out=args.svg, html_out=args.html)
        _print_proof_summary(proof)
        if args.svg:
            print(f"\nwrote {args.svg}")
        if args.html:
            print(f"wrote {args.html}")
        return 0 if proof.final_passed else 1

    if args.command == "install-skill":
        written = install_skills(args.path, agent=args.agent)
        for p in written:
            print(f"wrote {p}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
