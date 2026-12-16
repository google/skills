"""Context about a call that the scanner shares with every detector."""

import ast
import dataclasses
import functools
import pathlib
from typing import Sequence

import jedi
from scan_results_proto import scan_results_pb2

from .. import utils


@dataclasses.dataclass(frozen=True)
class FileContext:
  """A parsed source file being scanned."""

  file_path: str
  lines: Sequence[str]
  tree: ast.AST
  script: jedi.Script
  project: jedi.Project
  environment: object
  sources_root: pathlib.Path | None


@dataclasses.dataclass
class CallSite:
  """A call in a file, with Jedi inference computed once for all detectors."""

  node: ast.Call
  file: FileContext

  @functools.cached_property
  def inferences(self) -> list[jedi.api.classes.Name]:
    """Jedi inferences for the callee, or [] if Jedi fails."""
    return utils.infer_expr(self.file.script, self.node.func)

  def location(self, resolution: str) -> scan_results_pb2.SourceLocation:
    """Returns the source location of the call."""
    return scan_results_pb2.SourceLocation(
        file_path=self.file.file_path,
        line=self.node.lineno,
        source_line=self.file.lines[self.node.lineno - 1].strip(),
        resolution=resolution,
    )
