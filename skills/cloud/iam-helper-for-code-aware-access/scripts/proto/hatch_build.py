"""Hatch build hook that generates the ScanResults Python bindings.

The bindings are generated with grpcio-tools into a temporary directory and
force-included into the wheel, so building never writes into the source tree.
This lets the skill run from a read-only install.
"""

import pathlib
import shutil
import tempfile
from typing import Any

from grpc_tools import protoc
from hatchling.builders.hooks.plugin import interface

_PROTO = "scan_results_proto/scan_results.proto"
_OUTPUTS = (
    "scan_results_proto/scan_results_pb2.py",
    "scan_results_proto/scan_results_pb2.pyi",
)


class ProtoBuildHook(interface.BuildHookInterface):
  """Generates *_pb2.py(i) from scan_results.proto at wheel build time."""

  PLUGIN_NAME = "custom"

  def initialize(self, version: str, build_data: dict[str, Any]) -> None:
    del version  # Unused.
    self._out_dir = pathlib.Path(tempfile.mkdtemp(prefix="scan_results_"))
    rc = protoc.main([
        "grpc_tools.protoc",
        f"--proto_path={self.root}",
        f"--python_out={self._out_dir}",
        f"--pyi_out={self._out_dir}",
        str(pathlib.Path(self.root) / _PROTO),
    ])
    if rc != 0:
      raise RuntimeError(f"protoc failed with exit code {rc} for {_PROTO}")
    for rel in _OUTPUTS:
      build_data["force_include"][str(self._out_dir / rel)] = rel

  def finalize(
      self, version: str, build_data: dict[str, Any], artifact_path: str
  ) -> None:
    del version, build_data, artifact_path  # Unused.
    shutil.rmtree(self._out_dir, ignore_errors=True)
