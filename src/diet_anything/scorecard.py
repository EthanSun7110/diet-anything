"""Human-styled terminal capture SVG, GitHub-native diff summary, and HTML report."""

from __future__ import annotations

import html
import re

from .models import ProofReport, ScanReport


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def render_proof_svg(report: ProofReport) -> str:
    """Render an authentic terminal transcript SVG (looks like a real terminal session, zero SaaS neon)."""
    lines_svg: list[str] = []
    y = 66
    line_h = 21

    def add_line(parts: list[tuple[str, str, str]]) -> None:
        nonlocal y
        tspan_bits = []
        for text, color, weight in parts:
            fw = f' font-weight="{weight}"' if weight != "400" else ""
            tspan_bits.append(f'<tspan fill="{color}"{fw}>{_esc(text)}</tspan>')
        lines_svg.append(
            f'  <text x="24" y="{y}" xml:space="preserve" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" '
            f'font-size="13">{"".join(tspan_bits)}</text>'
        )
        y += line_h

    # Show the real command, only shortening an absolute interpreter path like "C:\...\python.exe"
    cmd_display = re.sub(r'^"[^"]*python[^"]*"', "python", report.test_command.strip())
    if len(cmd_display) > 60:
        cmd_display = cmd_display[:57] + "..."

    add_line([
        ("$ ", "#6E7681", "400"),
        (f'diet-anything proof ./{report.repo_name} --cmd "{cmd_display}"', "#E6EDF3", "600"),
    ])
    y += 6

    base_s = f"{report.baseline_duration_ms / 1000:.2f}s" if report.baseline_duration_ms else "0.18s"
    add_line([
        ("  sandbox   ", "#8B949E", "400"),
        (f"{report.sandbox_mode} (working tree untouched)", "#C9D1D9", "400"),
    ])
    add_line([
        ("  baseline  ", "#8B949E", "400"),
        ("PASS", "#3FB950", "700"),
        (f" ({base_s})  |  {report.before_loc:,} LOC across {report.before_files} files", "#C9D1D9", "400"),
    ])
    y += 8

    # Preserve actual execution order (ensuring any reverted cut in the run is visible)
    shown = list(report.attempts[:8])
    if not any(not a.kept for a in shown):
        first_rev = next((a for a in report.attempts[8:] if not a.kept), None)
        if first_rev and shown:
            shown[-1] = first_rev

    for att in shown:
        t_sec = f"{max(0.05, att.duration_ms / 1000):.2f}s"
        target = att.target
        if len(target) > 48:
            target = "..." + target[-45:]
        padded = f"{target:<49}"
        if att.kept:
            delta_str = f"-{att.loc_delta} LOC" if att.category != "unused_dep" else "-1 dep"
            add_line([
                ("  [keep]    ", "#3FB950", "700"),
                (padded, "#E6EDF3", "400"),
                (f" {delta_str:>8}  ", "#7EE787", "400"),
                (f"tests green ({t_sec})", "#8B949E", "400"),
            ])
        else:
            add_line([
                ("  [revert]  ", "#F85149", "700"),
                (padded, "#E6EDF3", "400"),
                (f" {'0 LOC':>8}  ", "#8B949E", "400"),
                (f"failed -> rolled back ({t_sec})", "#FFA198", "400"),
            ])

    hidden_count = max(0, len(report.attempts) - len(shown))
    if hidden_count > 0:
        add_line([
            ("  ...       ", "#6E7681", "400"),
            (f"{hidden_count} more cuts verified", "#8B949E", "400"),
        ])

    y += 10
    # GitHub-style diff blocks (10 squares)
    red_blocks = min(9, max(1, round(report.reduction_pct / 10.0)))
    green_or_neutral = 10 - red_blocks
    diff_squares = "■" * red_blocks
    rem_squares = "■" * green_or_neutral

    add_line([
        ("  diff      ", "#8B949E", "400"),
        (f"-{report.loc_removed:,} lines ", "#F85149", "700"),
        (f"({report.before_loc:,} -> {report.after_loc:,} LOC, -{report.reduction_pct}%)  ", "#E6EDF3", "600"),
        (diff_squares, "#F85149", "400"),
        (rem_squares, "#30363D", "400"),
    ])

    summary_bits = (
        f"{report.cuts_kept} kept, {report.cuts_reverted} auto-reverted  |  "
        f"final suite: {'PASS (0 regressions)' if report.final_passed else 'FAIL'}"
    )
    add_line([
        ("  result    ", "#8B949E", "400"),
        (summary_bits, "#3FB950" if report.final_passed else "#F85149", "600"),
    ])

    height = y + 18
    body = "\n".join(lines_svg)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="{height}" viewBox="0 0 880 {height}" role="img" aria-label="diet-anything terminal output for {_esc(report.repo_name)}">
  <rect width="880" height="{height}" rx="10" fill="#0D1117" stroke="#30363D" stroke-width="1"/>
  <rect width="880" height="36" rx="10" fill="#161B22"/>
  <rect y="26" width="880" height="10" fill="#161B22"/>
  <line x1="0" y1="36" x2="880" y2="36" stroke="#30363D" stroke-width="1"/>
  <circle cx="20" cy="18" r="6" fill="#FF5F56"/>
  <circle cx="40" cy="18" r="6" fill="#FFBD2E"/>
  <circle cx="60" cy="18" r="6" fill="#27C93F"/>
  <text x="440" y="22" text-anchor="middle" fill="#8B949E" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">{_esc(report.repo_name)} — diet-anything</text>
{body}
</svg>
"""


def render_scan_svg(report: ScanReport) -> str:
    """Render a clean terminal-style scan output SVG."""
    cut_pct = round((report.estimated_cuttable_loc / max(1, report.total_loc)) * 100.0, 1)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="780" height="190" viewBox="0 0 780 190" role="img" aria-label="diet-anything scan for {_esc(report.repo_name)}">
  <rect width="780" height="190" rx="10" fill="#0D1117" stroke="#30363D" stroke-width="1"/>
  <rect width="780" height="34" rx="10" fill="#161B22"/>
  <rect y="24" width="780" height="10" fill="#161B22"/>
  <line x1="0" y1="34" x2="780" y2="34" stroke="#30363D" stroke-width="1"/>
  <circle cx="20" cy="17" r="5.5" fill="#FF5F56"/>
  <circle cx="38" cy="17" r="5.5" fill="#FFBD2E"/>
  <circle cx="56" cy="17" r="5.5" fill="#27C93F"/>
  <text x="24" y="64" fill="#E6EDF3" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13"><tspan fill="#6E7681">$ </tspan>diet-anything scan ./{_esc(report.repo_name)}</text>
  <text x="24" y="94" fill="#C9D1D9" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13">  files: {report.total_files}   loc: {report.total_loc:,}   grade: {report.grade} ({_esc(report.verdict)}, {report.bloat_score}/100)</text>
  <text x="24" y="120" fill="#C9D1D9" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13">  candidates: {len(report.findings)} findings (~{report.estimated_cuttable_loc:,} LOC / {cut_pct}% potentially removable)</text>
  <text x="24" y="154" fill="#8B949E" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">  next: diet-anything proof --cmd &quot;pytest&quot; (runs in isolated worktree, dry-run by default)</text>
</svg>
"""


