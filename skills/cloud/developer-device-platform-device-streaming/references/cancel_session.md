# Cancel Session

To cancel a device session, send a POST request with an empty body (`{}`) to the
cancel endpoint:

```bash
printf 'header = "Authorization: Bearer %s"\n' \
  "$(gcloud auth application-default print-access-token 2>/dev/null)" \
  | curl -s -K - -X POST \
    -H "Content-Type: application/json" \
    -d "{}" \
    "https://devicestreaming.googleapis.com/v1/{session_name}:cancel"
```
