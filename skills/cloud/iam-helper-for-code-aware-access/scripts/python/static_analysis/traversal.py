"""Safety limits on walking a project's directories."""

import dataclasses
import time


class LimitError(Exception):
  """Raised when directory traversal exceeds configured safety limits."""


@dataclasses.dataclass(frozen=True)
class Limits:
  """Limits on a directory walk. A limit of 0 or less is disabled."""

  max_dirs: int = 5000
  max_depth: int = 15
  max_candidates: int = 5000
  timeout_seconds: float = 60.0


class Traversal:
  """Counts what a directory walk has seen, and raises past its limits."""

  def __init__(self, sources_path: str, limits: Limits):
    self._sources_path = sources_path
    self._limits = limits
    self._start = time.monotonic()
    self._dirs = 0
    self._files = 0
    self._candidates = 0

  def visit_dir(self, rel_path: str, num_files: int) -> None:
    """Records a directory, given by its `/` path relative to the root."""
    self._dirs += 1
    self._files += num_files
    depth = rel_path.count("/") + 1 if rel_path else 0
    limits = self._limits
    if 0 < limits.timeout_seconds < time.monotonic() - self._start:
      self._fail(
          f"Directory traversal timed out after {limits.timeout_seconds}s"
      )
    if 0 < limits.max_dirs < self._dirs:
      self._fail(f"Exceeded max visited directories limit ({limits.max_dirs})")
    if 0 < limits.max_depth <= depth:
      self._fail(f"Exceeded maximum search depth ({limits.max_depth})")

  def add_candidate(self) -> None:
    """Records a Python file to scan."""
    limit = self._limits.max_candidates
    if 0 < limit <= self._candidates:
      self._fail(f"Exceeded maximum candidate Python files limit ({limit})")
    self._candidates += 1

  def _fail(self, reason: str) -> None:
    raise LimitError(
        f"{reason} in '{self._sources_path}' ({self._dirs} dirs,"
        f" {self._files} files, {self._candidates} Python files seen). Scan a"
        " narrower path."
    )
