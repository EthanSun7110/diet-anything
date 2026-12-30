"""Core data models for diet-anything."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class BloatFinding:
    """A single detected bloat candidate."""

    category: str  # unused_dep | orphan_file | dead_code | unused_import | duplicate_block | thin_wrapper | comment_bloat | debug_clutter | mega_file
    severity: str  # high | medium | low
    path: str
    message: str
    estimated_loc: int = 0
    line: int | None = None
    symbol: str | None = None
    safe_auto_cut: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanReport:
    """Repository scan results."""

    root: str
    repo_name: str
    total_files: int
    total_loc: int
    code_loc: int
    comment_loc: int
    bloat_score: int
    grade: str
    verdict: str
    estimated_cuttable_loc: int
    findings: list[BloatFinding] = field(default_factory=list)
    language_breakdown: dict[str, int] = field(default_factory=dict)

    @property
    def category_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.findings:
            counts[f.category] = counts.get(f.category, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["category_counts"] = self.category_counts
        return data


@dataclass
class CutAttempt:
    """Record of one atomic cut tested inside the isolated sandbox."""

    target: str
    category: str
    loc_delta: int
    kept: bool
    test_passed: bool
    duration_ms: int
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProofReport:
    """Before/after verified record of a diet run."""

    repo_name: str
    test_command: str
    sandbox_mode: str  # git_worktree | temp_copy
    baseline_passed: bool
    final_passed: bool
    before_loc: int
    after_loc: int
    before_files: int
    after_files: int
    before_grade: str
    after_grade: str
    before_score: int
    after_score: int
    cuts_attempted: int
    cuts_kept: int
    cuts_reverted: int
    unused_deps_removed: int
    dead_files_removed: int
    dead_symbols_removed: int
    attempts: list[CutAttempt] = field(default_factory=list)
    baseline_duration_ms: int = 0
    warning: str = ""

    @property
    def loc_removed(self) -> int:
        return max(0, self.before_loc - self.after_loc)

    @property
    def reduction_pct(self) -> float:
        if self.before_loc <= 0:
            return 0.0
        return round((self.loc_removed / self.before_loc) * 100.0, 1)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["loc_removed"] = self.loc_removed
        data["reduction_pct"] = self.reduction_pct
        return data
