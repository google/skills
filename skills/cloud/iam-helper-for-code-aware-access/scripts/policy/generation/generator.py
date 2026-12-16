"""Generates response based on the scan results."""

from collections.abc import Collection, Mapping
import dataclasses

from policyassist import cache
from policyassist import client
from policyassist import gapic_mapping
from policyassist import mcp_mapping
from policyassist import role_picker
import requests
from scan_results_proto import scan_results_pb2

from . import birthright
from . import permissions
from . import resolver
from . import status as status_lib


# Unresolved principal - set on statuses when only permissions are requested.
_NOT_RESOLVED = resolver.PrincipalResult("", status_lib.PrincipalStatus.OK)


@dataclasses.dataclass
class PolicyMapV1:
  """Represents a V1 IAM Policy for a single attachment point."""

  bindings: dict[str, set[str]] = dataclasses.field(
      default_factory=dict
  )  # role_name -> set[principal]

  def to_json(self) -> dict[str, object]:
    """Returns the policy in IAM V1 JSON format, sorted for stable output."""
    return {
        "bindings": [
            {"role": role, "members": sorted(members)}
            for role, members in sorted(self.bindings.items())
        ]
    }


@dataclasses.dataclass(frozen=True)
class GenerationResult:
  """The output of a policy generation run."""

  # The raw permissions required based on the scanner results.
  permissions: list[str] = dataclasses.field(default_factory=list)
  # attachment point -> V1 IAM Policy.
  policies: dict[str, PolicyMapV1] = dataclasses.field(default_factory=dict)
  # Permissions that no returned role grants (see ResolveIamRoles).
  unresolved_permissions: list[str] = dataclasses.field(default_factory=list)
  # The list of statuses including every scanner result item.
  statuses: status_lib.StatusList = dataclasses.field(
      default_factory=status_lib.StatusList
  )


