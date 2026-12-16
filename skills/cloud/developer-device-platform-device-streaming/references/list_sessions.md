# List Active Sessions

To list active device sessions and filter for those in the `ACTIVE` state:

```bash
printf 'header = "Authorization: Bearer %s"\n' \
  "$(gcloud auth application-default print-access-token 2>/dev/null)" \
  | curl -s -K - \
    "https://devicestreaming.googleapis.com/v1/projects/${PROJECT_ID}/deviceSessions" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin)
sessions = data.get('deviceSessions', [])
active = [s for s in sessions if s.get('state') == 'ACTIVE']
print(json.dumps(active, indent=2))
"
```
