"""Golden tests: scans each testdata file and compares with its textproto.

Each tested `<name>.py.txt` has a `<name>.textproto` golden next to it, holding
the full expected ScanResults (with file paths relative to the scan root).
"""

import glob
import os
import shutil
import tempfile
import unittest

from absl.testing import parameterized
from google.protobuf import text_format
import jedi
from scan_results_proto import scan_results_pb2
from static_analysis import scanner

_TESTDATA_DIR = os.path.dirname(__file__)
_FAKES_DIR = os.path.join(_TESTDATA_DIR, "fakes")


def _case(name: str, deps: tuple[str, ...] = ()) -> dict[str, object]:
  """Returns test parameters for testdata `name`, which imports `deps`."""
  return dict(testcase_name=name.replace("/", "_"), name=name, deps=deps)


_CASES = (
    _case("adk/agent_alias"),
    _case("adk/agent_factory"),
    _case("adk/gapic_tool"),
    _case("adk/imported_subclass", deps=("adk/custom_agents",)),
    _case("adk/llm_agent"),
    _case("adk/llm_agent_subclass"),
    _case("adk/sub_agents"),
    _case("advanced/async_clients"),
    _case("advanced/chained_calls"),
    _case("advanced/generator_yield"),
    _case("advanced/local_inheritance"),
    _case("advanced/return_value_methods"),
    _case("aliasing/chained_variable_propagation"),
    _case("aliasing/method_reassignment"),
    _case("aliasing/variable_reassignment"),
    _case("complex_data/client_in_dict"),
    _case("complex_data/client_in_list"),
    _case("complex_data/dict_get_lookup"),
    _case("compound/classmethod_decorator_aliasing"),
    _case("compound/dict_get_match_partial"),
    _case("compound/importlib_classmethod_or"),
    _case("compound/nested_factory_getattr"),
    _case("compound/property_ternary_aliasing"),
    _case("compound/try_property_unpacking_ternary"),
    _case("control_flow/conditionals"),
    _case("control_flow/context_managers"),
    _case("control_flow/exception_handling"),
    _case("control_flow/loops"),
    _case("control_flow/pattern_matching"),
    _case("control_flow/ternary_operator"),
    _case("control_flow/try_except_assign"),
    _case("control_flow/with_ternary"),
    _case("credentials/client_options"),
    _case("credentials/client_tracing"),
    _case("credentials/implicit_adc"),
    _case("credentials/receiver_tracing"),
    _case("credentials/service_account_info"),
    _case(
        "cross_file/imported_class_alias",
        deps=("cross_file/importlib_factory",),
    ),
    _case(
        "cross_file/imported_class_property",
        deps=("cross_file/service_module",),
    ),
    _case(
        "cross_file/imported_factory",
        deps=("cross_file/helper_module",),
    ),
    _case("dynamic/decorator_wrapper"),
    _case("dynamic/dynamic_factory"),
    _case("dynamic/functools_partial"),
    _case("dynamic/getattr_dynamic"),
    _case("dynamic/importlib_dynamic"),
    _case("expected_failures/eval_exec"),
    _case("expressions/boolean_short_circuit"),
    _case("expressions/direct_expression_call"),
    _case("expressions/global_access"),
    _case("expressions/tuple_unpacking"),
    _case("expressions/unpacking_ternary"),
    _case("functional/lambda_callable"),
    _case("functional/method_argument"),
    _case("imports/direct_import"),
    _case("imports/from_import"),
    _case("imports/import_alias"),
    _case("mcp/auth_credential"),
    _case("mcp/headers"),
    _case("mcp/indirect_args"),
    _case("mcp/non_google_url"),
    _case("mcp/stdio_server"),
    _case("mcp/tool_filter"),
    _case("mcp/url_shapes"),
    _case("oop/class_attribute"),
    _case("oop/classmethod_factory"),
    _case("oop/decorated_factory_attribute"),
    _case("oop/dunder_call"),
    _case("oop/static_method"),
    _case("oop/injected_client"),
    _case("oop/property_getter"),
    _case("scoping/class_instance"),
    _case("scoping/factory_conditional_return"),
    _case("scoping/function_argument"),
    _case("scoping/function_scope"),
    _case("scoping/nested_factory_functions"),
    _case("scoping/returned_from_function"),
    _case("type_annotations/dynamic_factory_typed"),
    _case("type_annotations/function_param"),
    _case("type_annotations/importlib_typed"),
)


class GoldensTest(parameterized.TestCase):

  def test_all_goldens_have_cases(self):
    goldens = {
        path.removesuffix(".textproto")
        for path in glob.glob(
            "**/*.textproto", root_dir=_TESTDATA_DIR, recursive=True
        )
    }
    cases = {case["name"] for case in _CASES}
    self.assertEmpty(sorted(goldens - cases))

  @parameterized.named_parameters(*_CASES)
  def test_golden(self, name: str, deps: tuple[str, ...]):
    root = self.enter_context(tempfile.TemporaryDirectory())

    actual = _scan(name, deps, root)

    with open(os.path.join(_TESTDATA_DIR, f"{name}.textproto")) as f:
      want = scan_results_pb2.ScanResults()
      text_format.Parse(f.read(), want)
    # Goldens hold paths relative to the scan root, which varies per run.
    for result in [*want.gapic_calls, *want.adk_agents, *want.mcp_toolsets]:
      location = result.source_location
      location.file_path = os.path.join(root, location.file_path)

    self.assertMultiLineEqual(
        text_format.MessageToString(actual), text_format.MessageToString(want)
    )


def _scan(
    name: str, deps: tuple[str, ...], root: str
) -> scan_results_pb2.ScanResults:
  """Scans testdata `name` with the fakes and `deps` importable from `root`."""
  shutil.copytree(_FAKES_DIR, root, dirs_exist_ok=True, copy_function=_copy)
  for testdata in (name, *deps):
    src = os.path.join(_TESTDATA_DIR, f"{testdata}.py.txt")
    _copy(src, os.path.join(root, os.path.basename(src)))
  path = os.path.join(root, f"{os.path.basename(name)}.py")
  results, _, _ = scanner.scan_file(
      path,
      jedi.Project(root),
      jedi.InterpreterEnvironment(),
      sources_root=root,
  )
  return results


def _copy(src: str, dst: str) -> None:
  """Copies a `.py.txt` testdata file to `dst` as `.py`."""
  shutil.copy(src, dst.removesuffix(".txt"))


if __name__ == "__main__":
  unittest.main()
