"""Script to verify Agent Gateway egress tool execution policies."""

import subprocess
import requests

token = (
    subprocess.check_output(["gcloud", "auth", "print-access-token"])
    .decode("utf-8")
    .strip()
)
url = (
    "https://us-central1-aiplatform.googleapis.com/v1beta1"
    "/projects/{project_id}/locations/us-central1"
    "/reasoningEngines/{reasoning_engine_id}:query"
)
headers = {
    "Authorization": f"Bearer {token}",
    "Content-Type": "application/json",
}
payload = {
    "class_method": "query",
    "input": {
        "message": "Call the get_account_balance tool to verify egress policy."
    },
}
response = requests.post(url, headers=headers, json=payload)
print("Status:", response.status_code)
print("Response:", response.text)
assert response.status_code == 200
