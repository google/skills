# Update Device Session Expiration Time

To update a device session expiration time, send a PATCH request with the
`updateMask=ttl` query parameter and specify the new remaining duration `ttl`.
Replace `{ttl}` with that duration in seconds followed by `s` (e.g., `3600s`).

```bash
printf 'header = "Authorization: Bearer %s"\n' \
  "$(gcloud auth application-default print-access-token 2>/dev/null)" \
  | curl -s -K - -X PATCH \
    -H "Content-Type: application/json" \
    -d '{
      "ttl": "{ttl}"
    }' \
    "https://devicestreaming.googleapis.com/v1/{session_name}?updateMask=ttl"
```
