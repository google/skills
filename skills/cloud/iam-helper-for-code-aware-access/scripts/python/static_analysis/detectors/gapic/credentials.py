"""Credentials extraction for GAPIC clients."""

import ast

import jedi
from scan_results_proto import scan_results_pb2

from ... import utils
from .. import call_site
from .. import provenance
from .. import resolve
from . import utils as gapic_utils

# https://googleapis.dev/python/google-api-core/1.21.0/auth.html#service-accounts
_FROM_SA_PREFIX = "from_service_account_"
_CREDS_PARAM = "credentials"

# How many definitions, calls and receivers to follow from a client.
_MAX_DEPTH = 5


def extract_credentials_from_call(
    call_node: ast.Call, file: call_site.FileContext
) -> scan_results_pb2.Credentials:
  """Extracts credentials provenance/identity from a call node.

  Args:
    call_node: The ast.Call node representing the Gapic call.
    file: The file of the call.

  Returns:
    A Credentials object containing provenance.
  """
  # 1. Locate the 'credentials' parameter in the keywords list
  cred_expr = resolve.kwarg(call_node, "credentials")
  if not cred_expr:
    return provenance.implicit()

  # 2. Resolve FQN
  cred_fqn = _get_cred_fqn(cred_expr, file.script)

  # 3. Trace variable assignments
  if isinstance(cred_expr, ast.Name):
    info = _trace_variable_credentials(cred_expr, cred_fqn, file)
    if info:
      return info

  # 4. Inline constructor or direct call
  source_str = ast.unparse(cred_expr).strip()
  return provenance.credentials(
      source_str, provenance.classify_provenance(source_str, cred_fqn)
  )


def trace_credentials(
    client_node: ast.AST, file: call_site.FileContext
) -> scan_results_pb2.Credentials | None:
  """Traces a client instance to the credentials it was created with.

  Follows the most likely patterns of client creation and variable assignment.

  Args:
    client_node: The AST node representing the client instance.
    file: The file the client is used in.

  Returns:
    A Credentials object containing provenance if found, otherwise None.
  """
  creds = _client_credentials(client_node, file, _MAX_DEPTH)
  if creds:
    return creds

  defs = []
  if isinstance(client_node, ast.Name | ast.Attribute):
    defs = resolve.goto(file.script, client_node)
    # Pattern: holder.client, where only `holder` has a definition.
    if not defs and (base := utils.get_base_name_node(client_node)):
      defs = resolve.goto(file.script, base)

  if not defs:
    return None
  return provenance.credentials(
      f"defined at line {defs[0].line}", scan_results_pb2.PROVENANCE_UNKNOWN
  )


def _get_cred_fqn(cred_expr: ast.expr, script: jedi.Script) -> str | None:
  """Uses Jedi's infer to resolve the fully qualified name (FQN)."""
  inferences = utils.safe_infer(script, cred_expr.lineno, cred_expr.col_offset)
  return inferences[0].full_name if inferences else None


def _trace_variable_credentials(
    cred_expr: ast.Name,
    cred_fqn: str | None,
    file: call_site.FileContext,
) -> scan_results_pb2.Credentials | None:
  """Traces variables back to their initial assignment."""
  cred_defs = resolve.goto(file.script, cred_expr)
  if not cred_defs:
    return None
  cred_def = cred_defs[0]
  cred_values = resolve.definition_values(cred_def, file)
  if cred_values:
    source_str = ast.unparse(cred_values[0].expr).strip()
  else:
    source_str = f"passed as argument (defined at line {cred_def.line})"
  return provenance.credentials(
      source_str, provenance.classify_provenance(source_str, cred_fqn)
  )


def _client_credentials(
    expr: ast.expr, file: call_site.FileContext, depth: int
) -> scan_results_pb2.Credentials | None:
  """Returns the credentials of the client `expr` evaluates to, if found."""
  if depth <= 0:
    return None
  results = [
      _value_credentials(value, depth)
      for value in resolve.values(expr, file, depth)
  ]
  return _first(results)


