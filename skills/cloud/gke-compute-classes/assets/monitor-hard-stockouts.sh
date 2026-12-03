#!/usr/bin/env bash
# ==============================================================================
# monitor-hard-stockouts.sh
# Hard stockout detection and alerting tool for GKE ComputeClasses.
# Triangulates:
#   1. ComputeClassStatus (all priorities in ProvisioningSuspended / RuleMisconfigured,
#      tracked separately from partial/zonal ProvisioningConstrained)
#      OR Pre-Rollout Live Inference (spec.priorities + Pending Pods + 0 scaled nodes)
#   2. Cluster Autoscaler Visibility Logs (noDecisionStatus.noScaleUp with unhandledPodGroups)
#   3. Kubernetes Pod Warning Events (Warning FailedScaleUp / NotTriggerScaleUp)
#
# Usage:
#   monitor-hard-stockouts.sh --ccc <name> [--context <ctx>] [--project <id>] [--cluster <name>]
#   monitor-hard-stockouts.sh --mock <dir> [--ccc <name>]
# ==============================================================================

set -euo pipefail

CCC_NAME=""
KUBE_CONTEXT=""
PROJECT_ID=""
CLUSTER_NAME=""
LOCATION=""
MOCK_DIR=""
OUTPUT_JSON=false

K8S_LABEL_RE='^[a-z0-9]([a-z0-9-]*[a-z0-9])?$'
K8S_SUBDOMAIN_RE='^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$'

usage() {
  local exit_code="${1:-1}"
  if [[ "$exit_code" -ne 0 ]]; then
    exec >&2
  fi
  cat <<EOF
Usage: $(basename "$0") [--ccc <name> | <name>] [OPTIONS]

Options:
  --ccc <name>         Name of ComputeClass to evaluate
  --context <ctx>      Kubernetes kubeconfig context to use (optional)
  --mock <dir>         Path to mock directory containing computeclass.json, visibility-logs.json, pod-events.json
  --project <id>       Google Cloud Project ID (optional; required for live CA visibility log query)
  --cluster <name>     GKE Cluster Name (optional; required for live CA visibility log query)
  --location <loc>     GKE Cluster Location (region or zone; optional Cloud Logging filter)
  --json               Output structured JSON report
  -h, --help           Show this help message
EOF
  exit "$exit_code"
}

require_arg() {
  if [[ $# -lt 2 || -z "${2:-}" ]]; then
    echo "Error: Option '$1' requires a non-empty value." >&2
    usage 1
  fi
}

validate_identifier() {
  local label="$1"
  local value="$2"
  local pattern="$3"
  if [[ -n "$value" && ! "$value" =~ $pattern ]]; then
    echo "Error: Invalid ${label} '${value}'. Must match ${pattern}." >&2
    exit 1
  fi
}

POSITIONAL_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ccc) require_arg "$@"; CCC_NAME="$2"; shift 2 ;;
    --context) require_arg "$@"; KUBE_CONTEXT="$2"; shift 2 ;;
    --mock) require_arg "$@"; MOCK_DIR="$2"; shift 2 ;;
    --project) require_arg "$@"; PROJECT_ID="$2"; shift 2 ;;
    --cluster) require_arg "$@"; CLUSTER_NAME="$2"; shift 2 ;;
    --location) require_arg "$@"; LOCATION="$2"; shift 2 ;;
    --json) OUTPUT_JSON=true; shift ;;
    -h|--help) usage 0 ;;
    --) shift; POSITIONAL_ARGS+=("$@"); break ;;
    -*) echo "Unknown option: $1" >&2; usage 1 ;;
    *) POSITIONAL_ARGS+=("$1"); shift ;;
  esac
done

