#!/usr/bin/env python3
"""Colab Enterprise Notebook Assembly and Verification CLI.

Packages BigQuery SQL and Distributed Graph Flow (DGF) Python pipeline code
into valid v4 Jupyter notebooks (.ipynb), validates Python syntax via ast.parse,
and generates Vertex AI Colab Enterprise console links.
"""

import argparse
import ast
import json
import pathlib
import sys
from typing import Any, Optional
import urllib.parse


def _strip_markdown_fences(text: str) -> str:
  """Strips optional leading and trailing Markdown code fences from a snippet.

  Args:
    text: Raw code or SQL text that may be wrapped in triple-backtick fences.

  Returns:
    The unwrapped, whitespace-stripped snippet string.
  """
  cleaned = text.strip()
  if cleaned.startswith("```"):
    lines = cleaned.splitlines()
    end_idx = (
        -1
        if len(lines) > 1 and lines[-1].strip().startswith("```")
        else len(lines)
    )
    cleaned = "\n".join(lines[1:end_idx]).strip()
  return cleaned


def validate_python_code(python_code: str, enforce_dgf: bool = False) -> None:
  """Validates Python syntax and optionally checks framework constraints.

  Args:
    python_code: Python source code to parse and validate.
    enforce_dgf: When True, rejects imports of unsupported graph libraries
      (``torch_geometric``, ``dgl``, ``spektral``).

  Raises:
    ValueError: If ``python_code`` contains a syntax error or imports a
      forbidden graph framework when ``enforce_dgf`` is True.
  """
  try:
    tree = ast.parse(python_code)
  except SyntaxError as err:
    raise ValueError(f"Syntax error in Python pipeline code: {err}") from err

  if enforce_dgf:
    forbidden = {"torch_geometric", "dgl", "spektral"}
    for node in ast.walk(tree):
      if isinstance(node, ast.Import):
        for alias in node.names:
          if alias.name.split(".")[0] in forbidden:
            raise ValueError(
                f"Forbidden import '{alias.name}'. Only DGF is supported."
            )
      elif isinstance(node, ast.ImportFrom) and node.module:
        if node.module.split(".")[0] in forbidden:
          raise ValueError(
              f"Forbidden import '{node.module}'. Only DGF is supported."
          )


