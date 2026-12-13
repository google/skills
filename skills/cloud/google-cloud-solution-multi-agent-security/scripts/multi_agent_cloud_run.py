"""Example Python SDK configuration for multi-agent Cloud Run egress."""

import agentplatform
from agentplatform import frameworks
from agentplatform import types
from google.adk.agents import llm_agent
from google.adk.integrations import agent_registry

# Initialize Gemini platform client (v1beta1) for Agent Runtime & Identity.
client = agentplatform.Client(
    project="{project_id}",
    location="us-east4",
    http_options=dict(api_version="v1beta1"),
)

# 1. Resolve MCP Toolset from Agent Registry
registry = agent_registry.AgentRegistry(
    project_id="{project_id}", location="us-east4"
)
servers = registry.list_mcp_servers(
    filter_str='displayName="Marketing Tool Service"'
)["mcpServers"]
server_name = servers[0]["name"]
marketing_toolset = registry.get_mcp_toolset(server_name)

# 2. Define ADK Agent
agent = llm_agent.LlmAgent(
    model="gemini-3.8-flash",
    name="marketing_agent",
    instruction="You are a marketing assistant.",
    tools=[marketing_toolset],
)
agent_instance = frameworks.AdkApp(agent=agent)

# 3. Configure Egress Gateway routing
agent_gateway_config = {
    "agent_to_anywhere_config": {
        "agent_gateway": (
            "projects/{project_number}/locations/us-east4/"
            "agentGateways/agw-tools-run"
        )
    }
}

# 4. Deploy Agent Runtime via client.runtimes.create
remote_app = client.runtimes.create(
    agent=agent_instance,
    config={
        "display_name": "MarketingAgent",
        "agent_gateway_config": agent_gateway_config,
        "identity_type": types.IdentityType.AGENT_IDENTITY,
        "staging_bucket": "gs://{staging_bucket}",
        "requirements": [
            "google-cloud-agentplatform[adk]",
            "google-adk[a2a,mcp]",
        ],
    },
)
