#!/bin/bash
# Installs the built .app on an iOS Simulator, cold-launches sample URLs
# (waiting for the DeepLinkVerification log entry before taking each
# screenshot) and/or launches with -FIRDebugEnabled (--conversion_tracking),
# and optionally runs scoped unit tests via xcodebuild test-without-building.
#
# Usage (from the iOS project root):
#   bash scripts/verify_on_simulator.sh [--conversion_tracking] "<artifact_dir>" \
#     "<device_udid>" "<bundle_id>" "<app_path>" \
#     [--scheme "<main_scheme>" --only-testing "<test_target>/<test_class>"] \
#     ["<launch_url_0>" "<launch_url_1>" ...]

set -u

usage() {
  cat <<'EOF'
Usage:
  bash verify_on_simulator.sh [--conversion_tracking] <artifact_dir> <device_udid> <bundle_id> <app_path> \
    [--scheme <main_scheme> --only-testing <test_target>/<test_class>] \
    [launch_url_0 launch_url_1 ...]

Installs the built .app on an iOS Simulator, cold-launches sample URLs with
screenshots and DeepLinkVerification logs (default) and/or launches with
-FIRDebugEnabled to inspect Firebase Analytics console logs (--conversion_tracking),
and optionally runs scoped unit tests via xcodebuild test-without-building.

Options:
  --conversion_tracking           Launch the app with -FIRDebugEnabled and query
                                  Firebase Core/Analytics Simulator logs (URLs optional).
  --scheme <name>                 Xcode scheme name used for unit test runs.
  --only-testing <target/class>   Scoped XCTest bundle/class (repeatable).
  -h, --help                      Show this help message and exit.
EOF
}

conversion_tracking=0
main_scheme=""
only_testing=()
positional=()

