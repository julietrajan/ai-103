"""Application 1: expose an immigration specialist through A2A.

Run with:
    python a2a_immigration_app.py

The A2A endpoint is http://localhost:9999/ and the agent card is available at
http://localhost:9999/.well-known/agent-card.json.
"""

import os

import uvicorn
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from agent_framework import Agent
from agent_framework.a2a import A2AExecutor
from agent_framework.foundry import FoundryChatClient
from azure.identity import AzureCliCredential, ChainedTokenCredential, DefaultAzureCredential
from dotenv import load_dotenv
from starlette.applications import Starlette

load_dotenv()

HOST = os.getenv("A2A_SPECIALIST_HOST", "0.0.0.0")
PORT = int(os.getenv("A2A_SPECIALIST_PORT", "9999"))
PUBLIC_URL = os.getenv("A2A_SPECIALIST_PUBLIC_URL", f"http://localhost:{PORT}/")

IMMIGRATION_INSTRUCTIONS = """
You are an immigration information specialist supporting a travel-planning agent.
Explain likely visa categories, passport-validity considerations, common documents,
processing-time considerations, and questions a traveller should verify with the
official embassy or immigration authority.

Rules:
- State clearly that requirements depend on nationality, destination, purpose, and stay length.
- Ask for any missing facts needed to give a useful answer.
- Never claim to provide legal advice or guarantee approval.
- Never invent current laws, fees, or processing times. Flag facts that require official verification.
- Return a concise, structured briefing that another agent can incorporate into a trip plan.
""".strip()


def _foundry_client() -> FoundryChatClient:
    endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT", "")
    model = os.getenv("FOUNDRY_MODEL", "gpt-5.4")
    if not endpoint:
        raise ValueError("FOUNDRY_PROJECT_ENDPOINT is not configured.")

    credential = ChainedTokenCredential(
        AzureCliCredential(),
        DefaultAzureCredential(),
    )
    return FoundryChatClient(
        project_endpoint=endpoint,
        model=model,
        credential=credential,
    )


def build_immigration_agent() -> Agent:
    """Build the specialist agent hosted by this application."""
    return Agent(
        client=_foundry_client(),
        name="ImmigrationSpecialist",
        description="Provides cautious immigration and visa-planning briefings.",
        instructions=IMMIGRATION_INSTRUCTIONS,
    )


def build_a2a_application() -> Starlette:
    """Adapt the specialist Agent Framework agent to an A2A JSON-RPC server."""
    skill = AgentSkill(
        id="immigration_briefing",
        name="Immigration Briefing",
        description="Reviews visa and entry considerations for an international trip.",
        tags=["immigration", "visa", "travel", "entry requirements"],
        examples=[
            "What should an Indian citizen verify before a two-week holiday in Japan?",
            "Prepare an entry-document checklist for a Canadian travelling to France.",
        ],
    )
    card = AgentCard(
        name="Immigration Specialist",
        description="A remote specialist for visa and entry-planning guidance.",
        version="1.0.0",
        default_input_modes=["text"],
        default_output_modes=["text"],
        capabilities=AgentCapabilities(streaming=True),
        supported_interfaces=[
            AgentInterface(url=PUBLIC_URL, protocol_binding="JSONRPC"),
        ],
        skills=[skill],
    )
    handler = DefaultRequestHandler(
        agent_executor=A2AExecutor(build_immigration_agent(), stream=True),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    return Starlette(
        routes=[
            *create_agent_card_routes(card),
            *create_jsonrpc_routes(handler, "/"),
        ]
    )


app = build_a2a_application()


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)