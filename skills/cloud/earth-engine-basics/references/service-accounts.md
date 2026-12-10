# Earth Engine with Service Accounts

Use a service account for headless or production workloads, never for a
developer's own workstation.

1.  **Prefer an attached service account**: Attach a user-managed service
    account to the Cloud Run service, Compute Engine VM, or GKE workload. ADC
    then obtains short-lived tokens from the metadata server with no key file,
    and `ee.Initialize(project="{project_id}")` works unchanged. The default
    Compute Engine service account also works, but it often has the Editor
    role on the project, so prefer a dedicated account with only the roles
    below. On Cloud Run, don't pass `scopes` when creating credentials (for
    example, `google.auth.default(scopes=...)`); specifying scopes there can
    cause "Provided scope(s) are not authorized" errors when exporting to Cloud
    Storage.
2.  **Grant roles on the Earth Engine project**: The service account needs
    `roles/serviceusage.serviceUsageConsumer` and `roles/earthengine.viewer`
    (or `roles/earthengine.writer` to create assets or run exports) on the
    registered project. Granting IAM roles changes access to the user's
    project, so propose the commands and get approval before running them:

    ```bash
    gcloud projects add-iam-policy-binding {project_id} \
      --member="serviceAccount:{service_account_email}" \
      --role="roles/serviceusage.serviceUsageConsumer"
    gcloud projects add-iam-policy-binding {project_id} \
      --member="serviceAccount:{service_account_email}" \
      --role="roles/earthengine.viewer"
    ```

3.  **Key files are a last resort**: Only when no attached identity is
    available (for example, outside Google Cloud), use a service account key
    file. Load it with `ee.ServiceAccountCredentials` rather than relying on
    `GOOGLE_APPLICATION_CREDENTIALS` alone, so the credentials carry the Earth
    Engine scope:

    ```python
    import ee

    credentials = ee.ServiceAccountCredentials(
        "{service_account_email}", "{key_file_path}"
    )
    ee.Initialize(credentials, project="{project_id}")
    ```

    Never commit keys or bake them into container images.

For general Google Cloud authentication guidance beyond Earth Engine (service
account impersonation, Workload Identity Federation), use the
`google-cloud-recipe-auth` skill.

See also:
[Earth Engine service accounts](https://developers.google.com/earth-engine/guides/service_account).
