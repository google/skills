#!/bin/bash
# Read-only prerequisite audit for Google Cloud ML Diagnostics infrastructure.
# Emits structured JSON to stdout and concise diagnostics to stderr.

set -uo pipefail

readonly ATTRIBUTION_VALUE="agent-skills/1.0 (skill:mldiagnostics-infra-setup)"
readonly REQUIRED_APIS=(
  "hypercomputecluster.googleapis.com"
  "logging.googleapis.com"
  "storage.googleapis.com"
)
readonly OPTIONAL_APIS=(
  "aiplatform.googleapis.com"
  "osconfig.googleapis.com"
)
readonly REQUIRED_GSA_FIXED_ROLES=(
  "roles/logging.logWriter"
  "roles/storage.objectUser"
  "roles/storage.bucketViewer"
)

usage() {
  cat <<'EOF'
Usage: verify_mldiagnostics_prereqs.sh [OPTIONS]

Read-only prerequisite audit for Google Cloud ML Diagnostics infrastructure.
Outputs valid JSON on stdout and human-readable diagnostics on stderr.

Options:
  --project <project_id>           Alphanumeric Google Cloud project ID
                                   (defaults to CLOUDSDK_CORE_PROJECT or active gcloud project).
  --gsa <gsa_email>                Optional Google Service Account email to inspect
                                   for direct unconditional project-level IAM bindings.
  --orchestrator <gke|slurm|custom> Target orchestrator (default: gke).
                                   Checks kubectl availability when set to gke.
  --no-attribution                 Omit CLOUDSDK_METRICS_REQUEST_ATTRIBUTION on gcloud calls.
  -h, --help                       Show this help message and exit 0.

Exit codes:
  0  READY (all audited prerequisites satisfied)
  1  Usage error, invalid/missing project ID or GSA email, or missing gcloud/alpha CLI
  2  ACTION_REQUIRED or INCOMPLETE_PERMISSIONS (missing or unverified prerequisites)

Examples:
  bash scripts/verify_mldiagnostics_prereqs.sh --project my-project --orchestrator gke
  bash scripts/verify_mldiagnostics_prereqs.sh --project my-project --orchestrator slurm \
    --gsa sa-workload@my-project.iam.gserviceaccount.com
EOF
}

log_err() {
  printf '[verify_mldiagnostics_prereqs] %s\n' "$1" >&2
}

has_exact_line() {
  local haystack="$1"
  local needle="$2"
  [[ $'\n'"${haystack}"$'\n' == *$'\n'"${needle}"$'\n'* ]]
}

json_escape() {
  local raw="$1"
  local out=""
  local i ch
  for (( i = 0; i < ${#raw}; i++ )); do
    ch="${raw:i:1}"
    case "${ch}" in
      '\') out+='\\' ;;
      '"') out+='\"' ;;
      $'\n') out+='\n' ;;
      $'\r') out+='\r' ;;
      $'\t') out+='\t' ;;
      *) out+="${ch}" ;;
    esac
  done
  printf '%s' "${out}"
}

json_bool_or_str() {
  local val="$1"
  if [[ "${val}" == "true" || "${val}" == "false" ]]; then
    printf '%s' "${val}"
  else
    printf '"%s"' "$(json_escape "${val}")"
  fi
}

