from absl.testing import absltest
from generation import status
from scan_results_proto import scan_results_pb2


def _location(line: int) -> scan_results_pb2.SourceLocation:
  return scan_results_pb2.SourceLocation(file_path="app.py", line=line)


class StatusListTest(absltest.TestCase):

  def test_add(self):
    statuses = status.StatusList()

    statuses.add(
        scan_results_pb2.GapicCall(
            fullname="google.cloud.storage.Client.get_bucket",
            source_location=_location(1),
        ),
        status.LookupStatus.OK,
    )
    statuses.add(
        scan_results_pb2.AdkAgent(
            agent_class="google.adk.agents.llm_agent.LlmAgent",
            source_location=_location(2),
        ),
        status.LookupStatus.OK,
    )
    statuses.add(
        scan_results_pb2.McpToolset(
            url="https://mcp.example.com/mcp", source_location=_location(3)
        ),
        status.LookupStatus.NOT_FOUND,
    )

    self.assertEqual(
        statuses.root,
        [
            status.Status(
                reference="app.py:1",
                identifier="google.cloud.storage.Client.get_bucket",
                status=status.LookupStatus.OK,
            ),
            status.Status(
                reference="app.py:2",
                identifier="google.adk.agents.llm_agent.LlmAgent",
                status=status.LookupStatus.OK,
            ),
            status.Status(
                reference="app.py:3",
                identifier="https://mcp.example.com/mcp",
                status=status.LookupStatus.NOT_FOUND,
            ),
        ],
    )

  def test_with_status(self):
    a = status.Status(
        reference="app.py:1", identifier="a", status=status.LookupStatus.OK
    )
    b = status.Status(
        reference="app.py:2",
        identifier="b",
        status=status.LookupStatus.NOT_FOUND,
    )
    c = status.Status(
        reference="app.py:3",
        identifier="c",
        status=status.LookupStatus.OK,
        principal_status=status.PrincipalStatus.UNKNOWN,
    )
    statuses = status.StatusList([a, b, c])

    self.assertEqual(statuses.with_status(), statuses)
    self.assertEqual(
        statuses.with_status(status.LookupStatus.NOT_FOUND),
        status.StatusList([b]),
    )
    self.assertEqual(
        statuses.with_status(
            status.LookupStatus.NOT_FOUND, status.PrincipalStatus.UNKNOWN
        ),
        status.StatusList([b, c]),
    )
    self.assertEqual(
        statuses.with_status(status.LookupStatus.PARTIAL), status.StatusList()
    )


if __name__ == "__main__":
  absltest.main()
