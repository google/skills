"""Scans Python code for calls that need Google Cloud access.

This module walks the calls in each file and offers each one to the detectors
in `_DETECTORS` (e.g. GAPIC client calls, ADK agents, MCP toolsets), which use
Jedi
(for static type inference) to resolve what is being called.

The scanning process is parallelized across multiple CPU cores for performance.
"""

import ast
import builtins
import concurrent.futures
import fnmatch
import itertools
import logging
import os
import pathlib
import sys
import tempfile
import time
from typing import AbstractSet, Sequence

import jedi
import parso.cache
from scan_results_proto import scan_results_pb2

from . import reporting
from . import traversal
from . import utils
from .detectors import base
from .detectors import call_site
from .detectors.adk import detector as adk
from .detectors.gapic import detector as gapic
from .detectors.mcp import detector as mcp

# Disable parso file system cache to prevent multi-process write collisions.
# pylint: disable=protected-access
parso.cache._save_to_file_system = (
    lambda *args, **kwargs: None
)  # pyrefly: ignore[protected-access,attribute-error]
parso.cache._load_from_file_system = (
    lambda *args, **kwargs: None
)  # pyrefly: ignore[protected-access,attribute-error]
# pyrefly: ignore[protected-access,attribute-error,bad-assignment]
parso.cache._CACHED_SIZE_TRIGGER = 100000
# pylint: enable=protected-access

_BUILTIN_NAMES = frozenset(dir(builtins))

# The order the scanner offers each call to the detectors in.
# Analysis of a node stops if a single detector claims it - Gapic goes last as
# it is the most expensive to analyze for a false result.
_DETECTORS: tuple[type[base.Detector], ...] = (
    adk.AdkDetector,
    mcp.McpDetector,
    gapic.GapicDetector,
)

# Matches imports of any package the scanner reports on.
_RELEVANT_IMPORT_PATTERN = utils.compile_import_pattern(
    tuple(itertools.chain.from_iterable(d.imports for d in _DETECTORS))
)


class ScanTimeoutError(Exception):
  """Raised when scanning a file takes longer than the timeout."""


# Worker-local storage
_worker_project: jedi.Project | None = None
_worker_env = None
_temp_project_dir = None
_worker_timeout: float | None = None
_worker_sources_path: str | None = None


def _init_worker(
    sources_path: str,
    python_env: str | None,
    timeout: float | None = None,
) -> None:
  """Initializes worker-local variables for the process pool."""
  global _worker_project, _worker_env, _temp_project_dir, _worker_timeout
  global _worker_sources_path

  if hasattr(os, "nice"):
    try:
      os.nice(10)
    except OSError:
      pass

  _worker_timeout = timeout
  _worker_sources_path = sources_path
  _worker_env = None
  sys_path = None
  if python_env:
    try:
      _worker_env = jedi.create_environment(python_env)
      sys_path = _worker_env.get_sys_path()
    except (ValueError, OSError, RuntimeError, jedi.InvalidPythonEnvironment):
      pass

  # Create an empty directory to use as the project root.
  # This prevents local project directories from shadowing third-party packages.
  _temp_project_dir = tempfile.TemporaryDirectory(prefix="jedi_project_")

  # Configure Jedi Project with the empty root to prevent auto-shadowing,
  # but append the actual sources_path to added_sys_path so intra-project
  # imports can still be resolved after searching the virtualenv.
  _worker_project = jedi.Project(
      _temp_project_dir.name,
      sys_path=sys_path,
      added_sys_path=[sources_path],
      smart_sys_path=False,
  )


def _scan_file_wrapper(
    file_path: str,
) -> tuple[scan_results_pb2.ScanResults, reporting.FileScan]:
  """Wrapper for scan_file to be used with multiprocessing."""
  assert _worker_project is not None
  start_time = time.time()
  results, line_count, timed_out = scan_file(
      file_path,
      _worker_project,
      _worker_env,
      timeout=_worker_timeout,
      sources_root=_worker_sources_path,
  )
  return results, reporting.FileScan(
      path=file_path,
      duration=time.time() - start_time,
      line_count=line_count,
      timed_out=timed_out,
      findings=sum(len(values) for _, values in results.ListFields()),
  )


def _is_excluded(rel_path: str, exclude: Sequence[str]) -> bool:
  """Whether a path relative to the sources root matches any exclude glob."""
  name = rel_path.rsplit("/", 1)[-1]
  for pattern in exclude:
    anywhere = pattern.startswith("**/")
    pattern = pattern.removeprefix("**/").rstrip("/")
    if "/" not in pattern:
      if fnmatch.fnmatchcase(name, pattern):
        return True
    elif fnmatch.fnmatchcase(rel_path, pattern) or (
        anywhere and fnmatch.fnmatchcase(rel_path, f"*/{pattern}")
    ):
      return True
  return False


