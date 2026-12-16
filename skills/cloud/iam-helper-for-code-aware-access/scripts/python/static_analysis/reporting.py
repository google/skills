"""Progress and statistics that the scanner reports on stderr."""

import dataclasses
import logging
import sys

from scan_results_proto import scan_results_pb2

# How many of the slowest files a verbose report lists.
_SLOWEST_FILES = 20


@dataclasses.dataclass(frozen=True)
class FileScan:
  """How scanning a single file went."""

  path: str
  duration: float
  line_count: int
  timed_out: bool
  findings: int


class ScanReport:
  """Collects how each file scan went, and reports it on stderr.

  Statistics are always printed when the scan finishes. With `verbose`, progress
  is printed as files complete, along with worker errors and the slowest files.
  """

  def __init__(self, total_files: int, verbose: bool):
    self._total_files = total_files
    self._verbose = verbose
    self._completed = 0
    self._scans: list[FileScan] = []

  def scanned(self, scan: FileScan) -> None:
    """Records a file that was scanned."""
    self._advance()
    self._scans.append(scan)

  def failed(self, path: str) -> None:
    """Records a file whose worker raised, from within the `except` block."""
    self._advance()
    if self._verbose:
      sys.stderr.write("\n")
      logging.exception("Error in worker scanning %s", path)

  def finish(self, results: scan_results_pb2.ScanResults) -> None:
    """Writes the end of scan report, with totals from the merged `results`."""
    if self._verbose:
      sys.stderr.write("\n")
      sys.stderr.flush()
      self._write_slowest()
    if self._scans:
      self._write_statistics(results)

  def _advance(self) -> None:
    self._completed += 1
    if self._verbose:
      percentage = (self._completed / self._total_files) * 100
      sys.stderr.write(
          f"\rAnalyzing file {self._completed}/{self._total_files} "
          f"({percentage:.1f}%) ..."
      )
      sys.stderr.flush()

  def _write_slowest(self) -> None:
    if not self._scans:
      return
    sys.stderr.write(f"\nTop {_SLOWEST_FILES} slowest files to scan:\n")
    slowest = sorted(self._scans, key=lambda s: s.duration, reverse=True)
    for scan in slowest[:_SLOWEST_FILES]:
      elapsed = "timeout" if scan.timed_out else f"{scan.duration:.3f}s"
      sys.stderr.write(f"  {elapsed} ({scan.findings} findings): {scan.path}\n")

  def _write_statistics(self, results: scan_results_pb2.ScanResults) -> None:
    """Writes the scan statistics to stderr."""
    files = len(self._scans)
    lines = sum(scan.line_count for scan in self._scans)
    duration = sum(scan.duration for scan in self._scans)
    sys.stderr.write(
        "\nScan Statistics:\n"
        f"  Files scanned: {files}\n"
        f"  Total code lines: {lines}\n"
        f"  Average lines per file: {round(lines / files)}\n"
        f"  Average time per file: {duration / files:.3f}s\n"
    )
    for field, values in results.ListFields():
      sys.stderr.write(f"  Total {field.name}: {len(values)}\n")
