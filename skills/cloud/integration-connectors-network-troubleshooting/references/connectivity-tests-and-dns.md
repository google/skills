# Producer VPC Connectivity Tests, Two-Zone Cloud DNS, and Escalation

Use this reference to run Network Intelligence Center Connectivity Tests inside
the Producer VPC, interpret trace outcomes (`DELIVER`, `DROP: FIREWALL_RULE`,
`DROP: PRIVATE_TRAFFIC_TO_INTERNET`, `UNDETERMINED`), troubleshoot Two-Zone
Cloud DNS resolution (`UnknownHostException` / `UnresolvedAddressException`),
and assemble a Cloud Customer Care escalation bundle.

-   [Running Producer VPC Network Intelligence Connectivity Tests](#running-producer-vpc-network-intelligence-connectivity-tests)
-   [Interpreting Connectivity Test YAML Trace Outcomes](#interpreting-connectivity-test-yaml-trace-outcomes)
-   [Two-Zone Cloud DNS Architecture and Diagnostic Protocol](#two-zone-cloud-dns-architecture-and-diagnostic-protocol)
-   [Escalate to Cloud Customer Care](#escalate-to-cloud-customer-care)

## Running Producer VPC Network Intelligence Connectivity Tests

### Why Cross-Project Traces from the Tenant Project Return `UNDETERMINED`

Integration Connectors runtime workloads run inside a Google-managed tenant
project (`CONNECTOR_TENANT_PROJECT`, typically ending in `-tp`; copy the exact
value from `serviceDirectory`). Because customer IAM principals do not have
`compute.networks.get` (or VPC network configuration read) permissions inside
`CONNECTOR_TENANT_PROJECT`, configuring a Connectivity Test with
`--source-project=CONNECTOR_TENANT_PROJECT` aborts at the source with
`ABORT: PERMISSION_DENIED` (`result: UNDETERMINED`).

### Producer VPC Simulation Pattern

Once a Private Service Connect Endpoint Attachment is `ACCEPTED`, every packet
arriving at the Producer Service Attachment is source-NATed into the Producer
VPC using an IP from `serviceAttachment.natSubnets[]` (or, after traversing a
Regional Internal Proxy NLB in Pattern 2/4, an IP from the
`REGIONAL_MANAGED_PROXY` subnet). You can deterministically test the Producer
VPC routing, load balancer, and firewall path by picking an IP inside the
Producer Private Service Connect NAT subnet (or Proxy-Only subnet) as
`--source-ip-address`:

```bash
# 1. Create a Connectivity Test inside PRODUCER_PROJECT_ID (state-changing; ask user confirmation first)
gcloud network-management connectivity-tests create "ic-psc-backend-trace" \
  --source-network="projects/PRODUCER_PROJECT_ID/global/networks/VPC_NAME" \
  --source-ip-address="PSC_NAT_OR_PROXY_SUBNET_IP" \
  --destination-ip-address="ILB_VIP_OR_BACKEND_IP" \
  --destination-port="BACKEND_PORT" \
  --protocol="TCP" \
  --project="PRODUCER_PROJECT_ID"

# 2. Read the detailed packet trace
gcloud network-management connectivity-tests describe "ic-psc-backend-trace" \
  --project="PRODUCER_PROJECT_ID" \
  --format="yaml(reachabilityDetails)"

# 3. Clean up the temporary test after diagnosis (ask user confirmation first)
gcloud network-management connectivity-tests delete "ic-psc-backend-trace" \
  --project="PRODUCER_PROJECT_ID" --quiet
```

## Interpreting Connectivity Test YAML Trace Outcomes

### Outcome 1: `REACHABLE` (`DELIVER` to Backend VM / Instance)

```yaml
reachabilityDetails:
  result: REACHABLE
  traces:
  - endpointInfo:
      destinationIp: 10.240.1.2
      destinationPort: 3306
      protocol: TCP
      sourceIp: 10.240.10.2
      sourceNetworkUri: projects/PRODUCER_PROJECT_ID/global/networks/VPC_NAME
    steps:
    - state: START_FROM_PRIVATE_NETWORK
      network:
        displayName: VPC_NAME
        matchedIpRange: 10.240.10.0/24
        matchedSubnetUri: projects/PRODUCER_PROJECT_ID/regions/LOCATION/subnetworks/PRIMARY_PSC_NAT_SUBNET
    - state: APPLY_EGRESS_FIREWALL_RULE
      firewall:
        action: ALLOW
        displayName: default-allow-egress
    - state: APPLY_ROUTE
      route:
        destIpRange: 10.240.1.0/24
        nextHopType: NEXT_HOP_NETWORK
        routeType: SUBNET
    - state: ARRIVE_AT_INSTANCE
      instance:
        displayName: BACKEND_VM_NAME
        internalIp: 10.240.1.2
        networkTags: [BACKEND_TAG]
        status: RUNNING
    - state: APPLY_INGRESS_FIREWALL_RULE
      firewall:
        action: ALLOW
        displayName: allow-psc-nat-to-db
        targetTags: [BACKEND_TAG]
    - state: DELIVER
      deliver:
        ipAddress: 10.240.1.2
        target: INSTANCE
```

-   **Interpretation:** L3 routing and VPC firewall rules allow traffic all the
    way to the backend VM. If the connection still fails with
    `[10001] Connection refused` or `[10005] Connection was forcibly closed`,
    inspect Guest OS socket binding (`0.0.0.0` vs. `127.0.0.1`) or application
    TLS/SSL handshake settings (such as Cloud SQL `sslMode` or SOCKS5
    `danted.conf`).

### Outcome 2: `UNREACHABLE` (`DROP: FIREWALL_RULE` — Missing Secondary Private Service Connect NAT Subnet)

```yaml
reachabilityDetails:
  result: UNREACHABLE
  traces:
  - endpointInfo:
      destinationIp: 10.240.1.2
      destinationPort: 1433
      protocol: TCP
      sourceIp: 10.240.11.2
    steps:
    - state: START_FROM_PRIVATE_NETWORK
      network:
        matchedIpRange: 10.240.11.0/24
        matchedSubnetUri: projects/PRODUCER_PROJECT_ID/regions/LOCATION/subnetworks/SECONDARY_PSC_NAT_SUBNET
    # ... APPLY_EGRESS_FIREWALL_RULE (ALLOW), APPLY_ROUTE (SUBNET), ARRIVE_AT_INSTANCE ...
    - causesDrop: true
      state: APPLY_INGRESS_FIREWALL_RULE
      firewall:
        action: DENY
        direction: INGRESS
        displayName: default-deny-ingress
        firewallRuleType: IMPLIED_VPC_FIREWALL_RULE
        priority: 65535
    - state: DROP
      drop:
        cause: FIREWALL_RULE
        destinationIp: 10.240.1.2
        region: LOCATION
        resourceUri: PRODUCER_PROJECT_ID::VPC_NAME::default-deny-ingress
        sourceIp: 10.240.11.2
```

-   **Interpretation:** The Producer VPC ingress firewall does not allow the
    source CIDR (commonly a secondary Private Service Connect NAT subnet
    `natSubnets[1..N]` added to the Service Attachment later). Add all
    `natSubnets[]` CIDRs (and `35.191.0.0/16,130.211.0.0/22`) to the ingress
    firewall rule targeting `BACKEND_TAG`.

### Outcome 3: `UNREACHABLE` (`DROP: PRIVATE_TRAFFIC_TO_INTERNET` or `NO_ROUTE` on Hybrid / On-Prem)

```yaml
reachabilityDetails:
  result: UNREACHABLE
  traces:
  - endpointInfo:
      destinationIp: 192.168.50.10
      destinationPort: 1521
      protocol: TCP
      sourceIp: 10.240.10.2
    steps:
    - state: START_FROM_PRIVATE_NETWORK
      network:
        matchedIpRange: 10.240.10.0/24
        matchedSubnetUri: projects/PRODUCER_PROJECT_ID/regions/LOCATION/subnetworks/PRIMARY_PSC_NAT_SUBNET
    # ... APPLY_EGRESS_FIREWALL_RULE (ALLOW) ...
    - causesDrop: true
      state: APPLY_ROUTE
      route:
        destIpRange: 0.0.0.0/0
        displayName: default-route-internet
        nextHopType: NEXT_HOP_INTERNET_GATEWAY
        routeType: STATIC
    - state: DROP
      drop:
        cause: PRIVATE_TRAFFIC_TO_INTERNET
        destinationIp: 192.168.50.10
        region: LOCATION
        resourceUri: projects/PRODUCER_PROJECT_ID/global/networks/VPC_NAME
```

-   **Interpretation:** The Producer VPC has no custom static or Cloud Router
    BGP dynamic route for the on-premises destination CIDR (`192.168.50.10`), so
    traffic falls through to the `0.0.0.0/0` default internet gateway route
    (`routeType: STATIC`, `nextHopType: NEXT_HOP_INTERNET_GATEWAY`) and drops
    with `cause: PRIVATE_TRAFFIC_TO_INTERNET` (or transitions directly from
    `APPLY_EGRESS_FIREWALL_RULE` to `DROP: NO_ROUTE` if the default `0.0.0.0/0`
    route was removed). Verify Cloud VPN/Interconnect tunnel status, Cloud
    Router BGP session (`gcloud compute routers get-status`), and VPC dynamic
    routing mode (`GLOBAL` vs. `REGIONAL`).

### Outcome 4: `UNDETERMINED` (`ABORT: PERMISSION_DENIED` on Tenant Project)

```yaml
reachabilityDetails:
  result: UNDETERMINED
  traces:
  - steps:
    - abort:
        cause: PERMISSION_DENIED
        projectsMissingPermission:
        - CONNECTOR_TENANT_PROJECT
      description: 'Final state: analysis is aborted due to the user does not have sufficient permissions to the following projects: CONNECTOR_TENANT_PROJECT.'
      state: ABORT
```

-   **Interpretation:** The test was configured with `--source-project` or
    `--destination-project` pointing to the Google-managed tenant project
    (`CONNECTOR_TENANT_PROJECT`), where customer principals lack
    `compute.networks.get`. Re-run the test inside `PRODUCER_PROJECT_ID` using
    an IP from the Producer Private Service Connect NAT subnet (`natSubnets[]`)
    or Proxy-Only subnet as `--source-ip-address`.

## Two-Zone Cloud DNS Architecture and Diagnostic Protocol

When an Integration Connectors connection is configured with a private hostname
(for example `erp.internal.example.com` — required when the backend enforces
TLS/HTTPS hostname verification or SNI) instead of a raw IP, name resolution
requires a **Two-Zone Cloud DNS** setup:

1.  **Zone 1 — Customer VPC Authoritative Private Cloud DNS Zone:** Hosted in
    your customer VPC (`TARGET_PROJECT_ID` / `TARGET_VPC`), containing an `A`
    record that resolves the hostname to the **Integration Connectors Endpoint
    Attachment `endpointIp`** (for example `10.240.0.2`).
2.  **Zone 2 — Integration Connectors Managed Zone (DNS Peering):** Configured
    in Integration Connectors (`managedZones`), peering the connector's tenant
    network to your customer VPC for that DNS suffix.

### Step-by-Step DNS Verification Commands

```bash
# 1. List Integration Connectors Managed Zones (note: location is always 'global')
curl -sS -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://connectors.googleapis.com/v1/projects/PROJECT_ID/locations/global/managedZones"

# 2. Verify the Customer VPC Private Cloud DNS Zone and its A records
gcloud dns managed-zones list --project="TARGET_PROJECT_ID" \
  --format="table(name,dnsName,visibility,privateVisibilityConfig.networks[].networkUrl,peeringConfig)"

gcloud dns record-sets list --zone="CUSTOMER_PRIVATE_ZONE_NAME" \
  --project="TARGET_PROJECT_ID" \
  --format="table(name,type,ttl,rrdatas)"

# 3. Verify service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com has roles/dns.peer in TARGET_PROJECT_ID
gcloud projects get-iam-policy "TARGET_PROJECT_ID" \
  --flatten="bindings[].members" \
  --filter="bindings.role:roles/dns.peer" \
  --format="table(bindings.role,bindings.members)"
```

### The 5 Classic Two-Zone Cloud DNS Pitfalls

1.  **Missing `roles/dns.peer` in `TARGET_PROJECT_ID`:**

    -   The Integration Connectors service agent
        (`service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com`,
        where `CONNECTION_PROJECT_NUMBER` is the project number of the
        connection's project) **must** hold `roles/dns.peer` in
        `TARGET_PROJECT_ID` (the project hosting the VPC with the private DNS
        zone).

    ```bash
    # Remediation (requires user confirmation):
    gcloud projects add-iam-policy-binding "TARGET_PROJECT_ID" \
      --member="serviceAccount:service-CONNECTION_PROJECT_NUMBER@gcp-sa-connectors.iam.gserviceaccount.com" \
      --role="roles/dns.peer"
    ```
2.  **`A` Record Points to the Backend VM IP Instead of the Endpoint Attachment
    `endpointIp`:**

    -   Because the connection reaches your VPC exclusively through the Private
        Service Connect Endpoint Attachment, the `A` record resolved by
        Integration Connectors **must** return the Endpoint Attachment's
        `endpointIp` (from `GET .../endpointAttachments/NAME`), **not** the
        backend VM's internal IP or the Producer ILB VIP. (If your VPC VMs also
        resolve the same domain to the backend's direct IP, use a split-horizon
        / dedicated VPC or subdomain for the connector's Private Service Connect
        Endpoint Attachment IP.)
3.  **Trailing Dot Mismatch or Subdomain Gap:**

    -   The `dns` field on the Integration Connectors Managed Zone (for example
        `internal.example.com.`) must match the `dnsName` of the Customer
        Private Cloud DNS Zone.
4.  **Cloud DNS Peering Transitivity and Hybrid Forwarding Rules:**

    -   A Cloud DNS peering zone *can* target a `TARGET_VPC` that uses a
        forwarding zone or an outbound server policy to forward queries to
        on-premises DNS servers (lookups follow `TARGET_VPC`'s name resolution
        order).
    -   However, Cloud DNS peering supports at most **one** transitive peering
        hop (no more than 3 VPC networks total). Additionally, if `TARGET_VPC`
        uses a forwarding zone and does not have `GLOBAL` dynamic routing
        enabled, `TARGET_VPC` must contain a VM, VLAN attachment, or Cloud VPN
        tunnel in the same region as the consumer.
    -   If on-premises DNS cannot return the Endpoint Attachment's `endpointIp`,
        create a local authoritative Private Cloud DNS Zone in `TARGET_VPC` with
        an `A` record pointing to `endpointIp`.
5.  **Stale DNS Cache on Running Connection Nodes:**

    -   If you created or fixed the Managed Zone or `A` record *after* creating
        the connection, update or re-apply the connection (after user
        confirmation) to pick up the DNS changes. Note that updating a
        connection restarts the connection runtime.

## Escalate to Cloud Customer Care

Do not speculate about Google's internal tenant infrastructure. If all Private
Service Connect, firewall, load balancer, DNS, and SSL checks pass, assemble
this diagnostic bundle, redact any sensitive credentials, and have the user open
a support case at [Cloud Customer Care](https://cloud.google.com/support):

```text
Product: Integration Connectors (Network / Private Service Connect / DNS)
Project ID and number: PROJECT_ID / CONNECTION_PROJECT_NUMBER
Connection name and location: projects/PROJECT_ID/locations/LOCATION/connections/CONNECTION_NAME
Sanitized Connection JSON (GET .../connections/CONNECTION_NAME?view=FULL): SANITIZED_CONNECTION_JSON
Tenant Project ID (from serviceDirectory): CONNECTOR_TENANT_PROJECT
Connector version, operation/entity/action, and destination: CONNECTOR_VERSION (OPERATION_OR_ENTITY_OR_ACTION) -> HOST:PORT
Current vs. expected peak QPS: CURRENT_QPS QPS -> EXPECTED_PEAK_QPS QPS
Exact error code and message: ERROR_CODE_AND_MESSAGE
Connectivity mode: PUBLIC_STATIC_IP | PUBLIC_AUTO_IP | PRIVATE_PSC_ENDPOINT_ATTACHMENT
Endpoint Attachment name and endpointIp: ENDPOINT_ATTACHMENT_NAME / ENDPOINT_IP
Producer Service Attachment URI and connectedEndpoints status: SERVICE_ATTACHMENT_URI / ACCEPTED_OR_PENDING
Producer Service Attachment natSubnets: NAT_SUBNETS
Producer Load Balancer scheme and backend type: INTERNAL_OR_INTERNAL_MANAGED -> IG_OR_NEG_TYPE
Managed Zone name and targetVPC (if using DNS): MANAGED_ZONE_NAME -> TARGET_PROJECT_ID/TARGET_VPC
Producer VPC Connectivity Test YAML trace (gcloud network-management connectivity-tests describe --format="yaml(reachabilityDetails)"): VERBATIM_YAML_TRACE
Time window (UTC) and sample integration_connectors_trace_id: START_UTC to END_UTC / EXECUTIONID_TASKID_ATTEMPTNUMBER
```
