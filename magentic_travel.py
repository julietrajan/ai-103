"""Magentic travel team using the workspace's existing Foundry configuration."""

import asyncio
from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Literal

from agent_framework import Agent, AgentResponse, AgentResponseUpdate, Message, Workflow, WorkflowEvent
from agent_framework.foundry import FoundryChatClient
from agent_framework.orchestrations import (
    MagenticBuilder,
    MagenticOrchestratorEvent,
    MagenticOrchestratorEventType,
    MagenticProgressLedger,
)
from azure.identity import AzureCliCredential
from dotenv import load_dotenv


load_dotenv(Path(__file__).with_name(".env"))
MAX_TASK_LENGTH = 3000
RUN_TIMEOUT_SECONDS = 240


@dataclass(frozen=True)
class Specialist:
    name: str
    description: str
    instructions: str


SPECIALISTS = (
    Specialist(
        "DestinationResearcher",
        "Compares destinations and checks how well they match the travel constraints.",
        "You are a destination specialist. Follow the manager's current assignment, "
        "compare options or revise a recommendation as requested. Respect the user's "
        "duration, interests, and budget. Give 3-5 concise bullets, not a full itinerary. "
        "Use general knowledge, label assumptions, and do not claim live research.",
    ),
    Specialist(
        "ItineraryPlanner",
        "Designs or revises practical day-by-day itineraries and activity choices.",
        "You are an itinerary specialist. Follow the manager's current assignment and "
        "use the team's findings. Design or revise a compact day-by-day plan, respecting "
        "the user's duration and constraints. Cut or replace activities when requested. "
        "Keep your answer under 250 words. Do not claim bookings or live availability.",
    ),
    Specialist(
        "BudgetAnalyst",
        "Estimates costs, checks the budget, and proposes changes when a plan is too expensive.",
        "You are a travel budget specialist. Follow the manager's current assignment. "
        "Check the proposed plan against the user's budget and currency, show a compact "
        "cost breakdown, and identify specific tradeoffs or revisions when needed. "
        "Label costs as rough estimates, not live quotes. Keep your answer under 200 words.",
    ),
)

MANAGER_INSTRUCTIONS = (
    "You coordinate a small travel planning team using Magentic orchestration. "
    "Create a concise task plan, delegate work to relevant specialists, assess their "
    "responses, and dynamically decide the next speaker. You may revisit a specialist "
    "if a cost or itinerary needs revision; do not enforce a fixed speaking order. "
    "Delegate substantive work before producing the final answer. "
    "Stop when the user's constraints have been addressed, without unnecessary turns. "
    "Make reasonable assumptions instead of asking the user questions. All cost and "
    "availability information is illustrative, not live research. "
    "The final answer should be a concise travel recommendation with an itinerary, "
    "estimated budget, assumptions, and important tradeoffs or unresolved constraints."
)


@dataclass(frozen=True)
class DemoStep:
    kind: Literal["plan", "replan", "routing", "participant", "status"]
    speaker: str
    text: str


@dataclass(frozen=True)
class MagenticResult:
    steps: tuple[DemoStep, ...]
    final_text: str
    satisfied: bool


def foundry_settings() -> tuple[str, str]:
    endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
    model = os.environ.get("FOUNDRY_MODEL", "").strip()
    if not endpoint or not model:
        raise ValueError("Set FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_MODEL in the environment or .env.")
    return endpoint, model


def step_from_event(event: WorkflowEvent) -> DemoStep | None:
    if event.type == "magentic_orchestrator" and isinstance(event.data, MagenticOrchestratorEvent):
        data = event.data
        if isinstance(data.content, Message):
            if data.event_type == MagenticOrchestratorEventType.PLAN_CREATED:
                return DemoStep("plan", "MagenticManager", data.content.text)
            if data.event_type == MagenticOrchestratorEventType.REPLANNED:
                return DemoStep("replan", "MagenticManager", data.content.text)
        if isinstance(data.content, MagenticProgressLedger):
            ledger = data.content
            if ledger.is_request_satisfied.answer is True:
                return DemoStep("status", "MagenticManager", "Task satisfied; synthesizing the final answer.")
            return DemoStep(
                "routing",
                str(ledger.next_speaker.answer),
                str(ledger.instruction_or_question.answer),
            )
    if event.type == "intermediate" and isinstance(event.data, AgentResponse):
        if event.data.text.strip():
            return DemoStep(
                "participant",
                event.executor_id or event.data.agent_id or "Specialist",
                event.data.text,
            )
    return None


