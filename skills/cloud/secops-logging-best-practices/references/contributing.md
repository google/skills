# Contributing to Google SecOps Logging Best Practices

<!-- disableFinding(LINE_OVER_80) -->

Follow these repository and schema invariants when updating `secops-logging-best-practices` or proposing automated skill refinements.

## 1. Scope and Schema Verification

* **Collection and Protective Monitoring Scope Only**: Keep this skill focused on OS, Cloud, SaaS, Kubernetes, Operational Technology (OT), and network-appliance event logging and Bindplane OP collection baselines. Delegate YARA-L 2.0 detection rule engineering to `secops-detection-engineering`, threat hunting to `secops-hunt`, and alert triage to `secops-triage`.
* **Valid UDM `EventType` and External `LogType` Identifiers**:
  * Verify every `metadata.log_type` identifier against published Google SecOps supported default parsers (`WORKSPACE_ACTIVITY`, `WORKSPACE_ALERTS`, `GCP_CLOUDAUDIT`, `KUBERNETES_AUDIT`, `AUDITD`, `LINUX_SYSMON`, `WINDOWS_SYSMON`, `WINEVTLOG`, `OSQUERY_EDR`, `JAMF_PRO_MDM`, `AZURE_MDM_INTUNE`). Distinguish UDM Event feeds from `ENTITY_CONTEXT`-only inventory feeds (`WORKSPACE_USERS`, `WORKSPACE_GROUPS`, `WORKSPACE_PRIVILEGES`, `WORKSPACE_CHROMEOS`, `WORKSPACE_MOBILE`).
  * Never pass non-existent `"ALERT"` or `"SECURITY_RESULT"` enum values to `metadata.event_type` in hunting selectors (causes YARA-L 2.0 compilation failure); pair valid semantic `EventType`s (`SCAN_VULN_HOST`, `SCAN_FILE`, `SCAN_HOST`, `SCAN_NETWORK`, `SCAN_UNCATEGORIZED`, `GENERIC_EVENT`, `USER_CHANGE_PERMISSIONS`, `SETTING_MODIFICATION`) with `security_result.alert_state = "ALERTING"` and `security_result.category_details`.
  * Use external `nocase` on case-insensitive `re.regex()` and `/.../` predicates rather than trailing `/i` flags, and avoid inline `field in ("a", "b")` literal tuples.

## 2. Size Budgets, Formatting and Security Hygiene

* **Single-Read Byte Budgets**: Keep `SKILL.md` strictly `< 20,000` bytes and every `references/*.md` module strictly `< 25,000` bytes after formatting. Include a `## Contents` table of contents with `: Lines X-Y` line hints on any reference file exceeding `100` lines (using `and` rather than `&` or `+` in H2 headings so anchor slugs resolve cleanly).
* **Markdown and Template Hygiene**: Use ASCII `-`, `:`, or parentheses instead of `U+2014` em-dashes; use bold blockquotes (`> **Important:**`) instead of GitHub alert tags; avoid Jinja double-curly sequences; and sanitize all sample hostnames, project IDs, and log-emission snippets (`\r`/`\n` stripping + `os.O_NOFOLLOW` for CWE-117 protection).
* **Versioning and Usage Attribution**: Bump `metadata.version` in `SKILL.md` whenever `SKILL.md`, `references/*.md`, or `assets/*` change, and preserve `## Usage Attribution` linking to `[Usage Attribution](references/attribution.md)`.
