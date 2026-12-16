import ast
from typing import Optional
import unittest

import jedi
from scan_results_proto import scan_results_pb2
from static_analysis.detectors import call_site
from static_analysis.detectors.gapic import credentials


def _file(code: str) -> call_site.FileContext:
  environment = jedi.InterpreterEnvironment()
  return call_site.FileContext(
      file_path="test.py",
      lines=code.splitlines(),
      tree=ast.parse(code),
      script=jedi.Script(code, environment=environment),
      project=jedi.Project("."),
      environment=environment,
      sources_root=None,
  )


class TestCredentials(unittest.TestCase):

  def test_implicit_credentials_tracing(self):
    # Scenario: Implicit default/implicit credentials
    code = """from google.cloud import container_v1
client = container_v1.ClusterManagerClient()
response = client.list_clusters(parent="foo")
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "list_clusters")
    self.assertIsNotNone(
        target_node, "Target list_clusters call node not found in AST"
    )
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(res.source, "default/implicit")
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_IMPLICIT)
    self.assertEqual(res.identity, scan_results_pb2.IDENTITY_APP)

  def test_explicit_file_credentials_tracing(self):
    # Scenario: Explicit service account key file referenced via a variable
    code = """from google.cloud import container_v1
from google.oauth2 import service_account
credentials = service_account.Credentials.from_service_account_file("key.json")
client = container_v1.ClusterManagerClient(credentials=credentials)
response = client.list_clusters(parent="foo")
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "list_clusters")
    self.assertIsNotNone(
        target_node, "Target list_clusters call node not found in AST"
    )
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(
        res.source,
        "service_account.Credentials.from_service_account_file('key.json')",
    )
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_SA_EXPLICIT)
    self.assertEqual(res.identity, scan_results_pb2.IDENTITY_APP)

  def test_inline_credentials_tracing(self):
    # Scenario: Explicit service account key file instantiated inline
    code = """from google.cloud import container_v1
from google.oauth2 import service_account
client = container_v1.ClusterManagerClient(
    credentials=service_account.Credentials.from_service_account_file(
        "key.json"
    )
)
response = client.list_clusters(parent="foo")
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "list_clusters")
    self.assertIsNotNone(
        target_node, "Target list_clusters call node not found in AST"
    )
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(
        res.source,
        "service_account.Credentials.from_service_account_file('key.json')",
    )
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_SA_EXPLICIT)
    self.assertEqual(res.identity, scan_results_pb2.IDENTITY_APP)

  def test_module_level_credentials_tracing(self):
    # Scenario: Module-level call, uses default credentials
    code = """import vertexai
vertexai.init(project="my-project")
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "init")
    self.assertIsNotNone(target_node, "Target init call node not found in AST")
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(res.source, "default/implicit")
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_IMPLICIT)
    self.assertEqual(res.identity, scan_results_pb2.IDENTITY_APP)

  def test_same_line_assignments_match_by_column(self):
    # Scenario: An explicitly-credentialed client precedes `client` on the
    # same line; `client` itself uses implicit credentials.
    code = """from google.cloud import container_v1 as c
from google.oauth2 import service_account as sa
a = c.ClusterManagerClient(credentials=sa.Credentials()); client = c.ClusterManagerClient()
response = client.list_clusters(parent="foo")
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "list_clusters")
    self.assertIsNotNone(
        target_node, "Target list_clusters call node not found in AST"
    )
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(res.source, "default/implicit")
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_IMPLICIT)

  def test_unresolved_method_traces_receiver(self):
    # Scenario: The client library isn't installed, so Jedi can't infer
    # `client.get_operation`; its credentials come from the receiver.
    code = """from google.cloud import container_v1
from google.oauth2 import service_account
creds = service_account.Credentials.from_service_account_file("key.json")
client = container_v1.ClusterManagerClient(credentials=creds)
operation = client.get_operation(name="foo")
operation.result()
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "result")
    self.assertIsNotNone(
        target_node, "Target result call node not found in AST"
    )
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_SA_EXPLICIT)

  def test_attribute_of_parameter_falls_back_to_parameter(self):
    # Scenario: `holder` is an untyped parameter, so only it has a definition.
    code = """def run(holder):
    holder.client.list_buckets()
"""
    file = _file(code)
    tree = file.tree

    target_node = self._find_call_node(tree, "list_buckets")
    self.assertIsNotNone(
        target_node, "Target list_buckets call node not found in AST"
    )
    res = credentials.trace_credentials(target_node.func.value, file)
    self.assertIsNotNone(res)
    self.assertEqual(res.source, "defined at line 1")
    self.assertEqual(res.provenance, scan_results_pb2.PROVENANCE_UNKNOWN)

  def _find_call_node(
      self, tree: ast.AST, method_name: str
  ) -> Optional[ast.Call]:
    for node in ast.walk(tree):
      if not isinstance(node, ast.Call):
        continue
      if not isinstance(node.func, ast.Attribute):
        continue
      if node.func.attr == method_name:
        return node
    return None


if __name__ == "__main__":
  unittest.main()