def _get_size_safe(path: str) -> int:
  """Safely gets the size of a file, returning 0 on OSError."""
  try:
    return os.path.getsize(path)
  except OSError:
    return 0


def _find_candidate_python_files(
    sources_path: str,
    exclude: Sequence[str] = (),
    limits: traversal.Limits = traversal.Limits(),
) -> list[str]:
  """Finds candidate Python files using realpath boundary check."""
  real_sources_path = os.path.realpath(sources_path)
  norm_sources_path = os.path.normcase(real_sources_path)
  seen_real_paths = set()
  candidates = []
  walk = traversal.Traversal(sources_path, limits)

  for root, dirs, files in os.walk(sources_path):
    rel_path = os.path.relpath(root, sources_path)
    rel_root = "" if rel_path == "." else pathlib.PurePath(rel_path).as_posix()
    walk.visit_dir(rel_root, len(files))

    dirs[:] = [
        d
        for d in dirs
        if not utils.is_excluded_dirs(d)
        and not _is_excluded(f"{rel_root}/{d}".lstrip("/"), exclude)
    ]
    for file in files:
      if file.endswith(".py") and not _is_excluded(
          f"{rel_root}/{file}".lstrip("/"), exclude
      ):
        full_path = os.path.join(root, file)
        norm_real_path = os.path.normcase(os.path.realpath(full_path))
        if not (
            norm_real_path == norm_sources_path
            or norm_real_path.startswith(
                norm_sources_path.rstrip(os.sep) + os.sep
            )
        ):
          continue
        if norm_real_path in seen_real_paths:
          continue
        seen_real_paths.add(norm_real_path)
        walk.add_candidate()
        candidates.append(full_path)

  return candidates


def _filter_python_files(
    python_files: Sequence[str],
    filter_imports: bool = False,
    max_file_size_mb: float = 2.0,
) -> list[str]:
  """Filters candidate files by file size and imports."""
  filtered_files = []
  max_bytes = max_file_size_mb * 1024 * 1024 if max_file_size_mb > 0 else 0

  for path in python_files:
    if max_bytes > 0 and _get_size_safe(path) > max_bytes:
      continue
    if not filter_imports or utils.has_imports(path, _RELEVANT_IMPORT_PATTERN):
      filtered_files.append(path)

  filtered_files.sort(key=_get_size_safe, reverse=True)
  return filtered_files


def _collect_python_files(
    sources_path: str,
    filter_imports: bool = False,
    max_file_size_mb: float = 2.0,
    exclude: Sequence[str] = (),
) -> list[str]:
  """Collects all scannable Python files in a directory."""
  candidates = _find_candidate_python_files(sources_path, exclude)
  return _filter_python_files(
      candidates,
      filter_imports=filter_imports,
      max_file_size_mb=max_file_size_mb,
  )


def _run_workers(
    sources_path: str,
    python_files: Sequence[str],
    python_env: str | None,
    verbose: bool,
    workers: int,
    timeout: float | None = None,
) -> scan_results_pb2.ScanResults:
  """Runs the multiprocessing workers and collects results."""
  sys.stderr.write(
      f"Analyzing in parallel using {workers} worker processes...\n"
  )
  all_results = scan_results_pb2.ScanResults()
  report = reporting.ScanReport(len(python_files), verbose)

  with concurrent.futures.ProcessPoolExecutor(
      max_workers=workers,
      initializer=_init_worker,
      initargs=(sources_path, python_env, timeout),
  ) as executor:
    future_to_file = {
        executor.submit(_scan_file_wrapper, f): f for f in python_files
    }
    for future in concurrent.futures.as_completed(future_to_file):
      try:
        results, scan = future.result()
      except Exception:  # pylint: disable=broad-except
        report.failed(future_to_file[future])
        continue
      report.scanned(scan)
      all_results.MergeFrom(results)

  report.finish(all_results)
  return all_results


