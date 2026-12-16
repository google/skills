import unittest

from absl.testing import parameterized
from generation import validator
from scan_results_proto import scan_results_pb2


class TestValidator(parameterized.TestCase):

  @parameterized.named_parameters(
      ("empty", scan_results_pb2.ScanResults()),
      (
          "full_call",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="google.cloud.storage.Client.get_bucket",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="/src/main.py",
                          line=1,
                          source_line="call()",
                          resolution="jedi",
                      ),
                      client_fullname="google.cloud.storage.Client",
                      credentials=scan_results_pb2.Credentials(
                          source="default()",
                          provenance=scan_results_pb2.PROVENANCE_SA_DEFAULT,
                          identity=scan_results_pb2.IDENTITY_APP,
                      ),
                  )
              ]
          ),
      ),
      (
          "call_without_credentials",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="google.cloud.storage.Client.get_bucket",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="main.py",
                          line=7,
                          source_line="call()",
                          resolution="STATIC",
                      ),
                  )
              ]
          ),
      ),
      (
          "adk_agent",
          scan_results_pb2.ScanResults(
              adk_agents=[
                  scan_results_pb2.AdkAgent(
                      agent_class="google.adk.agents.llm_agent.LlmAgent",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="agent.py",
                          line=3,
                          source_line="LlmAgent()",
                          resolution="jedi",
                      ),
                  )
              ]
          ),
      ),
      (
          "mcp_toolset",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      url="https://storage.googleapis.com/mcp",
                      tool_filters=["list_buckets"],
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="toolset.py",
                          line=3,
                          source_line="Toolset()",
                          resolution="jedi",
                      ),
                  )
              ]
          ),
      ),
  )
  def test_validate_passes(self, results):
    validator.validate(results)

  @parameterized.named_parameters(
      (
          "missing_fullname",
          scan_results_pb2.ScanResults(
              gapic_calls=[scan_results_pb2.GapicCall()]
          ),
          "fullname is required",
      ),
      (
          "missing_source_location",
          scan_results_pb2.ScanResults(
              gapic_calls=[scan_results_pb2.GapicCall(fullname="f")]
          ),
          "source_location is required",
      ),
      (
          "missing_file_path",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="f",
                      source_location=scan_results_pb2.SourceLocation(
                          line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          "source_location.file_path is required",
      ),
      (
          "zero_line",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="f",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=0, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          "source_location.line must be > 0",
      ),
      (
          "empty_client_fullname",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="f",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                      client_fullname="",
                  )
              ]
          ),
          "client_fullname must be non-empty",
      ),
      (
          "missing_credentials_source",
          scan_results_pb2.ScanResults(
              gapic_calls=[
                  scan_results_pb2.GapicCall(
                      fullname="f",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                      credentials=scan_results_pb2.Credentials(),
                  )
              ]
          ),
          "credentials.source is required",
      ),
      (
          "agent_missing_agent_class",
          scan_results_pb2.ScanResults(
              adk_agents=[
                  scan_results_pb2.AdkAgent(
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid AdkAgent \(agent_class is required\)",
      ),
      (
          "agent_missing_source_location",
          scan_results_pb2.ScanResults(
              adk_agents=[scan_results_pb2.AdkAgent(agent_class="a")]
          ),
          r"Invalid AdkAgent \(source_location is required\)",
      ),
      (
          "toolset_missing_url",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid McpToolset \(url is required\)",
      ),
      (
          "toolset_missing_source_location",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      url="https://storage.googleapis.com/mcp",
                  )
              ]
          ),
          r"Invalid McpToolset \(source_location is required\)",
      ),
      (
          "toolset_missing_path",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      url="https://storage.googleapis.com",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid McpToolset \(url must include a toolset path\)",
      ),
      (
          "toolset_root_path",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      url="https://storage.googleapis.com/",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid McpToolset \(url must include a toolset path\)",
      ),
      (
          "toolset_missing_scheme",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      url="storage.googleapis.com/mcp",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid McpToolset \(url must be absolute\)",
      ),
      (
          "toolset_missing_host",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      # tricorder: disable=CommonTypos
                      url="https:///mcp",
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid McpToolset \(url must be absolute\)",
      ),
      (
          "toolset_empty_tool_filter",
          scan_results_pb2.ScanResults(
              mcp_toolsets=[
                  scan_results_pb2.McpToolset(
                      url="https://storage.googleapis.com/mcp",
                      tool_filters=["list_buckets", ""],
                      source_location=scan_results_pb2.SourceLocation(
                          file_path="p", line=1, source_line="s", resolution="r"
                      ),
                  )
              ]
          ),
          r"Invalid McpToolset \(tool_filters must not contain empty names\)",
      ),
  )
  def test_validate_fails(self, results, error_regex):
    with self.assertRaisesRegex(validator.ValidationError, error_regex):
      validator.validate(results)


if __name__ == "__main__":
  unittest.main()