if [[ ${#POSITIONAL_ARGS[@]} -gt 0 ]]; then
  if [[ -z "$CCC_NAME" ]]; then
    CCC_NAME="${POSITIONAL_ARGS[0]}"
  else
    echo "Error: Unexpected positional argument '${POSITIONAL_ARGS[0]}' (ComputeClass already specified via --ccc)." >&2
    usage 1
  fi
fi
if [[ ${#POSITIONAL_ARGS[@]} -gt 1 ]]; then
  echo "Error: Too many positional arguments." >&2
  usage 1
fi

validate_identifier "ComputeClass name" "$CCC_NAME" "$K8S_SUBDOMAIN_RE"
validate_identifier "cluster name" "$CLUSTER_NAME" "$K8S_LABEL_RE"
validate_identifier "location" "$LOCATION" "$K8S_LABEL_RE"

if ! command -v jq &>/dev/null; then
  echo "Error: 'jq' is required but not installed." >&2
  exit 1
fi

KUBECTL_CMD=(kubectl)
if [[ -n "$KUBE_CONTEXT" ]]; then
  KUBECTL_CMD+=(--context "$KUBE_CONTEXT")
fi

# Load ComputeClass data
if [[ -n "$MOCK_DIR" ]]; then
  if [[ ! -f "$MOCK_DIR/computeclass.json" ]]; then
    echo "Error: Mock file $MOCK_DIR/computeclass.json not found." >&2
    exit 1
  fi
  CCC_DATA=$(cat "$MOCK_DIR/computeclass.json")
  if [[ -z "$CCC_NAME" ]]; then
    CCC_NAME=$(echo "$CCC_DATA" | jq -r '.metadata.name // "unknown-ccc"')
  fi
else
  if [[ -z "$CCC_NAME" ]]; then
    echo "Error: --ccc is required in live mode." >&2
    exit 1
  fi
  if ! command -v kubectl &>/dev/null; then
    echo "Error: 'kubectl' is required in live mode." >&2
    exit 1
  fi
  CCC_DATA=$("${KUBECTL_CMD[@]}" get computeclass "$CCC_NAME" -o json)
fi

WHEN_UNSATISFIABLE=$(echo "$CCC_DATA" | jq -r '.spec.whenUnsatisfiable // "DoNotScaleUp"')
PRIORITY_STATUSES=$(echo "$CCC_DATA" | jq -c '.status.priorityStatuses // []')
SPEC_PRIORITIES=$(echo "$CCC_DATA" | jq -c '.spec.priorities // []')
SPEC_PRIORITIES_COUNT=$(echo "$SPEC_PRIORITIES" | jq 'length')
STATUS_MODE="CRD status.priorityStatuses"

# Load CA Visibility Logs
VIS_LOGS="[]"
if [[ -n "$MOCK_DIR" ]]; then
  if [[ -f "$MOCK_DIR/visibility-logs.json" ]]; then
    VIS_LOGS=$(cat "$MOCK_DIR/visibility-logs.json")
  fi
else
  if [[ -n "$PROJECT_ID" && -n "$CLUSTER_NAME" ]]; then
    if ! command -v gcloud &>/dev/null; then
      echo "Error: 'gcloud' is required for live CA visibility log query." >&2
      exit 1
    fi
    LOCATION_FILTER=""
    if [[ -n "$LOCATION" ]]; then
      LOCATION_FILTER=" AND resource.labels.location=\"$LOCATION\""
    fi
    FILTER="log_id(\"container.googleapis.com/cluster-autoscaler-visibility\") AND resource.labels.cluster_name=\"$CLUSTER_NAME\"${LOCATION_FILTER} AND jsonPayload.noDecisionStatus.noScaleUp:*"
    RAW_VIS=$(gcloud logging read "$FILTER" --project="$PROJECT_ID" --format=json --limit=10 2>/dev/null || true)
    if [[ -n "$RAW_VIS" ]]; then
      VIS_LOGS="$RAW_VIS"
    fi
  fi
fi

# In live mode, identify pods belonging to this ComputeClass by namespace/name
CCC_POD_KEYS_JSON="[]"
if [[ -z "$MOCK_DIR" ]] && command -v kubectl &>/dev/null; then
  CCC_POD_KEYS_JSON=$("${KUBECTL_CMD[@]}" get pods --all-namespaces -o json 2>/dev/null | jq -c --arg ccc "$CCC_NAME" '
    [ .items[]? |
      select((.spec.nodeSelector["cloud.google.com/compute-class"] // "") == $ccc) |
      ((.metadata.namespace // "default") + "/" + .metadata.name)
    ] | unique
  ' || echo "[]")
fi

# Extract unhandled pod groups from noScaleUp (in live mode, return [] when no pods match $CCC_NAME)
UNHANDLED_POD_GROUPS=$(echo "$VIS_LOGS" | jq -c --argjson cccPods "$CCC_POD_KEYS_JSON" --arg isMock "$MOCK_DIR" '
  if type == "array" then . else [.] end |
  map(.jsonPayload.noDecisionStatus.noScaleUp.unhandledPodGroups // []) |
  flatten |
  unique_by((.podGroup.samplePod.namespace // "default") + "/" + (.podGroup.samplePod.name // "")) |
  if $isMock != "" then .
  elif ($cccPods | length) == 0 then []
  else map(select((((.podGroup.samplePod.namespace // "default") + "/" + (.podGroup.samplePod.name // "")) as $pkey | ($cccPods | index($pkey)) != null)))
  end
')

UNHANDLED_POD_COUNT=$(echo "$UNHANDLED_POD_GROUPS" | jq '
  [ .[]?.podGroup.totalPodCount // 0 ] | add // 0
')

NO_SCALEUP_REASON=$(echo "$VIS_LOGS" | jq -r --argjson cccPods "$CCC_POD_KEYS_JSON" --arg isMock "$MOCK_DIR" '
  if type == "array" then . else [.] end |
  if $isMock != "" then
    map(
      .jsonPayload.noDecisionStatus.noScaleUp.reason.messageId //
      (.jsonPayload.noDecisionStatus.noScaleUp.unhandledPodGroups[0]?.rejectedMigs[0]?.reason.messageId) //
      (.jsonPayload.noDecisionStatus.noScaleUp.unhandledPodGroups[0]?.napFailureReasons[0]?.messageId) //
      empty
    )
  elif ($cccPods | length) == 0 then
    []
  else
    map(
      (.jsonPayload.noDecisionStatus.noScaleUp // null) as $nsu |
      if $nsu == null then empty
      else
        [ ($nsu.unhandledPodGroups // [])[] |
          select((((.podGroup.samplePod.namespace // "default") + "/" + (.podGroup.samplePod.name // "")) as $pkey | ($cccPods | index($pkey)) != null))
        ] as $matchedGroups |
        if ($matchedGroups | length) > 0 then
          ($matchedGroups[0].rejectedMigs[0]?.reason.messageId //
           $matchedGroups[0].napFailureReasons[0]?.messageId //
           $nsu.reason.messageId //
           empty)
        else
          empty
        end
      end
    )
  end |
  map(select(. != "")) |
  first // "N/A"
')

# Load Pod Events (scoped to Pod kind and namespace/name in live mode)
POD_EVENTS="[]"
if [[ -n "$MOCK_DIR" ]]; then
  if [[ -f "$MOCK_DIR/pod-events.json" ]]; then
    POD_EVENTS=$(cat "$MOCK_DIR/pod-events.json" | jq -c '.items // []')
  fi
else
  if command -v kubectl &>/dev/null && [[ $(echo "$CCC_POD_KEYS_JSON" | jq 'length') -gt 0 ]]; then
    POD_EVENTS=$("${KUBECTL_CMD[@]}" get events --all-namespaces -o json 2>/dev/null | jq -c --argjson cccPods "$CCC_POD_KEYS_JSON" '
      [ .items[]? |
        select(.involvedObject.kind == "Pod") |
        select(.reason == "FailedScaleUp" or .reason == "NotTriggerScaleUp") |
        select((((.involvedObject.namespace // "default") + "/" + (.involvedObject.name // "")) as $pkey | ($cccPods | index($pkey)) != null))
      ]
    ' || echo "[]")
  fi
fi

FAILED_SCALEUP_EVENTS=$(echo "$POD_EVENTS" | jq -c '
  [ .[]? |
    select(.reason == "FailedScaleUp" or .reason == "NotTriggerScaleUp") |
    {
      pod: .involvedObject.name,
      namespace: (.involvedObject.namespace // "default"),
      reason: .reason,
      message: (.message // ""),
      count: (.count // 1),
      lastTimestamp: (.lastTimestamp // .eventTime // "recent")
    }
  ]
')

FAILED_SCALEUP_COUNT=$(echo "$FAILED_SCALEUP_EVENTS" | jq 'length')

CONSTRAINED_RULES="[]"
CONSTRAINED_COUNT=0

# Evaluate priorities (CRD status vs Pre-Rollout Live Inference)
if [[ $(echo "$PRIORITY_STATUSES" | jq 'length') -gt 0 ]]; then
  # Exclude synthetic ScaleUpAnyway and implicit len(spec.priorities) entries from declared priorities
  DECLARED_STATUSES=$(echo "$PRIORITY_STATUSES" | jq -c --argjson specCount "$SPEC_PRIORITIES_COUNT" '
    [ .[] |
      select(.identifier != "ScaleUpAnyway") |
      (.identifier | tonumber? // null) as $idNum |
      select($specCount == 0 or $idNum == null or $idNum < $specCount)
    ]
  ')
  TOTAL_PRIORITIES=$(echo "$DECLARED_STATUSES" | jq 'length')

  SUSPENDED_RULES=$(echo "$DECLARED_STATUSES" | jq -c '
    def parse_iso($s):
      if ($s | type) == "string" and $s != "" then
        ($s | sub("\\.[0-9]+Z$"; "Z") | try fromdateiso8601 catch null)
      else null end;
    now as $now |
    [ .[] |
      select(any(.conditions[]?; .type == "ProvisioningSuspended" and .status == "True")) |
      ([.conditions[]? | select(.type == "ProvisioningSuspended" and .status == "True")] | first) as $cond |
      ($cond.lastTransitionTime // null) as $startedAt |
      parse_iso($startedAt) as $startEpoch |
      ([$cond.message // "" | capture("until (?<until>[^.]+)").until] | first // null) as $untilRaw |
      ([$cond.message // "" | capture("until (?<u_ts>[0-9-]+ [0-9:]+) UTC").u_ts + "Z" | sub(" "; "T") | try fromdateiso8601 catch null] | first // null) as $untilEpoch |
      {
        identifier: .identifier,
        conditionType: ($cond.type // "ProvisioningSuspended"),
        reason: ($cond.reason // "Unknown"),
        message: ($cond.message // ""),
        startedAt: $startedAt,
        until: $untilRaw,
        timerMode: (if $untilEpoch != null then "fixed_until" elif ($cond.reason // "") == "CapacityConstrained" then "dynamic_poll" else "unknown" end),
        appliedSeconds: (if ($untilEpoch != null and $startEpoch != null) then (($untilEpoch - $startEpoch) | floor) else null end),
        remainingSeconds: (if $untilEpoch != null then (($untilEpoch - $now) | if . < 0 then 0 else (. | floor) end) else null end)
      }
    ]
  ')

  CONSTRAINED_RULES=$(echo "$DECLARED_STATUSES" | jq -c '
    def parse_iso($s):
      if ($s | type) == "string" and $s != "" then
        ($s | sub("\\.[0-9]+Z$"; "Z") | try fromdateiso8601 catch null)
      else null end;
    now as $now |
    [ .[] |
      select(
        (any(.conditions[]?; .type == "ProvisioningSuspended" and .status == "True") | not) and
        any(.conditions[]?; .type == "ProvisioningConstrained" and .status == "True")
      ) |
      ([.conditions[]? | select(.type == "ProvisioningConstrained" and .status == "True")] | first) as $cond |
      ($cond.lastTransitionTime // null) as $startedAt |
      parse_iso($startedAt) as $startEpoch |
      ([$cond.message // "" | capture("until (?<until>[^.]+)").until] | first // null) as $untilRaw |
      ([$cond.message // "" | capture("until (?<u_ts>[0-9-]+ [0-9:]+) UTC").u_ts + "Z" | sub(" "; "T") | try fromdateiso8601 catch null] | first // null) as $untilEpoch |
      {
        identifier: .identifier,
        conditionType: ($cond.type // "ProvisioningConstrained"),
        reason: ($cond.reason // "Unknown"),
        message: ($cond.message // ""),
        startedAt: $startedAt,
        until: $untilRaw,
        timerMode: (if $untilEpoch != null then "fixed_until" elif ($cond.reason // "") == "CapacityConstrained" then "dynamic_poll" else "unknown" end),
        appliedSeconds: (if ($untilEpoch != null and $startEpoch != null) then (($untilEpoch - $startEpoch) | floor) else null end),
        remainingSeconds: (if $untilEpoch != null then (($untilEpoch - $now) | if . < 0 then 0 else (. | floor) end) else null end)
      }
    ]
  ')

  MISCONFIGURED_RULES=$(echo "$DECLARED_STATUSES" | jq -c '
    [ .[] |
      select(any(.conditions[]?; .type == "RuleMisconfigured" and .status == "True")) |
      {
        identifier: .identifier,
        reason: ([.conditions[]? | select(.type == "RuleMisconfigured" and .status == "True") | .reason] | first // "Unknown"),
        message: ([.conditions[]? | select(.type == "RuleMisconfigured" and .status == "True") | .message] | first // "")
      }
    ]
  ')

  # ProvisioningConstrained still has healthy zones/shapes available, so only ProvisioningSuspended
  # and RuleMisconfigured remove a priority from active availability.
  ACTIVE_RULES=$(echo "$DECLARED_STATUSES" | jq -c '
    [ .[] |
      select(
        (any(.conditions[]?; .type == "ProvisioningSuspended" and .status == "True") | not) and
        (any(.conditions[]?; .type == "RuleMisconfigured" and .status == "True") | not)
      )
    ]
  ')

  SUSPENDED_COUNT=$(echo "$SUSPENDED_RULES" | jq 'length')
  CONSTRAINED_COUNT=$(echo "$CONSTRAINED_RULES" | jq 'length')
  MISCONFIGURED_COUNT=$(echo "$MISCONFIGURED_RULES" | jq 'length')
  ACTIVE_COUNT=$(echo "$ACTIVE_RULES" | jq 'length')

  EARLIEST_UNTIL=$(echo "$SUSPENDED_RULES" | jq -r '
    . as $rules |
    ([ $rules[] | select(.until != null) | .until ] | sort | first) //
    (if any($rules[]; .timerMode == "dynamic_poll") then "Dynamic poll (every 10-20s; no fixed timer)" else "N/A" end)
  ')
else
  # Pre-Rollout Live Inference Mode
  STATUS_MODE="Pre-Rollout Live Inference (spec.priorities + CA Visibility + Pod Warning Events)"
  TOTAL_PRIORITIES="$SPEC_PRIORITIES_COUNT"
  # Check if there are pending pods targeting this ComputeClass
  PENDING_CCC_PODS=0
  SCALED_CCC_NODES=0
  if [[ -z "$MOCK_DIR" ]] && command -v kubectl &>/dev/null; then
    PENDING_CCC_PODS=$("${KUBECTL_CMD[@]}" get pods --all-namespaces -o json 2>/dev/null | jq --arg ccc "$CCC_NAME" '
      [ .items[]? | select(
          .status.phase == "Pending" and
          ((.spec.nodeSelector["cloud.google.com/compute-class"] // "") == $ccc)
        )
      ] | length
    ' || echo 0)
    SCALED_CCC_NODES=$("${KUBECTL_CMD[@]}" get nodes -l "cloud.google.com/compute-class=$CCC_NAME" -o json 2>/dev/null | jq '.items | length' || echo 0)
  fi

  if [[ "$UNHANDLED_POD_COUNT" -eq 0 && "$PENDING_CCC_PODS" -gt 0 ]]; then
    UNHANDLED_POD_COUNT=$PENDING_CCC_PODS
  fi

  if [[ "$PENDING_CCC_PODS" -gt 0 && "$SCALED_CCC_NODES" -eq 0 && ( "$FAILED_SCALEUP_COUNT" -gt 0 || "$UNHANDLED_POD_COUNT" -gt 0 ) ]]; then
    SUSPENDED_COUNT=$TOTAL_PRIORITIES
    MISCONFIGURED_COUNT=0
    ACTIVE_COUNT=0
    EARLIEST_UNTIL="Active CA Cooldown (Live Event Inference)"
    SAMPLE_EVENT_MSG=$(echo "$FAILED_SCALEUP_EVENTS" | jq -r '.[0].message // "All declared ComputeClass priorities failed scale-up evaluation"')
    SUSPENDED_RULES=$(echo "$SPEC_PRIORITIES" | jq -c --arg msg "$SAMPLE_EVENT_MSG" '
      to_entries | map({
        identifier: (.key | tostring),
        conditionType: "ProvisioningSuspended",
        reason: (if (.value.reservations // .value.reservationAffinity) then "ReservationCapacityExhausted" else "UnsatisfiablePriorityRule" end),
        message: ("Spec rule " + (.value | tostring) + " failed scale-up. Latest CA Event: " + $msg),
        until: "Active CA Cooldown"
      })
    ')
    MISCONFIGURED_RULES="[]"
  else
    SUSPENDED_COUNT=0
    MISCONFIGURED_COUNT=0
    ACTIVE_COUNT=$TOTAL_PRIORITIES
    EARLIEST_UNTIL="N/A"
    SUSPENDED_RULES="[]"
    MISCONFIGURED_RULES="[]"
  fi
fi

# Check hard stockout condition:
IS_HARD_STOCKOUT=false
if [[ "$TOTAL_PRIORITIES" -gt 0 && "$ACTIVE_COUNT" -eq 0 ]]; then
  IS_HARD_STOCKOUT=true
elif [[ "$WHEN_UNSATISFIABLE" == "DoNotScaleUp" && "$UNHANDLED_POD_COUNT" -gt 0 && "$FAILED_SCALEUP_COUNT" -gt 0 ]]; then
  IS_HARD_STOCKOUT=true
fi

if [[ "$OUTPUT_JSON" == true ]]; then
  jq -n \
    --arg ccc "$CCC_NAME" \
    --arg statusMode "$STATUS_MODE" \
    --arg whenUnsat "$WHEN_UNSATISFIABLE" \
    --argjson totalPriorities "$TOTAL_PRIORITIES" \
    --argjson suspendedCount "$SUSPENDED_COUNT" \
    --argjson constrainedCount "$CONSTRAINED_COUNT" \
    --argjson misconfiguredCount "$MISCONFIGURED_COUNT" \
    --argjson activeCount "$ACTIVE_COUNT" \
    --arg earliestUntil "$EARLIEST_UNTIL" \
    --arg isHardStockout "$IS_HARD_STOCKOUT" \
    --arg noScaleupReason "$NO_SCALEUP_REASON" \
    --argjson unhandledPods "$UNHANDLED_POD_COUNT" \
    --argjson unhandledPodGroups "$UNHANDLED_POD_GROUPS" \
    --argjson suspendedRules "$SUSPENDED_RULES" \
    --argjson constrainedRules "$CONSTRAINED_RULES" \
    --argjson failedScaleupEvents "$FAILED_SCALEUP_EVENTS" \
    '{
      computeClass: $ccc,
      statusEvaluationMode: $statusMode,
      whenUnsatisfiable: $whenUnsat,
      evaluation: {
        isHardStockout: ($isHardStockout == "true"),
        severity: (if $isHardStockout == "true" then "CRITICAL" elif $constrainedCount > 0 then "WARNING" else "OK" end),
        totalPriorities: $totalPriorities,
        activePriorities: $activeCount,
        suspendedPriorities: $suspendedCount,
        constrainedPriorities: $constrainedCount,
        misconfiguredPriorities: $misconfiguredCount,
        earliestBackoffExpiration: $earliestUntil
      },
      workloadImpact: {
        totalUnhandledPods: $unhandledPods,
        caVisibilityReason: $noScaleupReason,
        unhandledPodGroups: $unhandledPodGroups,
        failedScaleUpEventCount: ($failedScaleupEvents | length),
        failedScaleUpEvents: $failedScaleupEvents
      },
      priorityDetails: {
        suspendedRules: $suspendedRules,
        constrainedRules: $constrainedRules
      }
    }'
  exit 0
fi

# Human-readable CLI report
cat <<EOF
================================================================================
GKE ComputeClass Hard Stockout Monitoring & Alert Report
================================================================================

[1] Target ComputeClass Overview:
    ComputeClass:               $CCC_NAME
    Evaluation Mode:            $STATUS_MODE
    whenUnsatisfiable:          $WHEN_UNSATISFIABLE
    Total Priority Rules:       $TOTAL_PRIORITIES
    Active Provisioning Rules:  $ACTIVE_COUNT
    Suspended Rules (Full):     $SUSPENDED_COUNT
    Constrained Rules (Zonal):  $CONSTRAINED_COUNT
    Misconfigured Rules:        $MISCONFIGURED_COUNT

[2] Stockout Status & Severity Assessment:
EOF

if [[ "$IS_HARD_STOCKOUT" == true ]]; then
  cat <<EOF
    STATUS:                     CRITICAL - HARD STOCKOUT ACTIVE
    Impact:                     All declared priorities ($TOTAL_PRIORITIES/$TOTAL_PRIORITIES) are unable to scale up.
                                Workloads targeting '$CCC_NAME' are unschedulable ($WHEN_UNSATISFIABLE).
    Earliest Backoff Expiry:    $EARLIEST_UNTIL
EOF
elif [[ "$CONSTRAINED_COUNT" -gt 0 ]]; then
  cat <<EOF
    STATUS:                     WARNING - PARTIAL / ZONAL CONSTRAINT
    Impact:                     $ACTIVE_COUNT priority rule(s) remain active ($CONSTRAINED_COUNT partially constrained in specific zones).
EOF
else
  cat <<EOF
    STATUS:                     HEALTHY
    Impact:                     $ACTIVE_COUNT priority rules are active and available for scale-up.
EOF
fi

cat <<EOF

[3] Priority Status Breakdown:
EOF

if [[ "$SUSPENDED_COUNT" -gt 0 ]]; then
  echo "    Suspended / Unsatisfiable Priority Rules ($SUSPENDED_COUNT):"
  echo "$SUSPENDED_RULES" | jq -r '
    .[] |
    (if .until != null then .until
     elif .timerMode == "dynamic_poll" then "No fixed timer (re-polled every 10-20s)"
     else "N/A" end) as $until |
    (if .appliedSeconds != null and .remainingSeconds != null then
       "\n        Backoff Timer: applied=\((.appliedSeconds / 60) | floor)m (\(.appliedSeconds)s), remaining=\((.remainingSeconds / 60) | floor)m\(.remainingSeconds % 60)s"
     elif .timerMode == "dynamic_poll" then
       "\n        Backoff Timer: dynamic capacity poll (10-20s refresh; no fixed local timer)"
     else "" end) as $timing |
    "      • Priority [identifier: \"\(.identifier)\"]\n" +
    "        Reason:        \(.reason)\n" +
    "        Started At:    \(.startedAt // "N/A")\n" +
    "        Backoff Until: \($until)" + $timing + "\n" +
    "        Detail:        \(.message)"
  '
fi

if [[ "$CONSTRAINED_COUNT" -gt 0 ]]; then
  echo "    Partially Constrained (Zonal) Priority Rules ($CONSTRAINED_COUNT):"
  echo "$CONSTRAINED_RULES" | jq -r '
    .[] |
    (if .until != null then .until
     elif .timerMode == "dynamic_poll" then "No fixed timer (re-polled every 10-20s)"
     else "N/A" end) as $until |
    (if .appliedSeconds != null and .remainingSeconds != null then
       "\n        Backoff Timer: applied=\((.appliedSeconds / 60) | floor)m (\(.appliedSeconds)s), remaining=\((.remainingSeconds / 60) | floor)m\(.remainingSeconds % 60)s"
     elif .timerMode == "dynamic_poll" then
       "\n        Backoff Timer: dynamic capacity poll (10-20s refresh; no fixed local timer)"
     else "" end) as $timing |
    "      • Priority [identifier: \"\(.identifier)\"] (Partial/Zonal)\n" +
    "        Reason:        \(.reason)\n" +
    "        Started At:    \(.startedAt // "N/A")\n" +
    "        Backoff Until: \($until)" + $timing + "\n" +
    "        Detail:        \(.message)"
  '
fi

if [[ "$MISCONFIGURED_COUNT" -gt 0 ]]; then
  echo "    Misconfigured Priority Rules ($MISCONFIGURED_COUNT):"
  echo "$MISCONFIGURED_RULES" | jq -r '
    .[] |
    "      • Priority [identifier: \"\(.identifier)\"]\n" +
    "        Reason: \(.reason)\n" +
    "        Detail: \(.message)"
  '
fi

cat <<EOF

[4] Cluster Autoscaler Visibility & Workload Impact:
    No Scale-Up Reason:         $NO_SCALEUP_REASON
    Total Unsatisfied Pods:     $UNHANDLED_POD_COUNT
    Unhandled Pod Groups:       $(echo "$UNHANDLED_POD_GROUPS" | jq 'length')
EOF

if [[ "$UNHANDLED_POD_COUNT" -gt 0 && $(echo "$UNHANDLED_POD_GROUPS" | jq 'length') -gt 0 ]]; then
  echo "    Pod Groups Waiting on Capacity:"
  echo "$UNHANDLED_POD_GROUPS" | jq -r '
    .[]? | "      • " + (.podGroup.samplePod.namespace // "default") + "/" + (.podGroup.samplePod.name // "unknown") + " (" + ((.podGroup.totalPodCount // 1) | tostring) + " pods)"
  '
fi

cat <<EOF

[5] Kubernetes Pod Warning Events (FailedScaleUp / NotTriggerScaleUp):
    Total Warning Events:       $FAILED_SCALEUP_COUNT
EOF

if [[ "$FAILED_SCALEUP_COUNT" -gt 0 ]]; then
  echo "$FAILED_SCALEUP_EVENTS" | jq -r '
    .[]? | "      • Pod: " + .namespace + "/" + .pod + " [" + .reason + "] (x" + (.count | tostring) + ")\n        Message: " + .message
  '
fi

if [[ "$IS_HARD_STOCKOUT" == true ]]; then
  cat <<EOF

[6] Recommended Operational Actions (Runbook):
    1. Expand Priorities: Add alternative machine families or Spot/On-Demand fallback tiers.
    2. Review Reservation/Zonal Pinning: Verify specific reservations have available capacity in target zones.
    3. Modify Unsatisfiable Policy: Consider setting whenUnsatisfiable: ScaleUpAnyway
       if fallback to standard cluster node pools is acceptable during stockouts.
    4. Backoff Expiration: Next automated evaluation occurs at $EARLIEST_UNTIL.
================================================================================
EOF
else
  echo "================================================================================"
fi
