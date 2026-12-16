"""Classification of credentials by where they come from and whose they are."""

from scan_results_proto import scan_results_pb2

# Prioritized substring patterns matching resolved fully-qualified names (FQNs)
# or code expressions to their respective Provenance.
_CREDENTIAL_PATTERNS = (
    # SA default credentials / Application Default Credentials (ADC)
    ("google.auth.default", scan_results_pb2.PROVENANCE_SA_DEFAULT),
    ("auth.default", scan_results_pb2.PROVENANCE_SA_DEFAULT),
    ("default", scan_results_pb2.PROVENANCE_SA_DEFAULT),
    # Explicit service account key files or dictionaries
    (
        "service_account.Credentials.from_service_account_info",
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    ),
    (
        "service_account.Credentials.from_service_account_file",
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    ),
    (
        "Credentials.from_service_account_info",
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    ),
    (
        "Credentials.from_service_account_file",
        scan_results_pb2.PROVENANCE_SA_EXPLICIT,
    ),
    # OAuth2 user credentials (user consent flow saved tokens)
    (
        "Credentials.from_authorized_user_file",
        scan_results_pb2.PROVENANCE_OAUTH_USER,
    ),
    (
        "Credentials.from_authorized_user_info",
        scan_results_pb2.PROVENANCE_OAUTH_USER,
    ),
    # Compute Engine metadata server ADC variant
    ("compute_engine.Credentials", scan_results_pb2.PROVENANCE_SA_DEFAULT),
    # Impersonated service account credentials
    (
        "impersonated_credentials.Credentials",
        scan_results_pb2.PROVENANCE_IMPERSONATION,
    ),
    ("IDTokenCredentials", scan_results_pb2.PROVENANCE_IMPERSONATION),
)

# Patterns representing OAuth2 authentication flows
_OAUTH_FLOW_PATTERNS = (
    "Flow.from_client_config",
    "Flow.from_client_secrets_file",
    "AppFlow.from_client_secrets_file",
    "AppFlow.from_client_config",
    "InstalledAppFlow.from_client_secrets_file",
    ".run_local_server",
    ".run_console",
)


def to_identity_context(
    prov: scan_results_pb2.Provenance,
) -> scan_results_pb2.Identity:
  """Maps a detailed Provenance to a simplified Identity."""
  if prov in (
      scan_results_pb2.PROVENANCE_SA_DEFAULT,
      scan_results_pb2.PROVENANCE_SA_EXPLICIT,
      scan_results_pb2.PROVENANCE_IMPLICIT,
  ):
    return scan_results_pb2.IDENTITY_APP
  if prov in (
      scan_results_pb2.PROVENANCE_OAUTH_USER,
      scan_results_pb2.PROVENANCE_OAUTH_FLOW,
  ):
    return scan_results_pb2.IDENTITY_USER
  if prov in (
      scan_results_pb2.PROVENANCE_DWD,
      scan_results_pb2.PROVENANCE_IMPERSONATION,
  ):
    return scan_results_pb2.IDENTITY_IMPERSONATED
  return scan_results_pb2.IDENTITY_UNKNOWN


def classify_provenance(
    source_code: str, fqn: str | None = None
) -> scan_results_pb2.Provenance:
  """Classifies the provenance of a credential initialization.

  It first checks the Jedi-resolved FQN (fully qualified name) if available.
  If the FQN does not yield a match, it falls back to source-code substring
  matching.

  Args:
    source_code: The source code string containing the initialization.
    fqn: Optional fully qualified name resolved by Jedi.

  Returns:
    The classified Provenance enum value.
  """
  # 1. Domain-Wide Delegation check (.with_subject)
  if fqn and fqn.endswith(".with_subject"):
    return scan_results_pb2.PROVENANCE_DWD
  if "with_subject" in source_code:
    return scan_results_pb2.PROVENANCE_DWD

  # 2. OAuth Flow checks
  if fqn and any(p in fqn for p in _OAUTH_FLOW_PATTERNS):
    return scan_results_pb2.PROVENANCE_OAUTH_FLOW
  if any(p in source_code for p in _OAUTH_FLOW_PATTERNS):
    return scan_results_pb2.PROVENANCE_OAUTH_FLOW

  # 3. Check Jedi FQN (highly accurate standard patterns)
  if fqn:
    for pattern, provenance in _CREDENTIAL_PATTERNS:
      if pattern in fqn:
        return provenance

  # 4. Fallback to source code string matching
  for pattern, provenance in _CREDENTIAL_PATTERNS:
    if pattern in source_code:
      # Special check: "default" is a generic word; only match it
      # if it belongs to a google auth environment.
      if pattern == "default" and not (
          "google.auth" in source_code
          or "auth.default" in source_code
          or "google.auth.default" in source_code
      ):
        continue
      return provenance

  return scan_results_pb2.PROVENANCE_UNKNOWN


def credentials(
    source: str, provenance: scan_results_pb2.Provenance
) -> scan_results_pb2.Credentials:
  """Returns Credentials from `source`, with the identity of `provenance`."""
  return scan_results_pb2.Credentials(
      source=source,
      provenance=provenance,
      identity=to_identity_context(provenance),
  )


def implicit() -> scan_results_pb2.Credentials:
  """Returns the Application Default Credentials a client falls back to."""
  return credentials("default/implicit", scan_results_pb2.PROVENANCE_IMPLICIT)