while (( $# > 0 )); do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --conversion_tracking|--conversion-tracking)
      conversion_tracking=1
      shift
      ;;
    --scheme)
      (( $# >= 2 )) || { echo "Error: --scheme requires a value" >&2; exit 1; }
      main_scheme="$2"
      shift 2
      ;;
    --only-testing)
      (( $# >= 2 )) || { echo "Error: --only-testing requires a value" >&2; exit 1; }
      only_testing+=("$2")
      shift 2
      ;;
    --)
      shift
      while (( $# > 0 )); do
        positional+=("$1")
        shift
      done
      ;;
    *)
      positional+=("$1")
      shift
      ;;
  esac
done

min_positional=5
if (( conversion_tracking == 1 )); then
  min_positional=4
fi

if (( ${#positional[@]} < min_positional )); then
  echo "Usage: $0 [--conversion_tracking] <artifact_dir> <device_udid> <bundle_id> <app_path> [--scheme <scheme> --only-testing <target/class>] [url_0 ...]" >&2
  exit 1
fi

readonly ARTIFACT_DIR="${positional[0]}"
readonly DEVICE_UDID="${positional[1]}"
readonly BUNDLE_ID="${positional[2]}"
readonly APP_PATH="${positional[3]}"
if (( ${#positional[@]} > 4 )); then
  urls=("${positional[@]:4}")
else
  urls=()
fi

mkdir -p "${ARTIFACT_DIR}"

# Ensure the simulator finishes booting before install/screenshot (works on Xcode <= 26 and 27+).
xcrun simctl bootstatus "${DEVICE_UDID}" -b || true

# Open the active Xcode's simulator GUI (DeviceHub.app on Xcode 27+, Simulator.app on <= 26)
# in the background without failing headless runs or launching a conflicting Xcode version.
dev_dir=$(xcode-select -p 2>/dev/null || true)
if [[ -n "${dev_dir}" ]]; then
  if [[ -d "${dev_dir}/../Applications/DeviceHub.app" ]]; then
    open -g "${dev_dir}/../Applications/DeviceHub.app" 2>/dev/null || true
  elif [[ -d "${dev_dir}/Applications/DeviceHub.app" ]]; then
    open -g "${dev_dir}/Applications/DeviceHub.app" 2>/dev/null || true
  elif [[ -d "${dev_dir}/Applications/Simulator.app" ]]; then
    open -g "${dev_dir}/Applications/Simulator.app" 2>/dev/null || true
  fi
fi

echo "=== INSTALL_APP ==="
xcrun simctl install "${DEVICE_UDID}" "${APP_PATH}" || exit 1

start_time=$(date -v-1S +"%Y-%m-%d %H:%M:%S" 2>/dev/null || date +"%Y-%m-%d %H:%M:%S")

if (( conversion_tracking == 1 )); then
  echo "=== FIREBASE_DEBUG_LAUNCH ==="
  xcrun simctl terminate "${DEVICE_UDID}" "${BUNDLE_ID}" 2>/dev/null || true
  xcrun simctl launch "${DEVICE_UDID}" "${BUNDLE_ID}" -FIRDebugEnabled
  sleep 2
fi

readonly LOG_WAIT_TIMEOUT_SECS=15
readonly UI_SETTLE_DELAY_SECS=1
readonly DEEPLINK_LOG_PREDICATE='category == "DeepLinkVerification" AND eventMessage CONTAINS[c] "Deep link destination reached"'

verify_single_url() {
  local idx="$1"
  local target_url="$2"
  local is_retry="$3"
  local url_start_time
  local log_reached=0
  local deadline
  local url_log

  xcrun simctl terminate "${DEVICE_UDID}" "${BUNDLE_ID}" 2>/dev/null || true
  sleep 1
  url_start_time=$(date +"%Y-%m-%d %H:%M:%S")
  if ! xcrun simctl openurl "${DEVICE_UDID}" "${target_url}"; then
    if (( is_retry == 1 )); then
      xcrun simctl io "${DEVICE_UDID}" screenshot "${ARTIFACT_DIR}/screenshot_${idx}.png"
      echo "LOG_STATUS[${idx}]=OPENURL_FAILED (url=${target_url}, retried=true)"
      echo "SCREENSHOT[${idx}]=${ARTIFACT_DIR}/screenshot_${idx}.png (url=${target_url})"
    else
      echo "LOG_STATUS[${idx}]=OPENURL_FAILED_QUEUED_RETRY (url=${target_url})"
    fi
    return 1
  fi

  deadline=$(( $(date +%s) + LOG_WAIT_TIMEOUT_SECS ))
  while (( $(date +%s) < deadline )); do
    url_log=$(xcrun simctl spawn "${DEVICE_UDID}" log show \
      --start "${url_start_time}" \
      --style compact \
      --predicate "${DEEPLINK_LOG_PREDICATE}" 2>/dev/null || true)
    if grep -qiE '^[0-9]{4}-[0-9]{2}-[0-9]{2}[[:space:]].*Deep link destination reached' <<< "${url_log}"; then
      log_reached=1
      break
    fi
    sleep 1
  done

  if (( log_reached == 1 )); then
    sleep "${UI_SETTLE_DELAY_SECS}"
    xcrun simctl io "${DEVICE_UDID}" screenshot "${ARTIFACT_DIR}/screenshot_${idx}.png"
    if (( is_retry == 1 )); then
      echo "LOG_STATUS[${idx}]=REACHED (url=${target_url}, retried=true)"
    else
      echo "LOG_STATUS[${idx}]=REACHED (url=${target_url})"
    fi
    echo "SCREENSHOT[${idx}]=${ARTIFACT_DIR}/screenshot_${idx}.png (url=${target_url})"
    return 0
  fi

  if (( is_retry == 1 )); then
    xcrun simctl io "${DEVICE_UDID}" screenshot "${ARTIFACT_DIR}/screenshot_${idx}.png"
    echo "LOG_STATUS[${idx}]=TIMEOUT_AFTER_${LOG_WAIT_TIMEOUT_SECS}S (url=${target_url}, retried=true)"
    echo "SCREENSHOT[${idx}]=${ARTIFACT_DIR}/screenshot_${idx}.png (url=${target_url})"
  else
    echo "LOG_STATUS[${idx}]=TIMEOUT_AFTER_${LOG_WAIT_TIMEOUT_SECS}S_QUEUED_RETRY (url=${target_url})"
  fi
  return 1
}

if (( ${#urls[@]} > 0 )); then
  echo "=== LAUNCH_URLS ==="
  failed_url_indices=()
  for i in "${!urls[@]}"; do
    if ! verify_single_url "${i}" "${urls[$i]}" 0; then
      failed_url_indices+=("${i}")
    fi
  done

  if (( ${#failed_url_indices[@]} > 0 )); then
    echo "=== RETRY_TIMED_OUT_URLS ==="
    for i in "${failed_url_indices[@]}"; do
      verify_single_url "${i}" "${urls[$i]}" 1 || true
    done
  fi

  echo "=== VERIFICATION_LOGS ==="
  xcrun simctl spawn "${DEVICE_UDID}" log show \
    --start "${start_time}" \
    --style compact \
    --predicate "${DEEPLINK_LOG_PREDICATE}"
fi

if (( conversion_tracking == 1 )); then
  echo "=== FIREBASE_DEBUG_LOGS ==="
  xcrun simctl spawn "${DEVICE_UDID}" log show \
    --start "${start_time}" \
    --style compact \
    --predicate 'eventMessage CONTAINS[c] "Firebase/" OR eventMessage CONTAINS[c] "I-COR" OR eventMessage CONTAINS[c] "I-ACS"' \
    | tail -n 40
fi

if (( ${#only_testing[@]} > 0 )); then
  echo "=== XCTEST ==="
  workspace=""
  for ws in *.xcworkspace; do
    [[ -d "${ws}" ]] && { workspace="${ws}"; break; }
  done
  project=""
  for proj in *.xcodeproj; do
    [[ -d "${proj}" ]] && { project="${proj}"; break; }
  done
  container=()
  if [[ -n "${workspace}" ]]; then
    container=(-workspace "${workspace}")
  elif [[ -n "${project}" ]]; then
    container=(-project "${project}")
  fi
  if [[ -z "${main_scheme}" ]]; then
    schemes=$(find . -maxdepth 5 -path "*/xcshareddata/xcschemes/*.xcscheme" -not -path './Pods/*' 2>/dev/null | sed 's|.*/||; s|\.xcscheme$||')
    if [[ -n "${project}" ]]; then
      main_scheme=$(echo "${schemes}" | grep -Fx "${project%.xcodeproj}" | head -n 1)
    fi
    if [[ -z "${main_scheme}" ]]; then
      main_scheme=$(echo "${schemes}" | grep -Eiv 'test|widget|extension|sticker|watch|notification|intent|framework' | head -n 1)
    fi
  fi
  test_flags=()
  for target in "${only_testing[@]}"; do
    test_flags+=("-only-testing:${target}")
  done
  xcodebuild test-without-building "${container[@]+"${container[@]}"}" \
    -scheme "${main_scheme}" \
    -destination "platform=iOS Simulator,id=${DEVICE_UDID}" \
    "${test_flags[@]}" > "${ARTIFACT_DIR}/xctest.log" 2>&1
  test_exit=$?
  echo "TEST_EXIT=${test_exit}"
  grep -E "Test Case|error:|failed|Executed|TEST (SUCCEEDED|FAILED)" "${ARTIFACT_DIR}/xctest.log" || true
  exit "${test_exit}"
fi