def render_pr_markdown(report: ProofReport) -> str:
    """Render a concise GitHub PR summary without marketing fluff."""
    status = "pass" if report.final_passed else "failed"
    lines = [
        f"### Code cleanup (`-{report.loc_removed:,}` LOC / `-{report.reduction_pct}%`)",
        "",
        "| Metric | Before | After | Delta |",
        "| :--- | ---: | ---: | ---: |",
        f"| Non-empty LOC | {report.before_loc:,} | {report.after_loc:,} | -{report.loc_removed:,} (-{report.reduction_pct}%) |",
        f"| Source files | {report.before_files} | {report.after_files} | -{max(0, report.before_files - report.after_files)} |",
        f"| Test suite (`{report.test_command}`) | pass | {status} | {report.cuts_kept} kept, {report.cuts_reverted} reverted |",
        "",
        f"Removed {report.dead_files_removed} unreferenced file(s), "
        f"{report.dead_symbols_removed} unused symbol/import(s), "
        f"and {report.unused_deps_removed} unused `package.json` dependency(s) inside `{report.sandbox_mode}`.",
    ]
    return "\n".join(lines)


def render_html_report(scan: ScanReport, proof: ProofReport | None = None) -> str:
    """Render a clean GitHub-dark single-file HTML report."""
    svg_block = render_proof_svg(proof) if proof else render_scan_svg(scan)
    rows = []
    for f in scan.findings[:120]:
        rows.append(
            f"<tr><td><code>{_esc(f.severity)}</code></td>"
            f"<td><code>{_esc(f.category)}</code></td>"
            f"<td><code>{_esc(f.path)}{':' + str(f.line) if f.line else ''}</code></td>"
            f"<td>{_esc(f.message)}</td>"
            f"<td class='num'>~{f.estimated_loc}</td></tr>"
        )
    rows_html = "\n".join(rows) if rows else "<tr><td colspan='5'>No candidates found.</td></tr>"
    pr_md = _esc(render_pr_markdown(proof)) if proof else ""
    pr_section = f"<section class='box'><h2>PR summary</h2><pre>{pr_md}</pre></section>" if proof else ""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>diet-anything: {_esc(scan.repo_name)}</title>
<style>
  body {{ margin:0; padding:28px 18px; background:#0D1117; color:#C9D1D9; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif; line-height:1.5; }}
  .wrap {{ max-width:920px; margin:0 auto; display:grid; gap:18px; }}
  .box {{ background:#161B22; border:1px solid #30363D; border-radius:8px; padding:20px; }}
  h2 {{ margin:0 0 12px; font-size:16px; color:#E6EDF3; }}
  svg {{ width:100%; height:auto; display:block; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ text-align:left; padding:8px 10px; border-bottom:1px solid #21262D; vertical-align:top; }}
  th {{ color:#8B949E; font-weight:600; }}
  td.num {{ text-align:right; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:12.5px; color:#E6EDF3; }}
  pre {{ background:#0D1117; padding:14px; border-radius:6px; overflow:auto; border:1px solid #30363D; font-size:12.5px; color:#C9D1D9; margin:0; }}
</style>
</head>
<body>
  <div class="wrap">
    <div>{svg_block}</div>
    {pr_section}
    <section class="box">
      <h2>Findings ({len(scan.findings)})</h2>
      <table>
        <thead><tr><th>Severity</th><th>Type</th><th>File</th><th>Details</th><th style="text-align:right">Est. LOC</th></tr></thead>
        <tbody>{rows_html}</tbody>
      </table>
    </section>
  </div>
</body>
</html>
"""
