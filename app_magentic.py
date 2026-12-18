"""Run: python -m streamlit run app_magentic.py"""

import asyncio

from agent_framework.exceptions import AgentFrameworkException
from azure.core.exceptions import AzureError
from openai import OpenAIError
import streamlit as st

from magentic_travel import (
    MAX_TASK_LENGTH,
    RUN_TIMEOUT_SECONDS,
    SPECIALISTS,
    DemoStep,
    foundry_settings,
    run_magentic,
)


EXAMPLES = [
    "Plan a 3-day Kyoto trip for one person under USD 600 excluding flights, "
    "with temples and food; revise the activities if the estimated cost is too high.",
    "Compare Prague and Vienna for a 3-day cultural trip under EUR 450 excluding flights, "
    "choose the better fit, and produce an itinerary with a checked budget.",
    "Plan 4 days in Singapore for two adults and two children under SGD 1800 excluding flights, "
    "balancing child-friendly activities, rest breaks, and affordable food.",
]


def clear_result() -> None:
    st.session_state.pop("magentic_result", None)


def render_step(step: DemoStep) -> None:
    if step.kind in ("plan", "replan"):
        label = "Manager's initial task plan" if step.kind == "plan" else "Manager replanned"
        with st.expander(label, expanded=step.kind == "replan"):
            st.markdown(step.text)
    elif step.kind == "routing":
        st.info(f"Manager selected **{step.speaker}**\n\n{step.text}")
    elif step.kind == "participant":
        with st.chat_message("assistant"):
            st.markdown(f"**{step.speaker}**")
            st.markdown(step.text)
    else:
        st.caption(step.text)


def main() -> None:
    st.set_page_config(page_title="Magentic Travel Planner", layout="wide")
    st.title("Magentic Travel Planner")
    st.caption("Microsoft Agent Framework | MagenticBuilder | Existing Azure Foundry project")
    st.info(
        "**Sequential:** fixed pipeline. **This workspace's group chat:** fixed speaker rotation. "
        "**Magentic:** a manager plans the task, chooses specialists dynamically, checks progress, "
        "and can replan or revisit a specialist before synthesizing the answer."
    )
    st.subheader("Manager + specialist team")
    for column, specialist in zip(st.columns(len(SPECIALISTS)), SPECIALISTS):
        with column:
            st.markdown(f"**{specialist.name}**")
            st.caption(specialist.description)
    with st.sidebar:
        st.header("Demo controls")
        rounds = st.slider(
            "Maximum coordination rounds", 3, 10, 6, on_change=clear_result
        )
        st.caption(
            f"Runtime limit: {RUN_TIMEOUT_SECONDS} seconds. Replanning is enabled, "
            "but occurs only when the manager detects a stall."
        )
        try:
            endpoint, model = foundry_settings()
            st.write(f"Model: `{model}`")
            st.code(endpoint, language=None)
        except ValueError as error:
            st.error(str(error))
        st.caption("Local authentication: az login")
        st.warning("Illustrative travel advice and estimated prices; no live search or bookings.")
    with st.expander("See the orchestration code"):
        st.code(
            "workflow = MagenticBuilder(\n"
            "    participants=[destination, itinerary, budget],\n"
            "    manager_agent=manager,\n"
            "    intermediate_output_from=[destination, itinerary, budget],\n"
            "    max_round_count=6,\n"
            "    max_stall_count=2,\n"
            "    max_reset_count=2,\n"
            ").build()\n\n"
            "async for event in workflow.run(task, stream=True):\n"
            "    # Display plan, routing, and completed specialist responses.\n"
            "    ...",
            language="python",
        )
    example = st.selectbox("Example request", EXAMPLES)
    if st.button("Use this example"):
        st.session_state["magentic_input"] = example
        clear_result()
    task = st.text_area(
        "Describe your trip and constraints",
        value=EXAMPLES[0],
        key="magentic_input",
        max_chars=MAX_TASK_LENGTH,
        height=120,
        on_change=clear_result,
    )
    run = st.button("Start Magentic planning", type="primary", disabled=not task.strip())
    if run:
        clear_result()
        with st.status("Manager is coordinating the team...", expanded=True) as status:
            try:
                result = asyncio.run(run_magentic(task, rounds, render_step))
            except TimeoutError:
                status.update(label="Runtime limit reached", state="error")
                st.error("Planning timed out. Shorten the request or try again; no final answer was saved.")
            except (ValueError, RuntimeError, AgentFrameworkException, AzureError, OpenAIError) as error:
                status.update(label="Magentic run failed", state="error")
                st.error("Planning failed. Check Foundry configuration, Azure sign-in, and model access.")
                st.exception(error)
            else:
                st.session_state["magentic_result"] = result
                status.update(
                    label="Planning complete" if result.satisfied else "Manager stopped before confirming completion",
                    state="complete" if result.satisfied else "error",
                )
    elif "magentic_result" in st.session_state:
        for step in st.session_state["magentic_result"].steps:
            render_step(step)
    if "magentic_result" in st.session_state:
        result = st.session_state["magentic_result"]
        if not result.satisfied:
            st.warning(
                "The manager stopped without confirming the request was satisfied, for example "
                "because an orchestration limit was reached. Treat this answer as partial."
            )
        st.subheader("Manager's final travel plan" if result.satisfied else "Manager output (incomplete)")
        st.markdown(result.final_text)
        st.caption(
            "Actual specialist order: "
            + " -> ".join(step.speaker for step in result.steps if step.kind == "participant")
        )


if __name__ == "__main__":
    main()
