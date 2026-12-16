"""Python Cloud Access Scanner.

===========================

Problem Statement:
------------------
This script performs static analysis on a Python codebase to identify Google
Cloud, Vertex AI, and Google GenAI client library invocations.
The primary goal is to locate and extract these high-level, Pythonic method
calls (e.g., `google.cloud.storage.Client.create_bucket`).

How It Works:
-------------
1. GAPIC Call Extraction (gapic.py):
    The scanner uses `mypy.build` to generate an Abstract Syntax Tree (AST) of
    the target project, which handles tricky type-resolution paths.
    It walks the AST looking for `CallExpr` nodes and traces back nested
    `MemberExpr` chains to resolve fully qualified import names.

How to Run:
-----------
Run the script passing the target repository source path:
    python3 analyzer.py <project_path> [flags]

Arguments:
    project_path: Path to the target project directory to scan.

Flags:
    -p, --python-env: (Optional) Path to the Python executable of the target
      project's virtualenv (helps Jedi resolve third-party package imports).
    -o, --output:   (Optional) Path to write the ScanResults text proto
      (.txtpb).
    -t, --timeout:  (Optional) Timeout in seconds for scanning a single file
      (default: 60.0).
    -v, --verbose:  (Optional) Display progress and scan details.
    -i, --filter-imports: (Optional) Filter imports upfront (default: False).
      Use --no-filter-imports to disable.
    -w, --workers:  (Optional) Number of worker processes (default: 8).
    --max-file-size-mb: (Optional) Max file size in MB to scan
      (default: 2.0, 0 for unlimited).
    -e, --exclude:  (Optional, repeatable) Glob of files or directories to
      skip, e.g. tests. Pass `-e` once per glob. Globs containing a `/` match
      the path relative to project_path, others match any file or directory
      name. `*` also matches `/`, and a leading `**/` matches at any depth,
      including the top level.
"""

import argparse
import multiprocessing
import sys
import time
from typing import Optional, Sequence

from google.protobuf import text_format
from scan_results_proto import scan_results_pb2
from static_analysis import scanner

# Maximum fraction of CPU cores allocated for worker processes.
CPU_UTILIZATION = 0.6


def calculate_num_workers(workers: int | None = None) -> int:
  """Calculates effective worker count capped by CPU_UTILIZATION ratio.

  Args:
    workers: Optional worker count requested by caller.

  Returns:
    The effective number of worker processes to use.
  """
  max_allowed = max(
      1,
      int(multiprocessing.cpu_count() * CPU_UTILIZATION),
  )
  if workers is None:
    return max_allowed
  return min(workers, max_allowed)


def _format_results(results: scan_results_pb2.ScanResults) -> str:
  """Formats ScanResults as a text proto string, sorted by source location."""
  by_location = lambda f: (f.source_location.file_path, f.source_location.line)
  return text_format.MessageToString(
      scan_results_pb2.ScanResults(
          gapic_calls=sorted(results.gapic_calls, key=by_location),
          adk_agents=sorted(results.adk_agents, key=by_location),
          mcp_toolsets=sorted(results.mcp_toolsets, key=by_location),
      )
  )


def _exclude_glob(value: str) -> str:
  """Rejects globs that can never match a path relative to project_path."""
  if not value:
    raise argparse.ArgumentTypeError("must not be empty")
  if "\\" in value:
    raise argparse.ArgumentTypeError(f"{value!r} must use / as the separator")
  if value.startswith("/") or (len(value) > 1 and value[1] == ":"):
    raise argparse.ArgumentTypeError(
        f"{value!r} must be relative to project_path"
    )
  if value.split("/", 1)[0] in (".", ".."):
    raise argparse.ArgumentTypeError(
        f"{value!r} must not start with ./ or ../"
    )
  return value


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
  """Parses command line arguments."""
  parser = argparse.ArgumentParser(description="Python Cloud Access Scanner")
  parser.add_argument("project_path", help="Path to target project")
  parser.add_argument(
      "-p", "--python-env", default=None, help="Target virtualenv python path"
  )
  parser.add_argument(
      "-v", "--verbose", action="store_true", help="Display progress details"
  )
  parser.add_argument(
      "-o",
      "--output",
      default=None,
      help="Path to output ScanResults .txtpb file",
  )
  parser.add_argument(
      "-t", "--timeout", type=float, default=60.0, help="Per-file timeout (s)"
  )
  parser.add_argument(
      "-i",
      "--filter-imports",
      action=argparse.BooleanOptionalAction,
      default=False,
      help="Filter imports upfront",
  )
  parser.add_argument(
      "-w",
      "--workers",
      type=int,
      default=None,
      help=(
          f"Worker count (min: 1, max {int(CPU_UTILIZATION * 100)}%% CPU cores)"
      ),
  )
  parser.add_argument(
      "--max-file-size-mb",
      type=float,
      default=2.0,
      help="Max file size in MB to scan (default: 2.0, 0 for unlimited)",
  )
  parser.add_argument(
      "-e",
      "--exclude",
      action="append",
      default=[],
      type=_exclude_glob,
      metavar="GLOB",
      help=(
          "Glob of files or directories to skip, e.g. tests. Repeat -e for"
          " several globs. Globs with a / match the path relative to"
          " project_path, others match any file or directory name."
      ),
  )
  return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> None:
  """Main entry point."""
  if argv is None:
    argv = sys.argv[1:]

  args = _parse_args(argv)

  project_path = args.project_path
  python_env = args.python_env
  verbose = args.verbose
  output_path = args.output

  print(f"Scanning: {project_path} for relevant GCP use.", file=sys.stderr)
  if python_env:
    print(f"Using Python environment: {python_env}", file=sys.stderr)

  start_time = time.time()

  results = scanner.scan_sources(
      project_path,
      python_env,
      verbose=verbose,
      timeout=args.timeout,
      filter_imports=args.filter_imports,
      workers=calculate_num_workers(args.workers),
      max_file_size_mb=args.max_file_size_mb,
      exclude=args.exclude,
  )
  elapsed_time = time.time() - start_time

  output = _format_results(results)
  if output_path:
    with open(output_path, "w", encoding="utf-8") as f:
      f.write(output)
  else:
    print(output)

  print(f"  Scan completed in {elapsed_time:.2f} seconds.", file=sys.stderr)
  if output_path:
    print(f"  Results saved to {output_path}", file=sys.stderr)
  print("====================================================", file=sys.stderr)


if __name__ == "__main__":
  main()