class ColabNotebookBuilder:
  """Builder for creating structured Jupyter/Colab notebooks (.ipynb) and links.

  Attributes:
    colab_base_url: Base URL used when generating standard Google Colab links,
      normalized without a trailing slash.
  """

  def __init__(
      self, colab_base_url: str = "https://colab.research.google.com"
  ) -> None:
    """Initializes the ColabNotebookBuilder.

    Args:
      colab_base_url: Base URL for standard Google Colab web links.
    """
    self.colab_base_url = colab_base_url.rstrip("/")

  def build_notebook(
      self,
      notebook_name: str,
      python_code: str,
      sql_script: Optional[str] = None,
      execution_instructions: str = "",
      enforce_dgf: bool = False,
  ) -> dict[str, Any]:
    """Builds a structured Jupyter notebook (.ipynb) JSON dictionary.

    Args:
      notebook_name: Human-readable title stored in notebook metadata and the
        overview cell.
      python_code: DGF Python pipeline snippet (optionally Markdown-fenced).
      sql_script: Optional BigQuery SQL feature engineering snippet (optionally
        Markdown-fenced).
      execution_instructions: Optional Markdown instructions rendered in the
        overview cell.
      enforce_dgf: Whether to reject non-DGF graph framework imports.

    Returns:
      A nbformat 4.5-compliant notebook dictionary with unique cell ``"id"``
      fields.

    Raises:
      ValueError: If ``python_code`` fails syntax or framework validation.
    """
    clean_py = _strip_markdown_fences(python_code) if python_code else ""
    validate_python_code(clean_py, enforce_dgf=enforce_dgf)

    cells: list[dict[str, Any]] = []

    # 1. Header & Overview Markdown Cell
    overview = (
        f"# 🚀 Pipeline: {notebook_name}\n\n"
        "This notebook was generated using the **Distributed Graph Flow (DGF)**"
        " framework on Google Cloud.\n\n"
    )
    if execution_instructions:
      overview += f"### 📋 Execution Instructions\n{execution_instructions}\n"

    cells.append({
        "id": "overview",
        "cell_type": "markdown",
        "metadata": {},
        "source": [overview],
    })

    # 2. BigQuery SQL Feature Engineering Code Cell (if provided)
    if sql_script and sql_script.strip():
      clean_sql = _strip_markdown_fences(sql_script)
      if clean_sql:
        cells.append({
            "id": "sql-prep",
            "cell_type": "code",
            "execution_count": None,
            "metadata": {"summary": "BigQuery SQL Feature Engineering Setup"},
            "outputs": [],
            "source": [f"%%writefile feature_engineering.sql\n{clean_sql}"],
        })

    # 3. DGF Python Pipeline Code Cell
    cells.append({
        "id": "dgf-pipeline",
        "cell_type": "code",
        "execution_count": None,
        "metadata": {"summary": "DGF Pipeline Execution Cell"},
        "outputs": [],
        "source": [clean_py or "# No code generated"],
    })

    # 4. Execution & Validation Cell
    exec_source = (
        "# Execution & Verification Cell\n"
        "import sys\n"
        f'print("Executing", {repr(notebook_name)}, "under Python",'
        " sys.version)\n"
    )
    cells.append({
        "id": "verification",
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [exec_source],
    })

    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "colab": {
                "name": notebook_name,
                "provenance": [],
                "toc_visible": True,
            },
            "kernelspec": {"display_name": "Python 3", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "cells": cells,
    }

  def get_colab_link(self, filepath: str) -> str:
    """Generates a shareable Colab UI URL link for a notebook path.

    Args:
      filepath: Cloud Storage URI (``gs://...``) or object path to the notebook.

    Returns:
      A formatted standard Google Colab URL pointing to the GCS path.
    """
    clean_path = filepath
    if clean_path.startswith("gs://"):
      clean_path = clean_path[5:]
    return f"{self.colab_base_url}/gcs/{clean_path.lstrip('/')}"

  def get_colab_enterprise_link(
      self, gcs_uri: str = "", project_id: Optional[str] = None
  ) -> str:
    """Generates a Google Cloud Console Vertex AI Colab Enterprise notebooks URL.

    Args:
      gcs_uri: Unused GCS URI retained for signature compatibility; ``gs://``
        notebooks must be imported via Import > Cloud Storage in the console.
      project_id: Optional Google Cloud Project ID query parameter.

    Returns:
      The Vertex AI Colab Enterprise console notebooks URL.
    """
    del gcs_uri  # gs:// URIs must be imported via Import > Cloud Storage in UI.
    url = "https://console.cloud.google.com/vertex-ai/colab/notebooks"
    if project_id:
      return f"{url}?project={urllib.parse.quote(project_id, safe='')}"
    return url


def _build_parser() -> argparse.ArgumentParser:
  """Constructs the CLI argument parser for notebook packaging."""
  parser = argparse.ArgumentParser(
      description="Assemble valid v4 Colab notebook from DGF pipeline."
  )
  parser.add_argument(
      "--notebook-name", required=True, help="Title of notebook."
  )
  parser.add_argument(
      "--python-file",
      required=True,
      type=pathlib.Path,
      help="DGF pipeline file.",
  )
  parser.add_argument(
      "--output-ipynb",
      required=True,
      type=pathlib.Path,
      help="Output destination.",
  )
  parser.add_argument(
      "--sql-file", type=pathlib.Path, default=None, help="Optional SQL file."
  )
  parser.add_argument(
      "--execution-instructions", default="", help="Execution instructions."
  )
  parser.add_argument(
      "--enforce-dgf",
      action="store_true",
      help="Reject non-DGF graph frameworks.",
  )
  parser.add_argument(
      "--gcs-uri", default=None, help="Optional GCS URI for console links."
  )
  parser.add_argument(
      "--project-id",
      default=None,
      help="Optional Google Cloud Project ID for Vertex AI.",
  )
  parser.add_argument(
      "--dry-run",
      action="store_true",
      help="Validate inputs and preview output payload without writing files.",
  )
  parser.add_argument(
      "--force",
      action="store_true",
      help="Overwrite --output-ipynb if it already exists.",
  )
  parser.add_argument(
      "--format",
      choices=("json", "text"),
      default="json",
      help="Output format for stdout payload (default: json).",
  )
  return parser


