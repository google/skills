"""GAPIC package roots and FQN helpers."""

import re

IMPORTS = (
    "google.cloud",
    "google.genai",
    "vertexai",
    # Special case where client is available as google. and google.cloud
    "google.pubsub_v1",
)

# FQN patterns that are commonly found under GAPIC packages, but aren't GAPIC
# API calls.
_IRRELEVANT_FQN_PATTERNS = (
    # Proto methods, e.g. google.cloud.dataproc_v1.types.batches.Batch.to_dict
    r"\.types\.",
    # Class constructors.
    # Note some other common dunders may be relevant, so intentionally narrow.
    r"\.__init__$",
    # Bare constructors, e.g. google.cloud.aiplatform.jobs.CustomJob.
    # Assumption is that upper pascal case names are class names, and are either
    # clients or types, not methods.
    r"\._?[A-Z][A-Za-z0-9_]*$",
    # Private methods, e.g. google.cloud.storage.Client._connection.
    r"\._(?!_)[^.]*$",
)


def clean_gapic_fqn(name: str) -> str:
  """Removes internal package structures like .services.[...].client."""
  name = re.sub(r"\.services\.[a-zA-Z0-9_]+\.(?:async_)?client\.", ".", name)
  name = re.sub(r"\.client\.Client", ".Client", name)
  return name


def in_gapic_package(fqn: str | None) -> bool:
  """Whether `fqn` is in a GAPIC package, e.g. `google.cloud.storage.Client`."""
  if not fqn:
    return False
  return any(imp == fqn or fqn.startswith(f"{imp}.") for imp in IMPORTS)


def is_relevant_fqn(fqn: str | None) -> bool:
  """Checks whether the FQN is relevant to GAPIC API calls."""
  # Not relevant if the import name does not immediately resolve to a Gapic FQN.
  if not in_gapic_package(fqn):
    return False

  # Irrelevant results include several types of proto and class methods.
  for pattern in _IRRELEVANT_FQN_PATTERNS:
    if re.search(pattern, fqn):
      return False

  return True