async def collect_run(
    workflow: Workflow,
    task: str,
    on_step: Callable[[DemoStep], None] | None = None,
) -> MagenticResult:
    steps: list[DemoStep] = []
    satisfied = False
    pending: list[AgentResponseUpdate] = []
    pending_speaker = ""
    pending_response_id: str | None = None

    def emit(step: DemoStep) -> None:
        steps.append(step)
        if on_step is not None:
            on_step(step)

    def flush_participant() -> None:
        if pending:
            response = AgentResponse.from_updates(pending)
            if response.text.strip():
                emit(DemoStep("participant", pending_speaker, response.text))
            pending.clear()

    stream = workflow.run(task, stream=True)
    async for event in stream:
        if event.type == "intermediate" and isinstance(event.data, AgentResponseUpdate):
            speaker = event.executor_id or event.data.agent_id or event.data.author_name or "Specialist"
            if (speaker, event.data.response_id) != (pending_speaker, pending_response_id):
                flush_participant()
            pending_speaker, pending_response_id = speaker, event.data.response_id
            pending.append(event.data)
            continue
        if event.type in ("magentic_orchestrator", "intermediate", "output"):
            flush_participant()
        if (
            event.type == "magentic_orchestrator"
            and isinstance(event.data, MagenticOrchestratorEvent)
            and isinstance(event.data.content, MagenticProgressLedger)
        ):
            satisfied = event.data.content.is_request_satisfied.answer is True
        step = step_from_event(event)
        if step is not None:
            emit(step)
    flush_participant()
    response = await stream.get_final_response()
    outputs = response.get_outputs()
    updates = [output for output in outputs if isinstance(output, AgentResponseUpdate)]
    final = None
    if updates and len(updates) == len(outputs):
        final = AgentResponse.from_updates(updates)
    elif len(outputs) == 1 and isinstance(outputs[0], AgentResponse):
        final = outputs[0]
    if final is None or not final.text.strip():
        raise RuntimeError("The Magentic manager did not return a final answer.")
    return MagenticResult(tuple(steps), final.text, satisfied)


async def run_magentic(
    task: str,
    max_rounds: int = 6,
    on_step: Callable[[DemoStep], None] | None = None,
) -> MagenticResult:
    if not task.strip() or len(task) > MAX_TASK_LENGTH:
        raise ValueError(f"Enter a travel request of 1-{MAX_TASK_LENGTH:,} characters.")
    if not 3 <= max_rounds <= 10:
        raise ValueError("Choose between 3 and 10 coordination rounds.")
    endpoint, model = foundry_settings()

    # Build fresh agents inside this run's event loop; do not cache state across users or runs.
    async with asyncio.timeout(RUN_TIMEOUT_SECONDS), AsyncExitStack() as stack:
        credential = stack.enter_context(AzureCliCredential(process_timeout=60))

        async def make_agent(name: str, description: str, instructions: str) -> Agent:
            agent = Agent(
                client=FoundryChatClient(
                    project_endpoint=endpoint, model=model, credential=credential
                ),
                name=name,
                description=description,
                instructions=instructions,
            )
            return await stack.enter_async_context(agent)

        participants = [
            await make_agent(item.name, item.description, item.instructions)
            for item in SPECIALISTS
        ]
        manager = await make_agent(
            "MagenticManager", "Plans, delegates, tracks progress, and synthesizes the final plan.",
            MANAGER_INSTRUCTIONS,
        )
        
        workflow = MagenticBuilder(
            participants=participants,
            manager_agent=manager,
            intermediate_output_from=participants,
            max_round_count=max_rounds,
            max_stall_count=2,
            max_reset_count=2,
        ).build()
        collaborative_task = (
            task.strip()
            + "\n\nTeam collaboration requirement: obtain actual contributions from "
            "DestinationResearcher, ItineraryPlanner, and BudgetAnalyst before finalizing. "
            "Choose their order dynamically and revisit them if needed. The manager's "
            "initial facts and plan do not count as specialist contributions."
        )
        return await collect_run(workflow, collaborative_task, on_step)
