# Cloud Next Generation Firewall (Cloud NGFW) and VPC Firewall Policy Analysis Reference

Diagnose Cloud Next Generation Firewall (Cloud NGFW) Global and Regional Network
Firewall Policies, Hierarchical Firewall Policies, classic VPC Firewall Rules,
Address Groups, Secure Tags, and missing firewall logs using read-only
control-plane inspection and Cloud Logging.

## Table of Contents

-   [1. Inspect Enforcement Order, Policies, Classic Rules and Logs](#1-inspect-enforcement-order-policies-classic-rules-and-logs):
    Lines 20-60
-   [2. High-Frequency Cloud NGFW Root Causes and Fixes](#2-high-frequency-cloud-ngfw-root-causes-and-fixes):
    Lines 62-216
-   [3. Verified Remediation gcloud Syntax](#3-verified-remediation-gcloud-syntax):
    Lines 218-228
-   [4. Read-Only Boundaries and IAM Requirements](#4-read-only-boundaries-and-iam-requirements):
    Lines 230-254
-   [5. Official Documentation](#5-official-documentation): Lines 256-264

## 1. Inspect Enforcement Order, Policies, Classic Rules and Logs

Always inspect **all four** surfaces for the affected VPC in one pass:

```bash
# 1. VPC enforcement order and effective firewalls. Note: both `networks get-effective-firewalls`
# and `network-firewall-policies get-effective-firewalls` always print `firewallPolicys` before
# classic `firewalls` regardless of `networkFirewallPolicyEnforcementOrder`, and
# `networks get-effective-firewalls` omits regional firewall policies. For a full per-NIC view:
gcloud compute networks describe {vpc_name} --project={project_id} --quiet \
  --format="yaml(name,networkFirewallPolicyEnforcementOrder)"
gcloud compute networks get-effective-firewalls {vpc_name} --project={project_id} --quiet
# Regional policy view:
# gcloud compute network-firewall-policies get-effective-firewalls --network={vpc_name} --region={region} --project={project_id} --quiet
# Per-NIC effective view (includes classic, hierarchical, global, and regional policies):
# gcloud compute instances network-interfaces get-effective-firewalls {vm_name} --zone={zone} --network-interface=nic0 --project={project_id} --quiet

# 2. Global and Regional Network Firewall Policies and associations (omit --global on list to include regional policies; pass --global or --region={region} on describe):
gcloud compute network-firewall-policies list --project={project_id} --quiet \
  --format="table(name,region.basename(),associations[].attachmentTarget.basename())"
gcloud compute network-firewall-policies describe {policy_name} [--global | --region={region}] \
  --project={project_id} --quiet --format="yaml(name,associations,rules)"
# For hierarchical org/folder firewall policies (requires folder/org access):
# gcloud compute firewall-policies list --organization={org_id}  # or --folder={folder_id}

# 3. Classic VPC firewall rules for that VPC:
gcloud compute firewall-rules list --project={project_id} --quiet \
  --filter="network.basename()={vpc_name}" \
  --format="table(name,direction,priority,disabled,sourceRanges.list(),targetTags.list(),allowed[].map().firewall_rule().list():label=ALLOW,denied[].map().firewall_rule().list():label=DENY)"

# 4. Firewall Rules logs for the VPC (`rule_details.reference` matches classic rules even under
# `EXCLUDE_ALL_METADATA`, which omits optional metadata fields and may omit subfields under
# `rule_details`; rely on `connection`, `disposition`, and `rule_details.reference`).
# Global/regional Network Firewall Policy references start with `network:{vpc_name}/firewallPolicy:` or
# `network:{vpc_name}/region:{region}/firewallPolicy:`; hierarchical org/folder policy references use
# `{tier_index}/firewallPolicy:{numeric_id}` (no `network:` prefix -- drop the VPC filter when checking them):
gcloud logging read \
  'logName="projects/{project_id}/logs/compute.googleapis.com%2Ffirewall" AND (jsonPayload.vpc.vpc_name="{vpc_name}" OR jsonPayload.rule_details.reference:"network:{vpc_name}/")' \
  --project={project_id} --freshness=30m --limit=10 --quiet \
  --format="table(timestamp,jsonPayload.disposition,jsonPayload.rule_details.direction,jsonPayload.rule_details.priority,jsonPayload.rule_details.action,jsonPayload.rule_details.reference,jsonPayload.instance.vm_name,jsonPayload.connection.src_ip,jsonPayload.connection.dest_ip,jsonPayload.connection.dest_port)"
```

## 2. High-Frequency Cloud NGFW Root Causes and Fixes

1.  **Enforcement Order, `goto_next`, Disabled Rules, and Stateful Scope**:
    -   When `networkFirewallPolicyEnforcementOrder` is `AFTER_CLASSIC_FIREWALL`
        (the legacy default), a classic VPC `DENY` rule drops traffic before a
        Global/Regional Network Firewall Policy `ALLOW` rule is evaluated
        (`rule_details.reference="network:{vpc_name}/firewall:{classic_rule}"`).
    -   Multiple regional policies can attach to the same VPC region (evaluated
        by association priority, default `1000`), and Google-managed **Regional
        System Firewall Policies** evaluate ahead of user policies.
    -   Check for rules marked `disabled: true` (skipped during evaluation) and
        hierarchical/network policy rules with `action=goto_next`, which
        delegate evaluation to the next lower tier without deciding (note:
        `goto_next` rules cannot have `enableLogging=true`).
    -   VPC firewalls track stateful return connections only for TCP, UDP, SCTP,
        and ICMP (non-stateful protocols such as GRE require explicit return
        rules), and Connectivity Tests do not simulate stateful return traffic.
    -   **Fix**: Prefer removing or narrowing the single conflicting classic
        deny rule when remediating one flow. Only switch the VPC to
        `BEFORE_CLASSIC_FIREWALL`
        (`gcloud compute networks update {vpc_name} --project={project_id}
        --network-firewall-policy-enforcement-order=BEFORE_CLASSIC_FIREWALL`,
        using the Shared VPC host project as `{project_id}`) after auditing
        `get-effective-firewalls` across the entire VPC and obtaining explicit
        user confirmation: this flag takes effect **immediately across the
        entire VPC with no confirmation prompt**, so any network firewall policy
        `DENY` rule (especially a catch-all `DENY 0.0.0.0/0`) will immediately
        shadow classic VPC `ALLOW` rules such as load-balancer health checks,
        IAP SSH, and application ingress.
2.  **GeoIP (`srcRegionCodes` / `destRegionCodes`) on Private RFC 1918 VPC
    IPs**:
    -   Private RFC 1918 addresses (`10.0.0.0/8`, `172.16.0.0/12`,
        `192.168.0.0/16`) have no GeoIP country code, so a GeoIP `allow` rule
        followed by a catch-all `deny 0.0.0.0/0` drops internal VPC traffic.
        Add a higher-priority allow rule for internal VPC CIDRs.
3.  **Egress FQDN Allowlist Omission and DNS Resolution (`destFqdns`)**:
    -   Inspect `match.destFqdns` on egress allow rules; domains missing from
        `destFqdns` fall through to lower-priority egress deny rules.
    -   FQDN rules rely on **Cloud DNS** resolution inside the VPC. If a VPC
        routes DNS queries to an on-premises or custom external resolver,
        `destFqdns` rules cannot track IP mappings and fail to match; failed
        DNS lookups skip the rule (logging a DNS error), and short DNS A-record
        TTLs (under 90 seconds, such as on CDN endpoints) can cause intermittent
        IP-cache drops.
    -   Warning: `network-firewall-policies rules update` list flags (such as
        `--dest-fqdns`, `--src-ip-ranges`, and `--src-address-groups`)
        **overwrite** the entire list instead of appending—always pass all
        existing entries alongside the addition.
4.  **Target Tag, Secure Tag, or Target Service Account Mismatch**:
    -   For classic VPC firewall rules, compare `targetTags` against VM network
        tags (`gcloud compute instances describe {vm_name} --zone={zone}
        --project={project_id} --quiet --format="value(tags.items)"`). Classic
        `sourceTags` do not work across different VPCs (including peered VPCs),
        do not match Alias IP ranges (such as GKE Pods) as sources, and newly
        created VMs can experience brief tag propagation delays (~2 minutes for
        Resource Manager Secure Tags).
    -   For Cloud NGFW Global and Regional Network Firewall Policies (which do
        not support `targetTags`), compare `targetSecureTags` / `srcSecureTags`
        against IAM-governed Resource Manager tag bindings (pass `--effective`
        to include tags inherited from organization/folder/project/network):
        ```bash
        gcloud resource-manager tags bindings list \
          --parent=//compute.googleapis.com/projects/{project_number}/zones/{zone}/instances/{instance_id} \
          --location={zone} --effective --quiet
        ```
        Verify Secure Tag `purposeData` scope (network-scoped vs.
        organization-scoped via `gcloud resource-manager tags keys describe
        {tag_key} --quiet`), the 10 `GCE_FIREWALL` tag cap per VM network
        interface, or `targetServiceAccounts`. A missing or misspelled tag skips
        the allow rule and falls into a lower-priority deny or implied deny
        ingress.
5.  **Network Security Address Group Omitting Source/Destination CIDR**:
    -   When a rule references `srcAddressGroups` or `destAddressGroups`,
        inspect the group's CIDR items directly (use `--location=global` for
        Global policies or `--location={region}` for Regional policies):
        ```bash
        gcloud network-security address-groups describe {group_name} \
          --location={global_or_region} --project={project_id} --quiet --format="yaml(name,type,items)"
        ```
    -   **Fix**: `gcloud network-security address-groups add-items {group_name}
        --location={global_or_region} --project={project_id} --items={cidr}`.
6.  **Threat Intelligence Lists and Cloud NGFW Enterprise Layer 7 Inspection**:
    -   Overly broad `destThreatIntelligences` / `srcThreatIntelligences`
        categories (such as public cloud or shared infrastructure IP lists) can
        block egress to legitimate external API ranges. Add a higher-priority
        allow rule for required FQDNs/CIDRs or scope the deny rule.
    -   **Zonal Firewall Endpoint & Silent Fallback**: For Layer 7 rules with
        `action=apply_security_profile_group`, check firewall logs for
        `disposition="INTERCEPTED"` vs.
        `jsonPayload.rule_details.apply_security_profile_fallback_action="ALLOW"`
        (logged when no Firewall Endpoint association exists in the VM's zone).
        Verify associations across all zones and Security Profile Groups
        (organization-scoped or project-scoped):
        ```bash
        gcloud network-security firewall-endpoint-associations list --project={project_id} --quiet
        gcloud network-security security-profile-groups list --location=global \
          [--organization={org_id} | --project={project_id}] --quiet
        ```
        Note that `apply_security_profile_group` suppresses Cloud Intrusion
        Detection System (Cloud IDS) packet mirroring on matched flows. For
        `firewall_threat` alerts, use the Threat Logs guide listed in `SKILL.md`
        Section 2.
    -   **TLS Inspection Prerequisites**: Inspect the attached TLS inspection
        policy (`gcloud network-security tls-inspection-policies export`) and
        verify the CA Service pool IAM policy (`gcloud privateca pools
        get-iam-policy` — the Network Security service agent requires
        `roles/privateca.certificateRequester` or
        `roles/privateca.certificateManager` and active CAs), alongside
        `firewall_url_filter` and `firewall_threat` logs.
    -   **URL Filtering Logs (`firewall_url_filter`)**: Inspect
        `resource.type="networksecurity.googleapis.com/FirewallEndpoint" AND
        logName="projects/{project_id}/logs/networksecurity.googleapis.com%2Ffirewall_url_filter"`
        and `jsonPayload.ruleIndex` when URL filtering allows or blocks
        unexpectedly.
    -   **MTU Limits**: Firewall endpoints skip Layer 7 inspection if the
        associated VPC MTU exceeds the endpoint limit (**1,460 bytes** without
        jumbo frame support; **8,500 bytes** recommended / 8,588 bytes maximum
        with jumbo frame support after GENEVE encapsulation overhead).
7.  **Missing Firewall Logs**:
    -   When `enableLogging=true` on a rule yet Cloud Logging returns zero
        entries, check all six common causes:
        1.  **Cloud Logging `_Default` sink exclusions**:
            `gcloud logging sinks describe _Default --project={project_id}
            --quiet --format="yaml(name,filter,exclusions)"` (use the Shared VPC
            host project as `{project_id}`). Before removing an exclusion, check
            whether its `filter` also suppresses unrelated high-volume logs
            (such as VPC Flow Logs or load balancer logs): narrow a
            multi-purpose exclusion in place with
            `gcloud logging sinks update _Default --project={project_id}` and
            `'--update-exclusion=name={exclusion_name},filter={filter}'`
            (normalize `{filter}` to double-quoted literals with no single
            quotes or shell metacharacters, and use a `gcloud` custom delimiter
            such as `^;^` if `{filter}` contains commas) instead of removing it
            wholesale with `--remove-exclusions={exclusion_name}` (which can
            cause an unexpected logging cost spike). Wait for explicit user
            confirmation before updating the sink.
        2.  **`EXCLUDE_ALL_METADATA` (classic VPC firewall rules only)**:
            omits optional metadata fields (`vpc`, `instance`) and may omit
            subfields under `rule_details`, so rely on `connection`,
            `disposition`, and `rule_details.reference`
            (`NetworkFirewallPolicy` rules only have boolean `enableLogging`).
            Use `jsonPayload.rule_details.reference` or drop the VPC filter.
        3.  **Higher-priority match without logging**: traffic matched an
            earlier `allow` or `deny` rule whose `enableLogging` is `false`
            (`goto_next` rules delegate without logging and do not support
            `enableLogging=true`).
        4.  **Shared VPC log location**: firewall logs are written to the
            **host project**, not the service project.
        5.  **TCP and UDP only (and non-legacy VPCs)**: Firewall Rules Logging
            records only TCP and UDP connections (ICMP, GRE, ESP, and SCTP are
            never logged; legacy networks also emit no firewall logs).
        6.  **Implied rules (priority `65535`)**: implied `deny-ingress` and
            `allow-egress` rules cannot be logged; verify whether traffic falls
            through to `65535` (or add a priority `65534` logged rule to confirm
            hits).

## 3. Verified Remediation gcloud Syntax

For Network Firewall Policy rule mutations (`--global-firewall-policy` or
`--firewall-policy-region={region}`), key flags on
`gcloud compute network-firewall-policies rules create|update {priority}` are
`--firewall-policy={policy_name}`, `--direction=<INGRESS|EGRESS>`,
`--action=<allow|deny|goto_next|apply_security_profile_group>`,
`--layer4-configs={proto:port,...}`, `--src-ip-ranges`, `--dest-fqdns`,
`--src-address-groups`, `--dest-threat-intelligence` (singular flag), and
`--[no-]enable-logging`. Remember that list flags on `rules update` replace the
entire field rather than appending.

## 4. Read-Only Boundaries and IAM Requirements

-   **Diagnose Only**: Never modify firewall policies, classic firewall rules,
    VPC enforcement order, address groups, logging exclusions, VM tags, or
    enabled project APIs during investigation. Present exact verified findings
    and ready-to-run remediation commands for the user to apply.
-   **Required APIs**: `compute.googleapis.com`, `logging.googleapis.com`,
    `networksecurity.googleapis.com` (for Address Groups, Security Profile
    Groups, Firewall Endpoints, and TLS inspection policies),
    `cloudresourcemanager.googleapis.com` (for Secure Tag bindings), and
    optionally `privateca.googleapis.com` (when inspecting CA Service pools for
    TLS inspection). Check enabled APIs read-only with
    `gcloud services list --enabled --project={project_id}`; if any are
    missing, present the `gcloud services enable ... --project={project_id}`
    command for the user to run.
-   **Required Read-Only IAM Roles**:
    -   `roles/compute.viewer` (VPCs, VM instances, classic firewalls, and
        Network/Hierarchical Firewall Policies; `roles/compute.networkViewer`
        lacks `compute.firewallPolicies.*` permissions)
    -   `roles/resourcemanager.tagViewer` (Resource Manager Secure Tag bindings)
    -   `roles/networksecurity.viewer` (Address Groups, Security Profile
        Groups, Firewall Endpoints, and TLS inspection policies)
    -   `roles/privateca.auditor` (optional, for inspecting CA Service pool IAM
        policies and CAs when troubleshooting TLS inspection)
    -   `roles/logging.viewer` (Firewall Rules logs and `_Default` sink)

## 5. Official Documentation

-   [Cloud NGFW firewall policies rule evaluation order](https://docs.cloud.google.com/firewall/docs/firewall-policies-rule-eval-order.md)
-   [VPC Firewall Rules Logging format](https://docs.cloud.google.com/firewall/docs/vpc-log-format.md)
-   [Firewall policy rules logging format](https://docs.cloud.google.com/firewall/docs/firewall-policy-log-format.md)
-   [Troubleshoot Firewall Policies logs](https://docs.cloud.google.com/firewall/docs/troubleshoot/firewall-policies-logs.md)
-   [Troubleshoot Layer 7 inspection setup](https://docs.cloud.google.com/firewall/docs/troubleshoot/layer-7-inspection-setup.md)
-   [Address Groups for firewall policies](https://docs.cloud.google.com/firewall/docs/address-groups-firewall-policies.md)
-   [Cloud NGFW Threat Intelligence overview](https://docs.cloud.google.com/firewall/docs/threat-intelligence-overview.md)
