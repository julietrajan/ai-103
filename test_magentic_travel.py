"""Offline tests: python -m unittest test_magentic_travel"""

from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from agent_framework import AgentResponse, AgentResponseUpdate, Content, Message, Workflow, WorkflowEvent
from agent_framework.orchestrations import (
    MagenticOrchestratorEvent,
    MagenticOrchestratorEventType,
    MagenticProgressLedger,
)
from streamlit.testing.v1 import AppTest

from magentic_travel import (
    MAX_TASK_LENGTH,
    DemoStep,
    MagenticResult,
    collect_run,
    run_magentic,
    step_from_event,
)


def progress(satisfied=False, speaker="BudgetAnalyst"):
    ledger = MagenticProgressLedger.from_dict(
        {
            key: {"answer": value, "reason": "Demo"}
            for key, value in {
                "is_request_satisfied": satisfied,
                "is_in_loop": False,
                "is_progress_being_made": True,
                "next_speaker": speaker,
                "instruction_or_question": "Check the budget.",
            }.items()
        }
    )
    return WorkflowEvent(
        "magentic_orchestrator",
        data=MagenticOrchestratorEvent(
            MagenticOrchestratorEventType.PROGRESS_LEDGER_UPDATED, ledger
        ),
    )


def answer(text):
    return AgentResponse(messages=[Message(role="assistant", contents=[text])])


class EventStream:
    def __init__(self, events, outputs):
        self.events = events
        self.outputs = outputs

    async def __aiter__(self):
        for event in self.events:
            yield event

    async def get_final_response(self):
        return SimpleNamespace(get_outputs=lambda: self.outputs)


class MagenticTravelTests(unittest.IsolatedAsyncioTestCase):
    async def test_streamed_chunks_form_one_contribution_per_turn_and_final_answer(self):
        def update(text, response_id):
            return AgentResponseUpdate(
                contents=[Content.from_text(text)], response_id=response_id, role="assistant"
            )

        events = [
            progress(speaker="BudgetAnalyst"),
            WorkflowEvent("intermediate", update("Estimated ", "turn-1"), executor_id="BudgetAnalyst"),
            WorkflowEvent("intermediate", update("cost.", "turn-1"), executor_id="BudgetAnalyst"),
            progress(speaker="BudgetAnalyst"),
            WorkflowEvent("intermediate", update("Revised cost.", "turn-2"), executor_id="BudgetAnalyst"),
            progress(satisfied=True),
        ]
        workflow = MagicMock(spec=Workflow)
        workflow.run.return_value = EventStream(
            events, [update("Final ", "final"), update("plan.", "final")]
        )
        result = await collect_run(workflow, "A fictional trip")
        self.assertEqual(
            [step.text for step in result.steps if step.kind == "participant"],
            ["Estimated cost.", "Revised cost."],
        )
        self.assertEqual(result.final_text, "Final plan.")

    async def test_dynamic_order_and_repeat_visits_use_actual_event_identity(self):
        names = ["BudgetAnalyst", "DestinationResearcher", "BudgetAnalyst"]
        events = []
        for name in names:
            events.extend(
                [
                    progress(speaker=name),
                    WorkflowEvent("intermediate", answer(f"{name} contribution"), executor_id=name),
                ]
            )
        events.append(progress(satisfied=True))
        workflow = MagicMock(spec=Workflow)
        workflow.run.return_value = EventStream(events, [answer("Final plan")])
        seen = []
        result = await collect_run(workflow, "A fictional trip", seen.append)
        self.assertEqual(
            [step.speaker for step in result.steps if step.kind == "participant"], names
        )
        self.assertEqual(
            [step.speaker for step in result.steps if step.kind == "routing"], names
        )
        self.assertEqual(tuple(seen), result.steps)
        self.assertEqual(result.final_text, "Final plan")
        self.assertTrue(result.satisfied)

    async def test_stopped_run_is_partial_and_missing_final_is_an_error(self):
        workflow = MagicMock(spec=Workflow)
        workflow.run.return_value = EventStream([progress()], [answer("Partial plan")])
        result = await collect_run(workflow, "Trip")
        self.assertFalse(result.satisfied)
        for outputs in ([], [answer("")], ["Unexpected output"]):
            with self.subTest(outputs=outputs), self.assertRaisesRegex(RuntimeError, "final answer"):
                workflow.run.return_value = EventStream([], outputs)
                await collect_run(workflow, "Trip")

    async def test_invalid_requests_never_create_agents(self):
        with patch("magentic_travel.FoundryChatClient") as factory:
            for task, rounds in (("", 6), ("  ", 6), ("x" * (MAX_TASK_LENGTH + 1), 6), ("Trip", 2), ("Trip", 11)):
                with self.subTest(length=len(task), rounds=rounds), self.assertRaises(ValueError):
                    await run_magentic(task, rounds)
            factory.assert_not_called()

    def test_initial_and_revised_plans_are_distinguished(self):
        for event_type, kind in (
            (MagenticOrchestratorEventType.PLAN_CREATED, "plan"),
            (MagenticOrchestratorEventType.REPLANNED, "replan"),
        ):
            with self.subTest(event_type=event_type):
                event = WorkflowEvent(
                    "magentic_orchestrator",
                    MagenticOrchestratorEvent(event_type, Message(role="assistant", contents=["Task plan"])),
                )
                self.assertEqual(
                    step_from_event(event), DemoStep(kind, "MagenticManager", "Task plan")
                )


class MagenticAppTests(unittest.TestCase):
    def test_partial_result_is_labeled_and_editing_clears_previous_answer(self):
        app = AppTest.from_file("app_magentic.py").run()
        partial = MagenticResult(
            (DemoStep("participant", "BudgetAnalyst", "Cost estimate"),),
            "A partial travel plan",
            False,
        )
        with patch("magentic_travel.run_magentic", new=AsyncMock(return_value=partial)):
            app.button[1].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("Treat this answer as partial" in warning.value for warning in app.warning))
        self.assertTrue(any(block.value == partial.final_text for block in app.markdown))
        app.text_area[0].set_value("A different trip").run()
        self.assertNotIn("magentic_result", app.session_state)
        self.assertFalse(any(block.value == partial.final_text for block in app.markdown))

    def test_timeout_does_not_leave_an_old_successful_answer(self):
        app = AppTest.from_file("app_magentic.py").run()
        completed = MagenticResult((), "Old final plan", True)
        with patch("magentic_travel.run_magentic", new=AsyncMock(return_value=completed)):
            app.button[1].click().run()
        with patch("magentic_travel.run_magentic", new=AsyncMock(side_effect=TimeoutError)):
            app.button[1].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertNotIn("magentic_result", app.session_state)
        self.assertTrue(any("timed out" in error.value for error in app.error))
        self.assertFalse(any(block.value == "Old final plan" for block in app.markdown))


if __name__ == "__main__":
    unittest.main()
