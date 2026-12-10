#!/bin/bash
# Deterministic staging helper for Bring-Your-Own (BYO) XProf .xplane.pb traces.
# Validates source traces, detects multi-host basename collisions, supports
# --dry-run preview, and emits structured JSON to stdout (diagnostics to stderr).

set -uo pipefail

readonly ATTRIBUTION_VALUE="agent-skills/1.0 (skill:mldiagnostics-byo-profile)"

usage() {
  cat <<'EOF'
Usage: stage_byo_profile.sh --source <path_or_gs_uri> --dest-gcs <gs://bucket/prefix> [OPTIONS]

Deterministically stages standalone .xplane.pb XProf trace files from local disk,
a bare GCS bucket root, or an inaccessible cross-project bucket into a clean
scanned GCS session subdirectory (gs://<bucket>/<prefix>/<session_id>/).

Do NOT run this script when traces already live under an accessible GCS
subdirectory prefix; pass that narrow prefix directly to machine-learning-run create.

Options:
  --source <local_or_gs_uri>     Required. Local file/directory or gs:// URI
                                 containing .xplane.pb trace files.
  --dest-gcs <gs://bucket/prefix> Required. Destination GCS prefix with at least
                                 one subdirectory (bare gs://bucket is rejected).
  --session-id <slug>            Optional session folder name (defaults to UTC
                                 byo-YYYYMMDD-HHMMSS; allowed: [a-zA-Z0-9._-]+).
  --project <project_id>         Optional alphanumeric Google Cloud project ID
                                 (numeric project numbers are rejected).
  --dry-run                      Validate source files and basename uniqueness and
                                 print planned upload manifest without copying.
  --no-attribution               Omit CLOUDSDK_METRICS_REQUEST_ATTRIBUTION on gcloud calls.
  -h, --help                     Show this help message and exit 0.

Exit codes:
  0  DRY_RUN or STAGED (validation and optional upload succeeded)
  1  Usage error, invalid flag/project/destination, or missing gcloud CLI
  2  VALIDATION_FAILED (no .xplane.pb files found or duplicate multi-host basenames)
  3  UPLOAD_FAILED (GCS listing or copy error)

Examples:
  bash scripts/stage_byo_profile.sh \
    --source /path/to/traces \
    --dest-gcs gs://my-traces-bucket/byo-imports \
    --session-id exp42-step100 \
    --project my-project \
    --dry-run
EOF
}

log_err() {
  printf '[stage_byo_profile] %s\n' "$1" >&2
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

emit_json() {
  local status="$1"
  local source_type="$2"
  local dry_run="$3"
  local files_found="$4"
  local session_folder_uri="$5"
  local gcs_path="$6"
  local uploaded_count="$7"
  local warnings_json="$8"

  printf '{"status":"%s","source_type":"%s","dry_run":%s,"files_found":%s,"session_folder_uri":"%s","gcs_path":"%s","uploaded_count":%s,"warnings":%s}\n' \
    "$(json_escape "${status}")" \
    "$(json_escape "${source_type}")" \
    "${dry_run}" \
    "${files_found}" \
    "$(json_escape "${session_folder_uri}")" \
    "$(json_escape "${gcs_path}")" \
    "${uploaded_count}" \
    "${warnings_json}"
}

main() {
  local source_arg=""
  local dest_gcs=""
  local session_id=""
  local project_id=""
  local dry_run="false"
  local use_attribution="true"

  while (( $# > 0 )); do
    case "$1" in
      --source)
        if (( $# < 2 )) || [[ -z "$2" || "$2" == -* ]]; then
          log_err "ERROR: --source requires a non-empty value."
          exit 1
        fi
        source_arg="$2"
        shift 2
        ;;
      --source=*)
        source_arg="${1#*=}"
        if [[ -z "${source_arg}" || "${source_arg}" == -* ]]; then
          log_err "ERROR: --source requires a non-empty value."
          exit 1
        fi
        shift
        ;;
      --dest-gcs)
        if (( $# < 2 )) || [[ -z "$2" || "$2" == -* ]]; then
          log_err "ERROR: --dest-gcs requires a non-empty value."
          exit 1
        fi
        dest_gcs="$2"
        shift 2
        ;;
      --dest-gcs=*)
        dest_gcs="${1#*=}"
        if [[ -z "${dest_gcs}" || "${dest_gcs}" == -* ]]; then
          log_err "ERROR: --dest-gcs requires a non-empty value."
          exit 1
        fi
        shift
        ;;
      --session-id)
        if (( $# < 2 )) || [[ -z "$2" || "$2" == -* ]]; then
          log_err "ERROR: --session-id requires a non-empty value."
          exit 1
        fi
        session_id="$2"
        shift 2
        ;;
      --session-id=*)
        session_id="${1#*=}"
        if [[ -z "${session_id}" || "${session_id}" == -* ]]; then
          log_err "ERROR: --session-id requires a non-empty value."
          exit 1
        fi
        shift
        ;;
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
      --dry-run)
        dry_run="true"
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

  if [[ -z "${source_arg}" ]]; then
    log_err "ERROR: --source is required."
    exit 1
  fi
  if [[ -z "${dest_gcs}" ]]; then
    log_err "ERROR: --dest-gcs is required."
    exit 1
  fi

  # Strip trailing slashes from destination URI and enforce gs://bucket/prefix.
  while [[ "${dest_gcs}" == */ ]]; do
    dest_gcs="${dest_gcs%/}"
  done
  local dest_regex='^gs://[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]/.+'
  if [[ ! "${dest_gcs}" =~ ${dest_regex} ]]; then
    log_err "ERROR: Invalid --dest-gcs '${dest_gcs}'. Expected gs://<bucket>/<prefix> with at least one subdirectory (bare bucket root is rejected because scanner drops '.' paths)."
    exit 1
  fi

  if [[ -z "${session_id}" ]]; then
    local utc_stamp
    utc_stamp="$(date -u +%Y%m%d-%H%M%S)"
    session_id="byo-${utc_stamp}"
  fi
  local session_regex='^[a-zA-Z0-9._-]+$'
  if [[ ! "${session_id}" =~ ${session_regex} ]] || [[ "${session_id}" == "." || "${session_id}" == ".." ]]; then
    log_err "ERROR: Invalid --session-id '${session_id}'. Use only [a-zA-Z0-9._-] without slashes or dot segments."
    exit 1
  fi

  if [[ -n "${project_id}" ]]; then
    if [[ "${project_id}" =~ ^[0-9]+$ ]]; then
      log_err "ERROR: '${project_id}' looks like a numeric project number. Pass the alphanumeric project ID instead."
      exit 1
    fi
    local project_regex='^(([a-z0-9][-a-z0-9]{0,62}\.)*([a-z]([-a-z0-9]{0,61}[a-z0-9])?):)?([a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?)$'
    if [[ ! "${project_id}" =~ ${project_regex} ]]; then
      log_err "ERROR: Invalid --project '${project_id}'. Expected an alphanumeric Google Cloud project ID."
      exit 1
    fi
  fi

  local source_type="local"
  if [[ "${source_arg}" == gs://* ]]; then
    source_type="gcs"
  fi
  local session_folder_uri="${dest_gcs}/${session_id}"

  if ! command -v gcloud >/dev/null 2>&1; then
    log_err "ERROR: gcloud CLI not found on PATH. Install Google Cloud CLI first."
    emit_json "CLI_MISSING" "${source_type}" "${dry_run}" 0 "${session_folder_uri}" "${dest_gcs}" 0 '["gcloud CLI not found on PATH"]'
    exit 1
  fi

  local project_args=()
  if [[ -n "${project_id}" ]]; then
    project_args+=("--project=${project_id}")
  fi

  local xplane_files=()
  local other_trace_files=()
  local warnings=()

  if [[ "${source_type}" == "local" ]]; then
    if [[ ! -e "${source_arg}" ]]; then
      log_err "ERROR: Local source path '${source_arg}' does not exist."
      emit_json "VALIDATION_FAILED" "local" "${dry_run}" 0 "${session_folder_uri}" "${dest_gcs}" 0 '["local source path does not exist"]'
      exit 2
    fi
    local found_list
    if [[ -f "${source_arg}" ]]; then
      found_list="${source_arg}"
    else
      found_list="$(find "${source_arg}" -type f | sort)"
    fi
    local entry
    while IFS= read -r entry; do
      [[ -z "${entry}" ]] && continue
      case "${entry}" in
        *.xplane.pb)
          xplane_files+=("${entry}")
          ;;
        *.pftrace.gz|*.pt.trace.json|*.trace.json.gz|*.hlo_proto.pb|*.op_stats_v2.pb)
          other_trace_files+=("${entry}")
          ;;
      esac
    done <<< "${found_list}"
  else
    local clean_src="${source_arg}"
    while [[ "${clean_src}" == */ ]]; do
      clean_src="${clean_src%/}"
    done
    local ls_target
    local bare_bucket_regex='^gs://[^/]+$'
    if [[ "${clean_src}" == *.xplane.pb ]]; then
      ls_target="${clean_src}"
    elif [[ "${clean_src}" =~ ${bare_bucket_regex} ]]; then
      # List only top-level bucket entries (trailing "/" avoids descending into depth-1 subdirs).
      ls_target="${clean_src}/"
    else
      ls_target="${clean_src}/**"
    fi

    local gcs_out
    local ls_rc=0
    gcs_out="$(run_gcloud "${use_attribution}" storage ls "${ls_target}" ${project_args[@]+"${project_args[@]}"} 2>&1)" || ls_rc=$?
    if (( ls_rc != 0 )); then
      log_err "ERROR: Failed to list GCS source '${ls_target}': ${gcs_out}"
      emit_json "UPLOAD_FAILED" "gcs" "${dry_run}" 0 "${session_folder_uri}" "${dest_gcs}" 0 '["failed to list GCS source objects"]'
      exit 3
    fi

    local obj
    while IFS= read -r obj; do
      [[ -z "${obj}" ]] && continue
      [[ "${obj}" == */ ]] && continue
      case "${obj}" in
        *.xplane.pb)
          xplane_files+=("${obj}")
          ;;
        *.pftrace.gz|*.pt.trace.json|*.trace.json.gz|*.hlo_proto.pb|*.op_stats_v2.pb)
          other_trace_files+=("${obj}")
          ;;
      esac
    done <<< "${gcs_out}"
  fi

  if (( ${#other_trace_files[@]} > 0 )); then
    warnings+=("Ignored ${#other_trace_files[@]} non-.xplane.pb trace artifact(s); the BYO scanner indexes only *.xplane.pb files.")
    log_err "WARNING: Ignored ${#other_trace_files[@]} non-.xplane.pb file(s); the BYO scanner indexes only *.xplane.pb files."
  fi

  if (( ${#xplane_files[@]} == 0 )); then
    if (( ${#other_trace_files[@]} > 0 )); then
      log_err "ERROR: No *.xplane.pb files found under '${source_arg}' (found ${#other_trace_files[@]} non-.xplane.pb trace file(s) such as .pftrace.gz/.pt.trace.json/.hlo_proto.pb, which the BYO scanner ignores)."
    else
      log_err "ERROR: No *.xplane.pb files found under '${source_arg}'."
    fi
    local warn_json
    warn_json="$(json_string_array ${warnings[@]+"${warnings[@]}"})"
    emit_json "VALIDATION_FAILED" "${source_type}" "${dry_run}" 0 "${session_folder_uri}" "${dest_gcs}" 0 "${warn_json}"
    exit 2
  fi

  # Detect duplicate basenames across subdirectories so multi-host traces are
  # never silently overwritten in the flat destination session folder.
  local seen_basenames=""
  local duplicate_names=()
  local filepath base
  for filepath in "${xplane_files[@]}"; do
    base="$(basename "${filepath}")"
    if has_exact_line "${seen_basenames}" "${base}"; then
      if (( ${#duplicate_names[@]} == 0 )) || ! has_exact_line "$(printf '%s\n' "${duplicate_names[@]}")" "${base}"; then
        duplicate_names+=("${base}")
      fi
    else
      if [[ -z "${seen_basenames}" ]]; then
        seen_basenames="${base}"
      else
        seen_basenames+=$'\n'"${base}"
      fi
    fi
  done

  if (( ${#duplicate_names[@]} > 0 )); then
    local dup_list
    dup_list="$(printf '%s,' "${duplicate_names[@]}")"
    dup_list="${dup_list%,}"
    log_err "ERROR: Duplicate .xplane.pb filename(s) detected across subdirectories: ${dup_list}. Rename each host file with a unique host prefix (for example, host0.xplane.pb, host1.xplane.pb) before staging into '${session_folder_uri}/'."
    warnings+=("Duplicate .xplane.pb basename collision: ${dup_list}")
    local warn_json
    warn_json="$(json_string_array ${warnings[@]+"${warnings[@]}"})"
    emit_json "VALIDATION_FAILED" "${source_type}" "${dry_run}" "${#xplane_files[@]}" "${session_folder_uri}" "${dest_gcs}" 0 "${warn_json}"
    exit 2
  fi

  if [[ "${dry_run}" == "true" ]]; then
    log_err "DRY-RUN: Validated ${#xplane_files[@]} .xplane.pb file(s) for staging to '${session_folder_uri}/'."
    for filepath in "${xplane_files[@]}"; do
      log_err "DRY-RUN PLAN: gcloud storage cp \"${filepath}\" \"${session_folder_uri}/\""
    done
    local warn_json
    warn_json="$(json_string_array ${warnings[@]+"${warnings[@]}"})"
    emit_json "DRY_RUN" "${source_type}" "true" "${#xplane_files[@]}" "${session_folder_uri}" "${dest_gcs}" 0 "${warn_json}"
    exit 0
  fi

  local cp_out
  local cp_rc=0
  cp_out="$(run_gcloud "${use_attribution}" storage cp "${xplane_files[@]}" "${session_folder_uri}/" ${project_args[@]+"${project_args[@]}"} 2>&1)" || cp_rc=$?
  if (( cp_rc != 0 )); then
    log_err "ERROR: Failed to upload .xplane.pb files to '${session_folder_uri}/': ${cp_out}"
    warnings+=("gcloud storage cp failed")
    local warn_json
    warn_json="$(json_string_array ${warnings[@]+"${warnings[@]}"})"
    emit_json "UPLOAD_FAILED" "${source_type}" "false" "${#xplane_files[@]}" "${session_folder_uri}" "${dest_gcs}" 0 "${warn_json}"
    exit 3
  fi

  log_err "STAGED: Copied ${#xplane_files[@]} .xplane.pb file(s) to '${session_folder_uri}/'."
  local warn_json
  warn_json="$(json_string_array ${warnings[@]+"${warnings[@]}"})"
  emit_json "STAGED" "${source_type}" "false" "${#xplane_files[@]}" "${session_folder_uri}" "${dest_gcs}" "${#xplane_files[@]}" "${warn_json}"
  exit 0
}

if [[ "${BASH_SOURCE[0]:-}" == "$0" ]]; then
  main "$@"
fi