def scan_sources(
    sources_path: str,
    python_env: str | None = None,
    verbose: bool = False,
    timeout: float | None = None,
    filter_imports: bool = False,
    workers: int = 8,
    max_file_size_mb: float = 2.0,
    exclude: Sequence[str] = (),
) -> scan_results_pb2.ScanResults:
  """Analyzes a Python project for calls that need Google Cloud access.

  Uses multi-processing to parallelize the scan across multiple CPU cores.

  Args:
    sources_path: The directory path containing the Python source files.
    python_env: Optional path to a Python virtual environment.
    verbose: Whether to print verbose progress output to stderr.
    timeout: Optional timeout in seconds for scanning a single file.
    filter_imports: Whether to filter files by relevant imports upfront.
    workers: Number of parallel worker processes (default: auto, CPU cores - 2).
    max_file_size_mb: Maximum file size in MB to scan (default: 2.0).
    exclude: Globs of files and directories to skip, e.g. tests. Patterns
      containing a `/` match the path relative to `sources_path`, others match
      the file or directory name. `*` also matches `/`, and a leading `**/`
      matches at any depth, including the top level.

  Returns:
    The unsorted ScanResults found across all files.

  Raises:
    traversal.LimitError: If the directory traversal limits are
      exceeded.
  """
  python_files = _collect_python_files(
      sources_path,
      filter_imports=filter_imports,
      max_file_size_mb=max_file_size_mb,
      exclude=exclude,
  )

  total_files = len(python_files)
  sys.stderr.write(f"Found {total_files} Python files to analyze.\n")
  return _run_workers(
      sources_path,
      python_files,
      python_env,
      verbose,
      timeout=timeout,
      workers=workers,
  )


class _LocalDefFinder(ast.NodeVisitor):
  """Collects names of functions and classes defined in the AST."""

  # pylint: disable=invalid-name

  def __init__(self):
    self.functions = set()
    self.classes = set()

  def visit_FunctionDef(self, node: ast.AST) -> None:
    self.functions.add(getattr(node, "name", ""))
    self.generic_visit(node)

  def visit_AsyncFunctionDef(self, node: ast.AST) -> None:
    self.functions.add(getattr(node, "name", ""))
    self.generic_visit(node)

  def visit_ClassDef(self, node: ast.AST) -> None:
    self.classes.add(getattr(node, "name", ""))
    self.generic_visit(node)


def scan_file(
    file_path: str,
    project: jedi.Project,
    env: object,
    timeout: float | None = None,
    sources_root: str | None = None,
) -> tuple[scan_results_pb2.ScanResults, int, bool]:
  """Scans a single Python file with every detector.

  Args:
    file_path: The Python file to scan.
    project: The Jedi project to resolve imports with.
    env: The Jedi environment to infer with.
    timeout: Seconds after which to stop scanning the file, if set.
    sources_root: The directory being scanned. Classes defined in other files
      under it can be followed, e.g. to resolve ADK agent subclasses.

  Returns:
    The scan results, the file's line count, and whether the scan timed out.
  """
  results = scan_results_pb2.ScanResults()
  line_count = 0
  timed_out = False
  start_time = time.time()
  try:
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
      content = f.read()
      lines = content.splitlines()
    line_count = len(lines)
    tree = ast.parse(content)

    finder = _LocalDefFinder()
    finder.visit(tree)
    skip_names = finder.functions | _BUILTIN_NAMES

    file = call_site.FileContext(
        file_path=file_path,
        lines=lines,
        tree=tree,
        script=jedi.Script(path=file_path, project=project, environment=env),
        project=project,
        environment=env,
        sources_root=(
            pathlib.Path(sources_root).absolute() if sources_root else None
        ),
    )
    file_detectors = [detector(file) for detector in _DETECTORS]
    for node in ast.walk(tree):
      if timeout and (time.time() - start_time > timeout):
        raise ScanTimeoutError(f"Scan timed out after {timeout} seconds")
      if not isinstance(node, ast.Call) or _should_skip(node, skip_names):
        continue
      local_class = _calls_name(node, finder.classes)
      site = call_site.CallSite(node, file)
      for detector in file_detectors:
        if local_class and not detector.local_classes:
          continue
        if detector.collect(site, results):
          break
  except ScanTimeoutError as e:
    logging.warning("%s: %s", file_path, e, exc_info=True)
    timed_out = True
  except Exception:  # pylint: disable=broad-except
    logging.exception("Error scanning %s", file_path)
  return results, line_count, timed_out


def _should_skip(node: ast.Call, skip_names: AbstractSet[str]) -> bool:
  """Whether the call is to a local function or builtin, or has no position."""
  if _calls_name(node, skip_names):
    return True
  return (
      getattr(node.func, "end_lineno", None) is None
      or getattr(node.func, "end_col_offset", None) is None
  )


def _calls_name(node: ast.Call, names: AbstractSet[str]) -> bool:
  """Whether the call is to a bare name in `names`, e.g. `Foo()`."""
  return isinstance(node.func, ast.Name) and node.func.id in names
