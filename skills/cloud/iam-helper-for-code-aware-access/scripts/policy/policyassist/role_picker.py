"""Role picker client for getting roles given a set of permissions.

Calls the PolicyAssist ResolveIamRoles method, which resolves permissions into
predefined IAM roles that together grant every permission.
"""

from typing import Sequence

from policyassist import client


class Role(client.ApiModel):
  """An IAM role."""

  name: str
  role_type: str = "ROLE_TYPE_UNSPECIFIED"
  grantable_scopes: list[str] = []


class ResolveIamRolesResponse(client.ApiModel):
  """Response to the resolveIamRoles method."""

  roles: list[Role] = []
  reasoning: str = ""
  unresolved_permissions: list[str] = []


class RolePickerClient(client.PolicyAssistClient):
  """Client for fetching roles given a set of permissions."""

  def resolve_iam_roles(
      self, permissions: Sequence[str]
  ) -> ResolveIamRolesResponse:
    """Sends ResolveIamRoles request to the Policy Assist API."""
    if not permissions:
      return ResolveIamRolesResponse()
    return self._post(
        ":resolveIamRoles",
        {"permissions": sorted(set(permissions))},
        ResolveIamRolesResponse,
    )
