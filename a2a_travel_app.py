"""Application 2: travel coordinator that delegates to Application 1 over A2A.

Run Application 1 first, then run:
    streamlit run a2a_travel_app.py
"""

import asyncio
import os

import streamlit as st
from agent_framework import Agent
from agent_framework.a2a import A2AAgent
from agent_framework.foundry import FoundryChatClient
from azure.identity import AzureCliCredential, ChainedTokenCredential, DefaultAzureCredential
from dotenv import load_dotenv

load_dotenv()

A2A_SPECIALIST_URL = os.getenv("A2A_SPECIALIST_URL", "http://localhost:9999/")

COORDINATOR_INSTRUCTIONS = """
You are a travel coordinator who creates practical international travel plans.
You have an ImmigrationSpecialist tool representing an independent remote agent.

For every international travel request:
1. Call ImmigrationSpecialist through its tool exactly once, passing the traveller's
   nationality, destination, purpose, dates, and stay length when known.
2. Combine its briefing with your destination, itinerary, budget, and transport advice.
3. Put the delegated information under an 'Immigration specialist (A2A)' heading.
4. Preserve uncertainty and official-verification warnings from the specialist.

If essential traveller details are missing, ask one focused clarifying question first.
Do not invent live prices, immigration rules, or availability.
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


async def coordinate_trip(user_message: str) -> str:
    """Run the coordinator while its remote A2A specialist connection is open."""
    async with A2AAgent(
        name="ImmigrationSpecialist",
        description="Remote immigration specialist reached using the A2A protocol.",
        url=A2A_SPECIALIST_URL,
        timeout=120.0,
    ) as specialist:
        specialist_tool = specialist.as_tool(
            name="ImmigrationSpecialist",
            description=(
                "Ask the remote immigration agent for visa, passport, entry-document, "
                "and official-verification considerations for a proposed trip."
            ),
            arg_name="trip_details",
            arg_description="Traveller nationality, destination, purpose, dates, and stay length.",
        )
        coordinator = Agent(
            client=_foundry_client(),
            name="TravelCoordinator",
            description="Plans trips and delegates immigration analysis over A2A.",
            instructions=COORDINATOR_INSTRUCTIONS,
            tools=[specialist_tool],
        )
        response = await coordinator.run(user_message)
        return str(response)


def run_coordinator(user_message: str) -> str:
    """Bridge Streamlit's synchronous execution to the async agents."""
    return asyncio.run(coordinate_trip(user_message))


st.set_page_config(page_title="A2A Travel Coordinator", page_icon="🤝", layout="wide")
st.title("🤝 A2A Travel Coordinator")
st.caption("Travel Coordinator → A2A protocol → Immigration Specialist")
st.info(
    "This UI is Application 2. It uses a local coordinator agent that delegates "
    "immigration analysis to the independent agent in Application 1 over A2A."
)

with st.sidebar:
    st.subheader("A2A connection")
    st.code(A2A_SPECIALIST_URL, language="text")
    st.markdown("Agent card: " + A2A_SPECIALIST_URL.rstrip("/") + "/.well-known/agent-card.json")
    if st.button("Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

if prompt := st.chat_input(
    "Example: I am an Indian citizen planning a 7-day holiday in Japan in April"
):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Coordinator is consulting the specialist over A2A…"):
                answer = run_coordinator(prompt)
            st.markdown(answer)
            st.session_state.messages.append({"role": "assistant", "content": answer})
        except Exception as exc:
            st.error(
                "A2A request failed. Confirm Application 1 is running at "
                f"{A2A_SPECIALIST_URL}. Details: {type(exc).__name__}: {exc}"
            )