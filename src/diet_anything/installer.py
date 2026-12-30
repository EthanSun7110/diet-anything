"""Copies SKILL.md into the folders Claude Code, Codex, Cursor and Antigravity read from."""

from __future__ import annotations

from pathlib import Path

SKILL_BODY = """---
name: diet-anything
description: Remove dead code from a repository without changing behavior. Use when the user wants to clean up unused files, functions, imports or dependencies, or shrink a codebase after a lot of generated code.
---

# diet-anything

Remove dead code one change at a time, running the project's tests after each change.

1. Find the test command (`pytest`, `npm test`, `go test ./...`, `cargo test`). Run it before changing anything. If it fails or runs zero tests, stop and tell the user.
2. Run `diet-anything scan --json` to get candidates. If the CLI isn't installed, look for unreferenced files, functions and imports yourself.
3. Run `diet-anything proof --cmd "<test command>"` to try the automatic deletions in a sandbox. Show the user what was kept and what was reverted. Only rerun with `--apply` after they agree.
4. For findings the CLI doesn't delete (`duplicate_block`, `thin_wrapper`, `mega_file`, `comment_bloat`, `debug_clutter`), make one change at a time on a separate branch and run the tests after each. Revert any change that makes them fail.
5. Don't add features, rename things or reformat code in the same pass. This pass only removes or inlines.
6. Finish with a short before/after summary. `diet-anything proof ... --pr-md` prints one.

Be careful with code that is loaded by name at runtime: plugin registries, `importlib`, reflection, framework routes, entry points declared in `pyproject.toml` or `package.json`. If the tests don't cover it, ask before deleting it.
"""

AGENT_TARGETS: dict[str, str] = {
    "claude": ".claude/skills/diet-anything/SKILL.md",
    "codex": ".codex/skills/diet-anything/SKILL.md",
    "cursor": ".cursor/rules/diet-anything.mdc",
    "antigravity": ".agents/skills/diet-anything/SKILL.md",
}


def install_skills(root_dir: str | Path, agent: str = "all") -> list[Path]:
    root = Path(root_dir).resolve()
    keys = list(AGENT_TARGETS) if agent == "all" else [agent]
    written: list[Path] = []
    for key in keys:
        rel = AGENT_TARGETS.get(key)
        if not rel:
            raise ValueError(f"Unknown agent '{key}'. Choose from: all, {', '.join(AGENT_TARGETS)}")
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(SKILL_BODY, encoding="utf-8")
        written.append(dest)
    return written