class PolicyGenerator:
  """Generates consolidated GCP IAM Policies grouped by attachment point."""

  def __init__(
      self,
      project_id: str,
      call_resolver: resolver.Resolver,
      method_mapping_client: gapic_mapping.PermissionsMappingClient,
      mcp_tool_mapping_client: mcp_mapping.McpMappingClient,
      role_picker_client: role_picker.RolePickerClient,
      birthright_bindings: Mapping[str, Collection[str]] | None = None,
  ):
    """Initializes the generator with its dependencies.

    Prefer `PolicyGenerator.create` outside of tests.

    Args:
      project_id: The project ID to bind policies to.
      call_resolver: Resolves principals and attachment points.
      method_mapping_client: Fetches client method -> permissions mappings.
      mcp_tool_mapping_client: Fetches MCP server -> tool permissions mappings.
      role_picker_client: Resolves roles for a set of permissions.
      birthright_bindings: Role -> principals to bind on the project in addition
        to the resolved roles.
    """
    self._project_id = project_id
    self._resolver = call_resolver
    self._method_mapping_client = method_mapping_client
    self._mcp_tool_mapping_client = mcp_tool_mapping_client
    self._role_picker_client = role_picker_client
    self._birthright_bindings = birthright_bindings or {}

  @classmethod
  def create(
      cls,
      default_principal: str | None,
      project_id: str = "{project_id}",
      runtime: birthright.Runtime | None = None,
      policyassist_url: str = client.DEFAULT_URL,
      session: requests.Session | None = None,
      cache_dir: str | None = None,
  ) -> "PolicyGenerator":
    """Creates a generator backed by the PolicyAssist API.

    Args:
      default_principal: The principal to bind ADC-authenticated findings to,
        e.g. the workload's service account email. Only needed when generating
        policies (not with `skip_roles`).
      project_id: The project ID to bind policies to.
      runtime: The runtime the workload is deployed to. If set, the default
        principal is granted the birthright roles of the runtime.
      policyassist_url: PolicyAssist API base url (ending in version path).
      session: The HTTP session shared by all PolicyAssist clients. Defaults to
        a session authorized with Application Default Credentials.
      cache_dir: Root directory for the mappings caches. Defaults to
        `cache.get_default_base_dir()`.

    Returns:
      The PolicyGenerator.
    """
    principal = (
        resolver.parse_principal(default_principal) if default_principal else ""
    )
    return cls(
        project_id=project_id,
        call_resolver=resolver.Resolver(
            default_principal=default_principal, project_id=project_id
        ),
        method_mapping_client=gapic_mapping.PermissionsMappingClient(
            cloud_project_id=project_id,
            items_cache=cache.Cache(
                system="mappings",
                base_dir=cache_dir,
                filename="python.json",
                cache_size=1,
            ),
            policyassist_url=policyassist_url,
            session=session,
        ),
        mcp_tool_mapping_client=mcp_mapping.McpMappingClient(
            cloud_project_id=project_id,
            items_cache=cache.Cache(
                system="mcp_mappings",
                base_dir=cache_dir,
                filename="mcp.json",
                cache_size=1,
            ),
            policyassist_url=policyassist_url,
            session=session,
        ),
        role_picker_client=role_picker.RolePickerClient(
            cloud_project_id=project_id,
            policyassist_url=policyassist_url,
            session=session,
        ),
        birthright_bindings={
            role: {principal} for role in birthright.roles(runtime, principal)
        },
    )

  def generate(
      self,
      results: scan_results_pb2.ScanResults,
      skip_roles: bool = False,
  ) -> GenerationResult:
    """Generates a response for the given scan results.

    Args:
      results: The scan results to generate policies for.
      skip_roles: Whether to skip role inference and policy generation.

    Returns:
      The GenerationResult.
    """
    if results.gapic_calls:
      remote_mappings = self._method_mapping_client.fetch_all_permissions()
    else:
      remote_mappings = {}

    if results.mcp_toolsets:
      mcp_mappings = self._mcp_tool_mapping_client.fetch_all()
    else:
      mcp_mappings = {}

    return self._create_response(
        results, remote_mappings, mcp_mappings, skip_roles
    )

  def _create_response(
      self,
      results: scan_results_pb2.ScanResults,
      remote_mappings: Mapping[str, gapic_mapping.PermissionsMapping],
      mcp_mappings: Mapping[str, mcp_mapping.McpServerMapping],
      skip_roles: bool,
  ) -> GenerationResult:
    """Generates a response based on scan results and permission mappings.

    Args:
      results: The scan results to collect permissions for.
      remote_mappings: FQN -> permissions mappings.
      mcp_mappings: Host -> MCP server mappings.
      skip_roles: Whether to skip role inference and policy generation.

    Returns:
      The GenerationResult.
    """
    # GAPIC calls.
    policies_map: dict[str, dict[str, set[str]]] = {}
    statuses = status_lib.StatusList()
    all_permissions = set()
    for call in results.gapic_calls:
      perms = permissions.fqn_to_permission(call.fullname, remote_mappings)
      principal = _NOT_RESOLVED
      if not skip_roles:
        principal = self._resolver.resolve_principal(call.credentials)
      statuses.add(
          call, perms.status, principal.status, principal.principal
      )
      if not perms.permissions:
        continue

      all_permissions.update(perms.permissions)
      if skip_roles or not _is_supported_principal(principal):
        continue
      attachment = self._resolver.resolve_attachment_point(call)
      policies_map.setdefault(attachment, {}).setdefault(
          principal.principal, set()
      ).update(perms.permissions)

    # ADK agents.
    for agent in results.adk_agents:
      result = permissions.agent_to_permission(agent)
      principal = _NOT_RESOLVED
      if not skip_roles:
        principal = self._resolver.resolve_agent_principal(agent)
      statuses.add(
          agent, result.status, principal.status, principal.principal
      )
      all_permissions.update(result.permissions)
      if skip_roles or not _is_supported_principal(principal):
        continue
      policies_map.setdefault(f"projects/{self._project_id}", {}).setdefault(
          principal.principal, set()
      ).update(result.permissions)

    # MCP toolsets.
    for toolset in results.mcp_toolsets:
      result = permissions.toolset_to_permissions(toolset, mcp_mappings)
      principal = _NOT_RESOLVED
      if not skip_roles:
        principal = self._resolver.resolve_principal(toolset.credentials)
      statuses.add(
          toolset, result.status, principal.status, principal.principal
      )
      toolset_perms = result.permissions
      if not toolset_perms:
        continue

      all_permissions.update(toolset_perms)
      if skip_roles or not _is_supported_principal(principal):
        continue
      policies_map.setdefault(f"projects/{self._project_id}", {}).setdefault(
          principal.principal, set()
      ).update(toolset_perms)

    policies = {}
    unresolved = set()
    if not skip_roles:
      policies, unresolved = self._to_v1_policies(policies_map)
      if results.adk_agents:
        self._add_birthright_bindings(policies)

    return GenerationResult(
        policies=policies,
        unresolved_permissions=sorted(unresolved),
        statuses=statuses,
        permissions=sorted(all_permissions),
    )

  def _to_v1_policies(
      self,
      policies_map: Mapping[str, Mapping[str, set[str]]],
  ) -> tuple[dict[str, PolicyMapV1], set[str]]:
    """Converts grouped permissions into V1 IAM Policies via role picking.

    Args:
      policies_map: The grouped permissions to convert.

    Returns:
      The policies, and the permissions that no picked role grants.
    """
    policies: dict[str, PolicyMapV1] = {}
    unresolved: set[str] = set()
    for attachment, principal_map in policies_map.items():
      policies[attachment] = PolicyMapV1()
      for principal, perms in principal_map.items():
        if not perms:
          continue
        res = self._role_picker_client.resolve_iam_roles(perms)
        unresolved.update(res.unresolved_permissions)
        for role in res.roles:
          policies[attachment].bindings.setdefault(role.name, set()).add(
              principal
          )
    return policies, unresolved

  def _add_birthright_bindings(self, policies: dict[str, PolicyMapV1]) -> None:
    """Adds the birthright bindings to the project policy."""
    if not self._birthright_bindings:
      return
    policy = policies.setdefault(f"projects/{self._project_id}", PolicyMapV1())
    for role, principals in self._birthright_bindings.items():
      policy.bindings.setdefault(role, set()).update(principals)


def _is_supported_principal(resolver_result: resolver.PrincipalResult) -> bool:
  """Returns whether the principal is supported."""
  return resolver_result.status != status_lib.PrincipalStatus.UNSUPPORTED