def _value_credentials(
    value: resolve.Value, depth: int
) -> scan_results_pb2.Credentials | None:
  """Returns the credentials of the client `value` is, if found."""
  file = value.file
  match value.expr:
    # Pattern: storage.Client()
    case ast.Call() as call:
      return _call_credentials(call, file, depth)

    # get_client = lambda: storage.Client()
    case ast.Lambda(body=body):
      return _client_credentials(body, file, depth - 1)

    # clients = {"storage": storage.Client()}
    case (
        ast.Dict(values=items)
        | ast.List(elts=items)
        | ast.Tuple(elts=items)
        | ast.Set(elts=items)
    ):
      return _first([_client_credentials(i, file, depth - 1) for i in items])

    # Pattern: vertexai.init(), where the "client" is a module.
    case ast.Name() | ast.Attribute() as expr:
      # Following imports finds the module if it's installed. If it isn't,
      # Jedi only finds the import statement, so look there instead.
      definitions = resolve.goto(file.script, expr, follow_imports=True)
      if not definitions:
        definitions = resolve.goto(file.script, expr)
      if any(d.type == "module" for d in definitions):
        return provenance.implicit()

  return None


def _call_credentials(
    call: ast.Call, file: call_site.FileContext, depth: int
) -> scan_results_pb2.Credentials | None:
  """Returns the credentials of the client `call` returns, if found."""
  if _is_from_service_account(call.func):
    return provenance.credentials(
        ast.unparse(call), scan_results_pb2.PROVENANCE_SA_EXPLICIT
    )
  if resolve.kwarg(call, _CREDS_PARAM) or _is_client(call.func, file.script):
    return extract_credentials_from_call(call, file)

  creds = _callee_credentials(call, file, depth)
  if creds is None and not utils.infer_expr(file.script, call.func):
    # Unresolved, e.g. its library isn't installed: assume a client constructor.
    return provenance.implicit()
  return creds


def _callee_credentials(
    call: ast.Call, file: call_site.FileContext, depth: int
) -> scan_results_pb2.Credentials | None:
  """Returns the credentials of the client the callee of `call` comes from."""
  match call.func:
    # Pattern: client.bucket(), from the client. Else self.get_client().
    case ast.Attribute(value=receiver):
      creds = _client_credentials(receiver, file, depth - 1)
      return creds or _client_credentials(call.func, file, depth - 1)

    # Pattern: classes.get(name)(), a client class looked up at runtime.
    case ast.Call() as func:
      creds = _client_credentials(func, file, depth - 1)
      return creds or extract_credentials_from_call(call, file)

    # Pattern: get_client(), a factory function.
    case func:
      return _client_credentials(func, file, depth - 1)


def _is_from_service_account(func: ast.expr) -> bool:
  """Returns whether `func` is e.g. `Client.from_service_account_json`."""
  match func:
    case ast.Attribute(attr=attr):
      return attr.startswith(_FROM_SA_PREFIX)

    case _:
      return False


def _is_client(func: ast.expr, script: jedi.Script) -> bool:
  """Returns whether Jedi infers `func` to be a client library class.

  Args:
    func: The callee of a call.
    script: The script of the file `func` is in.
  """
  for inf in utils.infer_expr(script, func):
    if inf.type == "class" and _in_client_library(inf.full_name):
      return True
  return False


def _in_client_library(fqn: str | None) -> bool:
  """Returns whether `fqn` is defined in a client library."""
  for root in gapic_utils.IMPORTS:
    if fqn and fqn.startswith(f"{root}."):
      return True
  return False


def _first(
    results: list[scan_results_pb2.Credentials | None],
) -> scan_results_pb2.Credentials | None:
  """Returns the first known credentials in `results`, else the first one."""
  found = [r for r in results if r is not None]
  for r in found:
    if r.provenance != scan_results_pb2.PROVENANCE_UNKNOWN:
      return r
  return found[0] if found else None