json_string_array() {
  local first="true"
  local item
  printf '['
  if (( $# > 0 )); then
    for item in "$@"; do
      if [[ "${first}" == "true" ]]; then
        first="false"
      else
        printf ','
      fi
      printf '"%s"' "$(json_escape "${item}")"
    done
  fi
  printf ']'
}

run_gcloud() {
  local use_attribution="$1"
  shift
  # Force prompts enabled with /dev/null stdin so gcloud never silently
  # auto-installs missing components (CLOUDSDK_CORE_DISABLE_PROMPTS=1 accepts
  # default=True) and never blocks waiting on a TTY prompt.
  if [[ "${use_attribution}" == "true" ]]; then
    CLOUDSDK_METRICS_REQUEST_ATTRIBUTION="${ATTRIBUTION_VALUE}" \
      CLOUDSDK_CORE_DISABLE_PROMPTS=0 \
      gcloud "$@" </dev/null
  else
    env -u CLOUDSDK_METRICS_REQUEST_ATTRIBUTION \
      CLOUDSDK_CORE_DISABLE_PROMPTS=0 \
      gcloud "$@" </dev/null
  fi
}

main() {
  local project_id=""
  local gsa_email=""
  local orchestrator="gke"
  local use_attribution="true"

  while (( $# > 0 )); do
    case "$1" in
      --project)
        if (( $# < 2 )) || [[ -z "$2" || "$2" == -* ]]; then
          log_err "ERROR: --project requires a non-empty value."
          exit 1
        fi
        project_id="$2"
        shift 2
        ;;
      --project=*)
        project_id="${1#*=}"
        if [[ -z "${project_id}" || "${project_id}" == -* ]]; then
          log_err "ERROR: --project requires a non-empty value."
          exit 1
        fi
        shift
        ;;
      --gsa)
        if (( $# < 2 )) || [[ -z "$2" || "$2" == -* ]]; then
          log_err "ERROR: --gsa requires a non-empty value."
          exit 1
        fi
        gsa_email="$2"
        shift 2
        ;;
      --gsa=*)
        gsa_email="${1#*=}"
        if [[ -z "${gsa_email}" || "${gsa_email}" == -* ]]; then
          log_err "ERROR: --gsa requires a non-empty value."
          exit 1
        fi
        shift
        ;;
      --orchestrator)
        if (( $# < 2 )) || [[ -z "$2" || "$2" == -* ]]; then
          log_err "ERROR: --orchestrator requires a non-empty value."
          exit 1
        fi
        orchestrator="$2"
        shift 2
        ;;
      --orchestrator=*)
        orchestrator="${1#*=}"
        if [[ -z "${orchestrator}" || "${orchestrator}" == -* ]]; then
          log_err "ERROR: --orchestrator requires a non-empty value."
          exit 1
        fi
        shift
        ;;
      --no-attribution)
        use_attribution="false"
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        log_err "ERROR: Unknown option: $1 (use --help for usage)."
        exit 1
        ;;
    esac
  done

  case "${orchestrator}" in
    gke|slurm|custom)
      ;;
    *)
      log_err "ERROR: Invalid --orchestrator '${orchestrator}'. Expected gke, slurm, or custom."
      exit 1
      ;;
  esac

  local gsa_regex='^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
  if [[ -n "${gsa_email}" ]] && [[ ! "${gsa_email}" =~ ${gsa_regex} ]]; then
    log_err "ERROR: Invalid --gsa email '${gsa_email}'. Pass a bare service account email without a 'serviceAccount:' prefix."
    exit 1
  fi

  local gcloud_installed="false"
  local gcloud_alpha_available="false"
  local kubectl_status="not_applicable"
  local billing_enabled="unknown"
  local analytics_enabled="unknown"
  local missing=()
  local unverified=()

  if command -v gcloud >/dev/null 2>&1; then
    gcloud_installed="true"
  else
    log_err "ERROR: gcloud CLI not found on PATH. Install Google Cloud CLI first."
    printf '{"project_id":"%s","orchestrator":"%s","checks":{"gcloud_installed":false,"gcloud_alpha_mldiagnostics_available":false},"missing":["gcloud"],"unverified":[],"status":"CLI_MISSING"}\n' \
      "$(json_escape "${project_id}")" "$(json_escape "${orchestrator}")"
    exit 1
  fi

  if [[ -z "${project_id}" ]]; then
    if [[ -n "${CLOUDSDK_CORE_PROJECT:-}" ]]; then
      project_id="${CLOUDSDK_CORE_PROJECT}"
    else
      local configured_project
      configured_project="$(run_gcloud "${use_attribution}" config get-value project 2>/dev/null | tr -d '[:space:]')"
      if [[ -n "${configured_project}" && "${configured_project}" != "(unset)" ]]; then
        project_id="${configured_project}"
      fi
    fi
  fi

  if [[ -z "${project_id}" ]]; then
    log_err "ERROR: Project ID not provided and no active gcloud project is configured. Pass --project <project_id>."
    exit 1
  fi

  if [[ "${project_id}" =~ ^[0-9]+$ ]]; then
    log_err "ERROR: '${project_id}' looks like a numeric project number. Pass the alphanumeric project ID instead."
    exit 1
  fi

  # Mirrors Cloud SDK _VALID_PROJECT_REGEX (optional domain prefix + ID) while
  # blocking leading hyphens from flag-like values.
  local project_regex='^(([a-z0-9][-a-z0-9]{0,62}\.)*([a-z]([-a-z0-9]{0,61}[a-z0-9])?):)?([a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?)$'
  if [[ ! "${project_id}" =~ ${project_regex} ]]; then
    log_err "ERROR: Invalid project ID '${project_id}'. Expected a valid Google Cloud project ID (for example 'my-project' or 'example.com:my-project')."
    exit 1
  fi

  if run_gcloud "${use_attribution}" alpha mldiagnostics --help >/dev/null 2>&1; then
    gcloud_alpha_available="true"
  else
    log_err "ERROR: 'gcloud alpha mldiagnostics' is unavailable. Instruct user to install Cloud SDK 594.0.0+ and run 'gcloud components install alpha'."
    printf '{"project_id":"%s","orchestrator":"%s","checks":{"gcloud_installed":true,"gcloud_alpha_mldiagnostics_available":false},"missing":["gcloud_alpha_mldiagnostics"],"unverified":[],"status":"CLI_MISSING"}\n' \
      "$(json_escape "${project_id}")" "$(json_escape "${orchestrator}")"
    exit 1
  fi

  if [[ "${orchestrator}" == "gke" ]]; then
    if command -v kubectl >/dev/null 2>&1 && kubectl version --client >/dev/null 2>&1 </dev/null; then
      kubectl_status="true"
    else
      kubectl_status="false"
      missing+=("kubectl")
      log_err "MISSING: kubectl is required for GKE DaemonSet setup."
    fi
  fi

  local billing_raw
  local billing_rc=0
  billing_raw="$(run_gcloud "${use_attribution}" billing projects describe "${project_id}" --format="value(billingEnabled)" 2>/dev/null)" || billing_rc=$?
  billing_raw="$(printf '%s' "${billing_raw}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
  if (( billing_rc != 0 )); then
    billing_enabled="unknown"
    unverified+=("billing_enabled")
    log_err "UNVERIFIED: Unable to query billing status (check caller IAM permissions, auth, API enablement, or connectivity)."
  elif [[ "${billing_raw}" == "true" ]]; then
    billing_enabled="true"
  else
    billing_enabled="false"
    missing+=("billing_enabled")
    log_err "MISSING: Billing account is not enabled on project '${project_id}'."
  fi

  local enabled_services
  local services_rc=0
  enabled_services="$(run_gcloud "${use_attribution}" services list --enabled --project="${project_id}" --format="value(config.name)" 2>/dev/null)" || services_rc=$?

  local req_api_json="{"
  local opt_api_json="{"
  local logging_api_enabled="unknown"
  local first="true"
  local api
  for api in "${REQUIRED_APIS[@]}"; do
    local api_state="false"
    if (( services_rc != 0 )); then
      api_state="unknown"
      unverified+=("api:${api}")
    elif has_exact_line "${enabled_services}" "${api}"; then
      api_state="true"
    else
      api_state="false"
      missing+=("api:${api}")
      log_err "MISSING: Required API '${api}' is not enabled."
    fi
    if [[ "${api}" == "logging.googleapis.com" ]]; then
      logging_api_enabled="${api_state}"
    fi
    if [[ "${first}" == "true" ]]; then
      first="false"
    else
      req_api_json+=","
    fi
    req_api_json+="\"$(json_escape "${api}")\":$(json_bool_or_str "${api_state}")"
  done
  req_api_json+="}"
  if (( services_rc != 0 )); then
    log_err "UNVERIFIED: Unable to list enabled APIs (check caller IAM permissions, auth, or connectivity)."
  fi

  first="true"
  for api in "${OPTIONAL_APIS[@]}"; do
    local api_state="false"
    if (( services_rc != 0 )); then
      api_state="unknown"
    elif has_exact_line "${enabled_services}" "${api}"; then
      api_state="true"
    fi
    if [[ "${first}" == "true" ]]; then
      first="false"
    else
      opt_api_json+=","
    fi
    opt_api_json+="\"$(json_escape "${api}")\":$(json_bool_or_str "${api_state}")"
  done
  opt_api_json+="}"

  if [[ "${logging_api_enabled}" == "false" ]]; then
    analytics_enabled="unknown"
    unverified+=("observability_analytics_enabled")
    log_err "UNVERIFIED: Skipping _Default Cloud Logging analytics check because 'logging.googleapis.com' is disabled; enable 'logging.googleapis.com' and re-run."
  else
    local analytics_raw
    local analytics_rc=0
    analytics_raw="$(run_gcloud "${use_attribution}" logging buckets describe _Default --location=global --project="${project_id}" --format="value(analyticsEnabled)" 2>/dev/null)" || analytics_rc=$?
    analytics_raw="$(printf '%s' "${analytics_raw}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
    if (( analytics_rc != 0 )); then
      analytics_enabled="unknown"
      unverified+=("observability_analytics_enabled")
      log_err "UNVERIFIED: Unable to inspect _Default Cloud Logging bucket (check caller IAM permissions, auth, logging.googleapis.com enablement, or connectivity)."
    elif [[ "${analytics_raw}" == "true" ]]; then
      analytics_enabled="true"
    else
      analytics_enabled="false"
      missing+=("observability_analytics_enabled")
      log_err "MISSING: _Default Cloud Logging Observability Analytics (Log Analytics) is disabled."
    fi
  fi

  local gsa_json="{}"
  if [[ -n "${gsa_email}" ]]; then
    log_err "NOTE: Checking direct unconditional project-level IAM bindings for '${gsa_email}'. Basic roles (roles/owner, roles/editor), custom roles, inherited org/folder/bucket bindings, or conditional bindings are not matched here."
    local iam_roles
    local iam_rc=0
    iam_roles="$(run_gcloud "${use_attribution}" projects get-iam-policy "${project_id}" \
      --flatten="bindings[].members" \
      --filter="bindings.members=\"serviceAccount:${gsa_email}\" AND NOT bindings.condition:*" \
      --format="value(bindings.role)" 2>/dev/null)" || iam_rc=$?

    local hc_state="false"
    if (( iam_rc != 0 )); then
      hc_state="unknown"
      unverified+=("iam:roles/hypercomputecluster.editor")
      log_err "UNVERIFIED: Unable to read project IAM policy (check caller IAM permissions, auth, or connectivity)."
    elif has_exact_line "${iam_roles}" "roles/hypercomputecluster.editor" \
      || has_exact_line "${iam_roles}" "roles/hypercomputecluster.admin"; then
      hc_state="true"
    else
      hc_state="false"
      missing+=("iam:roles/hypercomputecluster.editor")
      log_err "MISSING: GSA '${gsa_email}' lacks roles/hypercomputecluster.editor at project level."
    fi

    gsa_json="{\"roles/hypercomputecluster.editor\":$(json_bool_or_str "${hc_state}")"
    local role
    for role in "${REQUIRED_GSA_FIXED_ROLES[@]}"; do
      local role_state="false"
      if (( iam_rc != 0 )); then
        role_state="unknown"
        unverified+=("iam:${role}")
      elif has_exact_line "${iam_roles}" "${role}"; then
        role_state="true"
      else
        role_state="false"
        missing+=("iam:${role}")
        log_err "MISSING: GSA '${gsa_email}' lacks '${role}' at project level."
      fi
      gsa_json+=",\"$(json_escape "${role}")\":$(json_bool_or_str "${role_state}")"
    done
    gsa_json+="}"
  fi

  local status="READY"
  local exit_code=0
  if (( ${#missing[@]} > 0 )); then
    status="ACTION_REQUIRED"
    exit_code=2
  elif (( ${#unverified[@]} > 0 )); then
    status="INCOMPLETE_PERMISSIONS"
    exit_code=2
  fi

  local missing_json
  local unverified_json
  missing_json="$(json_string_array ${missing[@]+"${missing[@]}"})"
  unverified_json="$(json_string_array ${unverified[@]+"${unverified[@]}"})"

  printf '{"project_id":"%s","orchestrator":"%s","gsa":"%s","checks":{"gcloud_installed":%s,"gcloud_alpha_mldiagnostics_available":%s,"kubectl_installed":%s,"billing_enabled":%s,"required_apis":%s,"optional_apis":%s,"observability_analytics_enabled":%s,"gsa_iam_roles":%s},"missing":%s,"unverified":%s,"status":"%s"}\n' \
    "$(json_escape "${project_id}")" \
    "$(json_escape "${orchestrator}")" \
    "$(json_escape "${gsa_email}")" \
    "${gcloud_installed}" \
    "${gcloud_alpha_available}" \
    "$(json_bool_or_str "${kubectl_status}")" \
    "$(json_bool_or_str "${billing_enabled}")" \
    "${req_api_json}" \
    "${opt_api_json}" \
    "$(json_bool_or_str "${analytics_enabled}")" \
    "${gsa_json}" \
    "${missing_json}" \
    "${unverified_json}" \
    "${status}"

  exit "${exit_code}"
}

if [[ "${BASH_SOURCE[0]:-}" == "$0" ]]; then
  main "$@"
fi
