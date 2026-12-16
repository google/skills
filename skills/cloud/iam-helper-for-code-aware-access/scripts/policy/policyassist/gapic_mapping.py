"""Fetches and caches the mapping between client method FQNs and permissions."""

from policyassist import cached_client
from policyassist import client
import pydantic


class PermissionsMapping(client.ApiModel):
  """A mapping between a client method FQN and its permissions (REST format)."""

  fqn: str = pydantic.Field(default="", alias="methodFqn")
  permissions: list[str] = []


class PermissionsMappingClient(
    cached_client.CachedPolicyAssistClient[PermissionsMapping]
):
  """Fetches and caches `fetchClientMethodPermissions` mappings."""

  METHOD = "fetchClientMethodPermissions"
  ITEMS_KEY = "methodMappings"
  ITEM_TYPE = PermissionsMapping

  def fetch_all_permissions(self) -> dict[str, PermissionsMapping]:
    """Returns FQN -> permissions mapping, using the cache if it is current.

    Raises:
      client.PolicyAssistError: If unable to return the mappings.
    """
    return {m.fqn: m for m in self._fetch_items()}
