"""Example Python SDK configuration for HybridAgent with Egress Gateway."""

import agentplatform
from agentplatform import frameworks
from agentplatform import types

# Initialize Gemini platform client (v1beta1) for Agent Runtime & Identity.
client = agentplatform.Client(
    project="{project_id}",
    location="{region}",
    http_options=dict(api_version="v1beta1"),
)

agent_gateway_config = {
    "agent_to_anywhere_config": {
        "agent_gateway": (
            "projects/{project_number}/locations/{region}/"
            "agentGateways/agw-tools-a2a"
        )
    }
}

# Deploy the agent using the client.runtimes.create surface
remote_app = client.runtimes.create(
    agent=frameworks.LangchainAgent(model="gemini-3.8-flash", tools=[...]),
    config={
        "display_name": "HybridAgent",
        "agent_gateway_config": agent_gateway_config,
        "identity_type": types.IdentityType.AGENT_IDENTITY,
        "staging_bucket": "gs://{staging_bucket}",
        "requirements": ["google-cloud-agentplatform[langchain]"],
        "env_vars": {
            "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY": "true",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://telemetry.googleapis.com",
            "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
        },
    },
)
