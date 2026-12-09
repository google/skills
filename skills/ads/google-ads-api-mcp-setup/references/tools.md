# Google Ads MCP Server Tool Reference & Gotchas

For the full public tool catalog, sample prompts, and `tools_config.yaml`
examples, see the [Google Ads MCP Server
guide](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server.md.txt).
All tools mount by default across five namespaces (`customers`, `search`,
`metadata`, `labels`, `assets`) with `{namespace}_{tool}` prefixes.

## Read Tools

| Tool (Unprefixed Alias) | Key Arguments | Agent-Critical Behavior & Gotchas |
|---|---|---|
| `customers_list_accessible_customers` (`list_accessible_customers`) | None | Returns numeric customer IDs **only** (no account names). Query `customer` or `customer_client` via `search_search` to resolve names. |
| `metadata_get_resource_metadata` (`get_resource_metadata`) | `resource_name` (req), `login_customer_id` (opt) | Lists selectable, filterable, and sortable GAQL fields, metrics, and segments for a resource (e.g., `campaign`). Call before `search_search` to verify fields. |
| `search_search` (`search`) | `customer_id`, `resource`, `fields` (req); `conditions`, `orderings`, `limit`, `login_customer_id` (opt) | Takes **structured parameters** (not a raw GAQL string) and runs `SearchStream`. Pass `customer_id` as 10 digits with no hyphens. |

## Partial Mutate Tools & Boundaries

Mutate support covers **only** standalone asset creation, local video uploads,
and label management. The server **cannot** link assets to campaigns or ad
groups, or create, modify, pause, or enable campaigns, ad groups, ads, budgets,
or bids.

**Propose-and-confirm constraint:** Every mutate tool defaults to
`validate_only=True` (dry run, returning `change_items` and a stateless SHA-256
`checksum` bound to `customer_id` and payload). To commit after user approval,
re-call with `validate_only=False`, the **exact same arguments**, and the
returned `checksum` (missing or mismatched checksums are rejected).

| Tool (Unprefixed Alias) | Key Arguments | Agent-Critical Gotchas |
|---|---|---|
| `assets_create_asset` (`create_asset`) | `customer_id`, `asset_type` (`TEXT`, `IMAGE`, `YOUTUBE_VIDEO`, `SITELINK`, `CALLOUT`, `STRUCTURED_SNIPPET`, or `extra_params`), type fields (`text_asset_text`, `callout_text`, `structured_snippet_header`/`_values`, `sitelink_link_text` + `final_urls`, `youtube_video_id`, `image_asset_path` or base64 `image_asset_data` + `image_asset_mime_type`), `validate_only`, `checksum` | Creates **standalone** assets only. `image_asset_path` works in local `stdio` mode only; remote HTTP requires base64 `image_asset_data` (`IMAGE_PNG`, `IMAGE_JPEG`, or `IMAGE_GIF`, up to 20 MB). |
| `assets_upload_video_asset` (`upload_video_asset`) | `customer_id`, `video_path`, `video_title`, `video_description` (req); `video_privacy` (`UNLISTED` default, or `PUBLIC` on advertiser-owned brand channels with user OAuth), `youtube_channel_id`, `login_customer_id`, `validate_only`, `checksum` | **Local `stdio` only**, runs as a FastMCP background task (`task=True`), and has no API dry-run (propose binds local file size and mtime). Returns `video_upload_id` (not YouTube `video_id`): poll `you_tube_video_upload` via `search_search` until `state = 'PROCESSED'`, then pass `video_id` to `assets_create_asset`. |
| `labels_manage_labels` (`manage_labels`) | `customer_id`, `operation` (`CREATE`, `UPDATE`, `REMOVE`), `name` (`CREATE`), `label_id` (`UPDATE`/`REMOVE`), `background_color`, `description`, `login_customer_id`, `validate_only`, `checksum` | Account-level labels only; creating a label and applying it requires two sequential propose-and-confirm cycles. |
| `labels_manage_label_associations` (`manage_label_associations`) | `customer_id`, `operation` (`CREATE`, `REMOVE`), `association_type` (`CAMPAIGN`, `CUSTOMER`, `AD_GROUP`, `AD_GROUP_CRITERION`), `resource_id`, `label_id` or `association_resource_name`, `validate_only`, `checksum` | `UPDATE` and `AD_GROUP_AD` are **unsupported**. `resource_id` defaults to `customer_id` for `CUSTOMER` and uses composite `{ad_group_id}~{criterion_id}` for `AD_GROUP_CRITERION`. |

## Read-Only Reference Resources & Mode

*   **Built-in MCP resources (always mounted regardless of
    `tools_config.yaml`):** `resource://discovery-document` (JSON REST schemas),
    `resource://metrics`, `resource://segments`, and `resource://release-notes`.
*   **Read-only mode (`tools_config.yaml`):** Set `GOOGLE_ADS_MCP_TOOLS_CONFIG`
    to a YAML file disabling `labels: false` and `assets: false`. **Gotcha:**
    when `namespaces` is non-empty, any omitted category is disabled by
    default—explicitly set `customers: true`, `search: true`, and
    `metadata: true` alongside `labels: false` and `assets: false` (see the
    [public
    guide](https://developers.google.com/google-ads/api/docs/developer-toolkit/mcp-server.md.txt)
    for YAML examples).
