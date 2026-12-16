"""Credentials extraction for MCP toolsets."""

import ast

from scan_results_proto import scan_results_pb2

from .. import call_site
from .. import provenance
from .. import resolve


def extract(
    toolset: ast.Call, params: ast.Call, file: call_site.FileContext
) -> scan_results_pb2.Credentials:
  """Returns the credentials of the `toolset` connecting with `params`."""
  # Resolve if an auth scheme and credential are provided. ADK ignores a
  # credential without a scheme.
  if (s := resolve.kwarg(toolset, "auth_scheme")) is not None:
    if (c := resolve.kwarg(toolset, "auth_credential")) is not None:
      return _from_auth_credential(c, file)
    return _unknown(s)

  # Header providers are dynamic and cannot be resolved statically.
  if (p := resolve.kwarg(toolset, "header_provider")) is not None:
    return _unknown(p)

  # Resolves only literal or direct assignment string headers.
  if (h := _from_headers(resolve.kwarg(params, "headers"), file)) is not None:
    return h

  return provenance.implicit()


def _from_auth_credential(
    credential: ast.expr, file: call_site.FileContext
) -> scan_results_pb2.Credentials:
  """Returns the credentials of an `AuthCredential(...)`."""
  resolved = resolve.value(credential, file)
  if not isinstance(resolved, ast.Call):
    return _unknown(credential)

  # e.g. `auth_type=AuthCredentialTypes.SERVICE_ACCOUNT`.
  auth_type = resolve.kwarg_value(resolved, "auth_type", file)
  member = auth_type.attr if isinstance(auth_type, ast.Attribute) else None
  if member == "SERVICE_ACCOUNT":
    account = resolve.kwarg_value(resolved, "service_account", file)
    if not isinstance(account, ast.Call):
      return _unknown(account)
    # ADK uses the default credential over a JSON key.
    default = resolve.kwarg_value(account, "use_default_credential", file)
    is_default = (
        isinstance(default, ast.Constant)
        and isinstance(default.value, bool)
        and default.value
    )
    provenance_type = (
        scan_results_pb2.PROVENANCE_SA_DEFAULT
        if is_default
        else scan_results_pb2.PROVENANCE_SA_EXPLICIT
    )
    return provenance.credentials(ast.unparse(account), provenance_type)

  if member == "OAUTH2":
    return provenance.credentials(
        ast.unparse(resolved), scan_results_pb2.PROVENANCE_OAUTH_FLOW
    )

  return _unknown(resolved)


def _from_headers(
    headers: ast.expr | None, file: call_site.FileContext
) -> scan_results_pb2.Credentials | None:
  """Returns unknown credentials from `headers` if they may hold any."""
  if headers is None:
    return None
  resolved = resolve.value(headers, file)
  if not isinstance(resolved, ast.Dict):
    return _unknown(headers)
  for key in resolved.keys:
    if key is None:
      # A `**spread`, which may hold the Authorization header.
      return _unknown(resolved)
    name = resolve.resolve_str(key, file)
    # NOTE: Bearer token assignments are not traced.
    if name is None or name.lower() == "authorization":
      return _unknown(resolved)
  return None


def _unknown(expr: ast.expr) -> scan_results_pb2.Credentials:
  """Returns credentials from `expr` that could not be classified."""
  return provenance.credentials(
      ast.unparse(expr), scan_results_pb2.PROVENANCE_UNKNOWN
  )
