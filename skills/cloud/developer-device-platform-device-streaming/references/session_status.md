# Session Status

To check the status of a device session, send a GET request to the API:

```bash
printf 'header = "Authorization: Bearer %s"\n' \
  "$(gcloud auth application-default print-access-token 2>/dev/null)" \
  | curl -s -K - \
    "https://devicestreaming.googleapis.com/v1/{session_name}"
```