def main() -> None:
  """Main CLI entrypoint for notebook packaging."""
  args = _build_parser().parse_args()

  try:
    python_code = args.python_file.read_text(encoding="utf-8")
  except (OSError, UnicodeDecodeError) as err:
    sys.exit(f"Error reading Python file {args.python_file}: {err}")

  sql_script = None
  if args.sql_file:
    try:
      sql_script = args.sql_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
      sys.exit(f"Error reading SQL file {args.sql_file}: {err}")

  builder = ColabNotebookBuilder()
  try:
    nb_dict = builder.build_notebook(
        notebook_name=args.notebook_name,
        python_code=python_code,
        sql_script=sql_script,
        execution_instructions=args.execution_instructions,
        enforce_dgf=args.enforce_dgf,
    )
  except ValueError as err:
    sys.exit(f"Validation error: {err}")

  if not args.dry_run:
    write_mode = "w" if args.force else "x"
    try:
      args.output_ipynb.parent.mkdir(parents=True, exist_ok=True)
      with open(args.output_ipynb, write_mode, encoding="utf-8") as f:
        json.dump(nb_dict, f, indent=2)
    except FileExistsError:
      sys.exit(
          f"Error: Output file already exists at {args.output_ipynb}. "
          "Pass --force to overwrite."
      )
    except OSError as err:
      sys.exit(f"Error writing notebook to {args.output_ipynb}: {err}")

  status = "dry_run" if args.dry_run else "success"
  payload: dict[str, Any] = {
      "status": status,
      "dry_run": args.dry_run,
      "notebook_name": args.notebook_name,
      "output_ipynb": str(args.output_ipynb),
      "nbformat": f"{nb_dict['nbformat']}.{nb_dict['nbformat_minor']}",
      "cell_count": len(nb_dict["cells"]),
      "cell_ids": [cell["id"] for cell in nb_dict["cells"]],
  }

  if args.gcs_uri:
    clean_gcs_uri = (
        args.gcs_uri
        if args.gcs_uri.startswith("gs://")
        else f"gs://{args.gcs_uri.lstrip('/')}"
    )
    payload["gcs_uri"] = clean_gcs_uri
    payload["colab_link"] = builder.get_colab_link(clean_gcs_uri)
    payload["colab_enterprise_link"] = builder.get_colab_enterprise_link(
        clean_gcs_uri, project_id=args.project_id
    )
    payload["import_instructions"] = (
        "Open the Vertex AI Colab Enterprise console link and import "
        f"{clean_gcs_uri} via Import > Cloud Storage."
    )

  if args.dry_run:
    print(
        f"Dry-run validated notebook (not written): {args.output_ipynb}",
        file=sys.stderr,
    )
  else:
    print(
        f"Successfully generated notebook: {args.output_ipynb}", file=sys.stderr
    )

  if args.format == "json":
    print(json.dumps(payload, indent=2))
  else:
    print(f"Status: {status} | Notebook: {args.output_ipynb}")
    print(f"Cells ({payload['cell_count']}): {', '.join(payload['cell_ids'])}")
    if args.gcs_uri:
      print(f"Standard Colab Link: {payload['colab_link']}")
      print(
          f"Vertex AI Colab Enterprise Link: {payload['colab_enterprise_link']}"
      )
      print(
          "Vertex AI Colab Enterprise Import Instructions:"
          f" {payload['import_instructions']}"
      )


if __name__ == "__main__":
  main()
