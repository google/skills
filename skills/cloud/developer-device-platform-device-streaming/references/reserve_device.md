# Reserve Device

To reserve a device session, send a POST request to the API:

```bash
printf 'header = "Authorization: Bearer %s"\n' \
  "$(gcloud auth application-default print-access-token 2>/dev/null)" \
  | curl -s -K - -X POST \
    -H "Content-Type: application/json" \
    -d '{
      "androidDevice": {
        "androidModelId": "{model_id}",
        "androidVersionId": "{version_id}"
      },
      "clientInfo": {
        "client": "skills/cloud/developer-device-platform-device-streaming"
      }
    }' \
    "https://devicestreaming.googleapis.com/v1/projects/${PROJECT_ID}/deviceSessions"
```

### Client Info

*   `client`: Required. Client identifier set to
    `"skills/cloud/developer-device-platform-device-streaming"` to track
    sessions initiated by this skill.
