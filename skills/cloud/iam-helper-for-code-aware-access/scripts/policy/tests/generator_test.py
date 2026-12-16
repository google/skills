import dataclasses
import os
import shutil
import tempfile

from absl.testing import absltest
from absl.testing import parameterized
from fakes import policyassist
from generation import birthright
from generation import generator
from generation import status
from google.protobuf import text_format
from scan_results_proto import scan_results_pb2

_TESTDATA_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "testdata"
)
_PROJECT_ID = "my-project"
_PROJECT = f"projects/{_PROJECT_ID}"


@dataclasses.dataclass(frozen=True)
class RolePickerCall:
  """An expected role picker call."""

  # Permissions expected in the request.
  permissions: list[str]
  # Roles returned in the response.
  roles: list[str]


@dataclasses.dataclass(frozen=True)
class Case:
  """A generator test case."""

  # Scan results textproto file name in testdata/.
  scan_results: str
  # Expected response.
  expected: generator.GenerationResult
  # Whether to skip role inference and policy generation.
  skip_roles: bool = False
  # Expected role picker calls, in call order.
  role_picker_calls: list[RolePickerCall] = dataclasses.field(
      default_factory=list
  )


class PolicyGeneratorTest(parameterized.TestCase):

  def setUp(self):
    super().setUp()
    self.cache_dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.cache_dir, ignore_errors=True)

  @parameterized.named_parameters(
      (
          "secret_manager",
          Case(
              scan_results="secret_manager_scanner_results.txtpb",
              role_picker_calls=[
                  RolePickerCall(
                      permissions=[
                          "secretmanager.secrets.create",
                          "secretmanager.versions.access",
                      ],
                      roles=["roles/secretmanager.admin"],
                  )
              ],
              expected=generator.GenerationResult(
                  permissions=[
                      "secretmanager.secrets.create",
                      "secretmanager.versions.access",
                  ],
                  policies={
                      _PROJECT: generator.PolicyMapV1({
                          "roles/secretmanager.admin": {
                              "serviceAccount:sa@my-project.iam.gserviceaccount.com"
                          }
                      })
                  },
              ),
          ),
      ),
      (
          "multi_service",
          Case(
              scan_results="multi_service_scanner_results.txtpb",
              role_picker_calls=[
                  RolePickerCall(
                      permissions=[
                          "bigquery.jobs.create",
                          "pubsub.topics.publish",
                      ],
                      roles=[
                          "roles/bigquery.jobUser",
                          "roles/pubsub.publisher",
                      ],
                  )
              ],
              expected=generator.GenerationResult(
                  permissions=[
                      "bigquery.jobs.create",
                      "pubsub.topics.publish",
                  ],
                  policies={
                      _PROJECT: generator.PolicyMapV1({
                          "roles/bigquery.jobUser": {
                              "{{UNKNOWN EXPLICIT SERVICE ACCOUNT}}"
                          },
                          "roles/pubsub.publisher": {
                              "{{UNKNOWN EXPLICIT SERVICE ACCOUNT}}"
                          },
                      })
                  },
              ),
          ),
      ),
      (
          "multi_service_skip_roles",
          Case(
              scan_results="multi_service_scanner_results.txtpb",
              skip_roles=True,
              expected=generator.GenerationResult(
                  permissions=[
                      "bigquery.jobs.create",
                      "pubsub.topics.publish",
                  ],
                  policies={},
              ),
          ),
      ),
      (
          "storage",
          Case(
              scan_results="storage_scanner_results.txtpb",
              role_picker_calls=[
                  RolePickerCall(
                      permissions=[
                          "storage.buckets.create",
                          "storage.buckets.get",
                      ],
                      roles=["roles/storage.admin"],
                  )
              ],
              expected=generator.GenerationResult(
                  permissions=[
                      "storage.buckets.create",
                      "storage.buckets.get",
                  ],
                  policies={
                      _PROJECT: generator.PolicyMapV1({
                          "roles/storage.admin": {
                              "serviceAccount:sa@my-project.iam.gserviceaccount.com"
                          }
                      })
                  },
              ),
          ),
      ),
      (
          "principals",
          Case(
              scan_results="principals_scanner_results.txtpb",
              role_picker_calls=[
                  RolePickerCall(
                      permissions=["aiplatform.datasets.get"],
                      roles=["roles/aiplatform.viewer"],
                  ),
                  RolePickerCall(
                      permissions=["cloudkms.ekmConnections.get"],
                      roles=["roles/cloudkms.viewer"],
                  ),
              ],
              expected=generator.GenerationResult(
                  permissions=[
                      "aiplatform.datasets.get",
                      "cloudkms.ekmConnections.get",
                  ],
                  policies={
                      _PROJECT: generator.PolicyMapV1({
                          "roles/aiplatform.viewer": {"{{UNKNOWN OAUTH USER}}"},
                          "roles/cloudkms.viewer": {
                              "serviceAccount:target@other.iam.gserviceaccount.com"
                          },
                      }),
                  },
              ),
          ),
      ),
      (
          "adk_agent",
          Case(
              scan_results="ai_agent_scanner_results.txtpb",
              role_picker_calls=[
                  RolePickerCall(
                      permissions=["aiplatform.endpoints.predict"],
                      roles=["roles/aiplatform.user"],
                  )
              ],
              expected=generator.GenerationResult(
                  permissions=["aiplatform.endpoints.predict"],
                  policies={
                      _PROJECT: generator.PolicyMapV1({
                          "roles/aiplatform.user": {
                              "serviceAccount:sa@my-project.iam.gserviceaccount.com"
                          }
                      })
                  },
              ),
          ),
      ),
      (
          "mcp_toolsets",
          Case(
              scan_results="mcp_scanner_results.txtpb",
              role_picker_calls=[
                  RolePickerCall(
                      permissions=[
                          "logging.buckets.get",
                          "logging.logEntries.list",
                          "logging.privateLogEntries.list",
                          "logging.views.access",
                      ],
                      roles=["roles/logging.viewer"],
                  ),
                  RolePickerCall(
                      permissions=["aiplatform.endpoints.predict"],
                      roles=["roles/aiplatform.user"],
                  ),
              ],
              expected=generator.GenerationResult(
                  permissions=[
                      "aiplatform.endpoints.predict",
                      "logging.buckets.get",
                      "logging.logEntries.list",
                      "logging.privateLogEntries.list",
                      "logging.views.access",
                  ],
                  policies={
                      _PROJECT: generator.PolicyMapV1({
                          "roles/logging.viewer": {
                              "serviceAccount:sa@my-project.iam.gserviceaccount.com"
                          },
                          "roles/aiplatform.user": {"{{UNKNOWN OAUTH USER}}"},
                      })
                  },
              ),
          ),
      ),
  )
  def test_generate(self, case: Case):
    session = policyassist.FakePolicyAssistSession()
    session.client_method_mappings = policyassist.load_client_method_mappings()
    session.mcp_server_mappings = policyassist.load_mcp_server_mappings()
    session.resolve_roles_responses = [
        {"roles": [{"name": r} for r in call.roles]}
        for call in case.role_picker_calls
    ]
    policy_generator = generator.PolicyGenerator.create(
        default_principal="sa@my-project.iam.gserviceaccount.com",
        project_id=_PROJECT_ID,
        session=session,
        cache_dir=self.cache_dir,
    )

    result = policy_generator.generate(
        _load_scan_results(case.scan_results), skip_roles=case.skip_roles
    )

    got_permissions = [
        r.json["permissions"]
        for r in session.requests
        if r.url.endswith(":resolveIamRoles")
    ]
    expected_permissions = [
        sorted(set(call.permissions)) for call in case.role_picker_calls
    ]
    self.assertEqual(got_permissions, expected_permissions)
    self.assertEqual(
        dataclasses.replace(result, statuses=status.StatusList()), case.expected
    )

  def test_generate_statuses(self):
    session = policyassist.FakePolicyAssistSession()
    session.mcp_server_mappings = policyassist.load_mcp_server_mappings()
    policy_generator = generator.PolicyGenerator.create(
        default_principal="sa@my-project.iam.gserviceaccount.com",
        project_id=_PROJECT_ID,
        session=session,
        cache_dir=self.cache_dir,
    )

    result = policy_generator.generate(
        _load_scan_results("mcp_scanner_results.txtpb"), skip_roles=True
    )

    self.assertEqual(
        result.statuses.root,
        [
            status.Status(
                reference="agent.py:10",
                identifier="https://logging.googleapis.com/mcp",
                status=status.LookupStatus.OK,
            ),
            status.Status(
                reference="agent.py:20",
                identifier=(
                    "https://us-central1-aiplatform.googleapis.com/mcp/predict"
                ),
                status=status.LookupStatus.OK,
            ),
            status.Status(
                reference="agent.py:30",
                identifier="https://bigquery.googleapis.com/mcp",
                status=status.LookupStatus.OK,
            ),
            status.Status(
                reference="agent.py:40",
                identifier="https://mcp.example.com/mcp",
                status=status.LookupStatus.NOT_FOUND,
            ),
        ],
    )

  def test_generate_unresolved_permissions(self):
    session = policyassist.FakePolicyAssistSession()
    session.client_method_mappings = policyassist.load_client_method_mappings()
    session.resolve_roles_responses = [{
        "roles": [{"name": "roles/storage.admin"}],
        "unresolvedPermissions": ["storage.buckets.unknownAction"],
    }]
    policy_generator = generator.PolicyGenerator.create(
        default_principal="sa@my-project.iam.gserviceaccount.com",
        project_id=_PROJECT_ID,
        session=session,
        cache_dir=self.cache_dir,
    )
    results = scan_results_pb2.ScanResults(
        gapic_calls=[
            scan_results_pb2.GapicCall(
                fullname="google.cloud.storage.Client.get_bucket",
                source_location=scan_results_pb2.SourceLocation(
                    file_path="app.py", line=10
                ),
            )
        ]
    )

    result = policy_generator.generate(results)

    self.assertEqual(
        result.unresolved_permissions, ["storage.buckets.unknownAction"]
    )
    self.assertEqual(
        list(result.policies[_PROJECT].bindings), ["roles/storage.admin"]
    )

  def test_generate_dwd(self):
    session = policyassist.FakePolicyAssistSession()
    session.client_method_mappings = policyassist.load_client_method_mappings()
    policy_generator = generator.PolicyGenerator.create(
        default_principal="sa@my-project.iam.gserviceaccount.com",
        project_id=_PROJECT_ID,
        session=session,
        cache_dir=self.cache_dir,
    )
    results = scan_results_pb2.ScanResults(
        gapic_calls=[
            scan_results_pb2.GapicCall(
                fullname="google.cloud.storage.Client.get_bucket",
                source_location=scan_results_pb2.SourceLocation(
                    file_path="app.py", line=10
                ),
                credentials=scan_results_pb2.Credentials(
                    provenance=scan_results_pb2.PROVENANCE_DWD
                ),
            )
        ]
    )

    result = policy_generator.generate(results)

    self.assertEqual(
        result.statuses.root,
        [
            status.Status(
                reference="app.py:10",
                identifier="google.cloud.storage.Client.get_bucket",
                status=status.LookupStatus.OK,
                principal_status=status.PrincipalStatus.UNSUPPORTED,
            )
        ],
    )
    self.assertEqual(result.policies, {})

  @parameterized.named_parameters(
      (
          "adk_agent",
          scan_results_pb2.ScanResults(
              adk_agents=[
                  scan_results_pb2.AdkAgent(
                      agent_class="google.adk.agents.LlmAgent",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="agent.py", line=10
                      ),
                  )
              ]
          ),
          [
              "roles/cloudtrace.agent",
              "roles/logging.logWriter",
              "roles/monitoring.metricWriter",
              "roles/storage.admin",
          ],
      ),
      (
          "no_adk_agent",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="google.cloud.storage.Client.get_bucket",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="app.py", line=10
                      ),
                  )
              ]
          ),
          ["roles/storage.admin"],
      ),
  )
  def test_generate_birthright_roles(self, results, expected_roles):
    session = policyassist.FakePolicyAssistSession()
    session.client_method_mappings = policyassist.load_client_method_mappings()
    session.resolve_roles_responses = [
        {"roles": [{"name": "roles/storage.admin"}]}
    ]
    policy_generator = generator.PolicyGenerator.create(
        default_principal="sa@my-project.iam.gserviceaccount.com",
        project_id=_PROJECT_ID,
        runtime=birthright.Runtime.CLOUD_RUN,
        session=session,
        cache_dir=self.cache_dir,
    )

    result = policy_generator.generate(results)

    principals = {"serviceAccount:sa@my-project.iam.gserviceaccount.com"}
    self.assertEqual(
        result.policies,
        {
            _PROJECT: generator.PolicyMapV1(
                bindings={role: principals for role in expected_roles}
            )
        },
    )


def _load_scan_results(filename: str) -> scan_results_pb2.ScanResults:
  """Parses a scan results textproto from testdata/."""
  with open(os.path.join(_TESTDATA_DIR, filename), encoding="utf-8") as f:
    return text_format.Parse(f.read(), scan_results_pb2.ScanResults())


if __name__ == "__main__":
  absltest.main()
