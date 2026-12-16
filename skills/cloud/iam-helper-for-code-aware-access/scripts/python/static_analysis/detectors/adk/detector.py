"""ADK agent detection.

ADK agents are detected from class instantiations (e.g. `LlmAgent(...)`), which
Jedi resolves directly. Subclasses of ADK agents defined in the scanned project,
e.g. `class MyAgent(LlmAgent)`, are resolved up to `_MAX_DEPTH` levels deep.
"""

import ast
import pathlib
import re

import jedi
from scan_results_proto import scan_results_pb2

from ... import utils
from .. import base
from .. import call_site
from .. import resolve

# Matches the FQN of Python ADK agent classes, e.g.
# google.adk.agents.llm_agent.LlmAgent.
_AGENT_CLASS_REGEXP = re.compile(r"^google\.adk\.agents\..*Agent$")

# How many levels of project-defined subclasses to follow to an ADK agent.
_MAX_DEPTH = 3


class AdkDetector(base.Detector):
  """Detects instantiations of ADK agent classes."""

  imports = ("google.adk",)
  local_classes = True

  def __init__(self, file: call_site.FileContext):
    super().__init__(file)
    # Cache resolved ADK agent classes by (module_path, name, line) to avoid
    # repeated inference.
    self._agent_classes: dict[
        tuple[pathlib.Path | None, str, int | None], str | None
    ] = {}

  def collect(
      self, site: call_site.CallSite, results: scan_results_pb2.ScanResults
  ) -> bool:
    for inf in site.inferences:
      if inf.type != "class":
        continue
      if agent_class := self._agent_class(inf):
        results.adk_agents.append(
            scan_results_pb2.AdkAgent(
                agent_class=agent_class,
                source_location=site.location("jedi"),
            )
        )
        return True
    return False

  def _agent_class(self, cls: jedi.api.classes.Name) -> str | None:
    """Returns the ADK agent class `cls` is or subclasses, if any."""
    if _is_agent_class(cls.full_name):
      return cls.full_name
    key = (cls.module_path, cls.name, cls.line)
    if key not in self._agent_classes:
      self._agent_classes[key] = self._agent_base(cls)
    return self._agent_classes[key]

  def _agent_base(
      self, cls: jedi.api.classes.Name, depth: int = 0
  ) -> str | None:
    """Returns the ADK agent class that `cls` subclasses, if any."""
    if depth >= _MAX_DEPTH:
      return None
    # Only classes defined in project files are followed.
    file = resolve.project_file(cls.module_path, self.file)
    if file is None:
      return None
    nodes = resolve.definition_nodes(cls, file)
    node = next((n for n in nodes if isinstance(n, ast.ClassDef)), None)
    if node is None:
      return None

    for base_expr in node.bases:
      for base_cls in utils.infer_expr(file.script, base_expr):
        if base_cls.type != "class":
          continue
        if _is_agent_class(base_cls.full_name):
          return base_cls.full_name
        if agent_class := self._agent_base(base_cls, depth + 1):
          return agent_class
    return None


def _is_agent_class(fqn: str | None) -> bool:
  """Checks whether the FQN is an ADK agent class."""
  return bool(fqn) and bool(_AGENT_CLASS_REGEXP.fullmatch(fqn))
