"""GAPIC client library call detection.

Calls are resolved with Jedi first. When Jedi can't resolve a call, the AST
fallback traces the receiver back to a client construction instead.
"""

import ast

import jedi
from scan_results_proto import scan_results_pb2

from ... import utils as analysis_utils
from .. import base
from .. import call_site
from .. import resolve
from . import ast_fallback
from . import credentials
from . import utils


class GapicDetector(base.Detector):
  """Detects GAPIC client calls and the credentials the client uses."""

  imports = utils.IMPORTS

  def __init__(self, file: call_site.FileContext):
    super().__init__(file)
    # One scanner per file, lazily loads the tree into an AST index.
    self._fallback = ast_fallback.FallbackScanner(file)

  def collect(
      self, site: call_site.CallSite, results: scan_results_pb2.ScanResults
  ) -> bool:
    # Pattern: client.common_project_path("p"), which makes no request.
    if any(_is_static_helper(inf) for inf in site.inferences):
      return False
    call = self._from_jedi(site)
    if call is None:
      call = self._fallback.infer_from_ast_fallback(site.node)
    calls = [call] if call else []
    calls.extend(self._method_arguments(site))
    results.gapic_calls.extend(calls)
    return bool(calls)

  def _method_arguments(
      self, site: call_site.CallSite
  ) -> list[scan_results_pb2.GapicCall]:
    """Returns the client methods passed to `site` uncalled.

    This is intended to catch common patterns like:
      * `executor.submit(client.method, ...)`

    Only attributes passed to a callable that takes a callable are checked, and
    only those of a client, cheapest check first. It may rarely have false
    positives, e.g. when a client method is passed to a function that does not
    call it.

    Args:
      site: The call the methods are passed to.
    """
    arguments = resolve.attribute_arguments(site.node)
    if not arguments:
      return []
    # Only callables that take a callable may call a method passed to them.
    if not any(resolve.takes_callable(inf) for inf in site.inferences):
      return []
    calls = []
    for arg in arguments:
      # Only a client's methods; its type is shared by all its attributes.
      if not self._is_client(arg.value):
        continue
      # Pattern: f(client.method), resolved as if called: client.method().
      reference = call_site.CallSite(
          ast.copy_location(ast.Call(func=arg, args=[], keywords=[]), arg),
          self.file,
      )
      if any(inf.type == "function" for inf in reference.inferences):
        if call := self._from_jedi(reference):
          calls.append(call)
    return calls

  def _is_client(self, expr: ast.expr) -> bool:
    """Whether Jedi infers `expr` to be in a GAPIC package, e.g. a client."""
    inferences = analysis_utils.infer_expr(self.file.script, expr)
    return any(utils.in_gapic_package(inf.full_name) for inf in inferences)

  def _from_jedi(
      self, site: call_site.CallSite
  ) -> scan_results_pb2.GapicCall | None:
    """Returns the call for the first relevant Jedi inference, if any."""
    for inf in site.inferences:
      if call := self._from_inference(inf, site):
        return call
    return None

  def _from_inference(
      self, inf: jedi.api.classes.Name, site: call_site.CallSite
  ) -> scan_results_pb2.GapicCall | None:
    """Builds a GapicCall from a single Jedi inference, if it's relevant."""
    fqn = inf.full_name
    if not fqn:
      return None
    fqn = utils.clean_gapic_fqn(fqn)

    if not utils.is_relevant_fqn(fqn):
      return None

    node = site.node

    parent_context = inf.parent()
    client_fqn = None
    if parent_context:
      client_fqn = utils.clean_gapic_fqn(parent_context.full_name)

    credentials_info = None
    if inf.type == "class":
      credentials_info = credentials.extract_credentials_from_call(
          node, self.file
      )
    elif isinstance(node.func, ast.Attribute):
      credentials_info = credentials.trace_credentials(
          node.func.value, self.file
      )

    return scan_results_pb2.GapicCall(
        fullname=fqn,
        source_location=site.location("jedi"),
        client_fullname=client_fqn,
        credentials=credentials_info,
    )


def _is_static_helper(inf: jedi.api.classes.Name) -> bool:
  """Returns whether `inf` is a static method of a relevant client library."""
  fqn = utils.clean_gapic_fqn(inf.full_name or "")
  if not utils.is_relevant_fqn(fqn):
    return False
  return analysis_utils.is_static_method(inf)
