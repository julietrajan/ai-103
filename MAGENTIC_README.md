# Magentic travel orchestration demo

Run alongside the existing group-chat and sequential examples:

```powershell
python -m streamlit run app_magentic.py
```

Reuses `FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_MODEL`, and local `az login`
authentication. No new Azure project, hosted deployment, or persistent remote
agent is created. Uses the installed Microsoft Agent Framework 1.0.1
orchestration API; the explicit dependency is included in `requirements.txt`.

## What to show

1. Select an example and click **Use this example**, or enter a travel request.
2. Click **Start Magentic planning**.
3. Expand the manager's initial task plan.
4. Watch manager routing decisions and each specialist's actual responses.
5. Show the final travel plan and the actual specialist order.
6. Try a different budget or destination constraint to compare the manager's
   decisions. Speaker order is model-driven, not guaranteed to change every run.

The manager coordinates `DestinationResearcher`, `ItineraryPlanner`, and
`BudgetAnalyst`. It may revisit a specialist, detect stalled progress, and
replan. The **manager**, not a fixed final specialist, synthesizes the answer.
Replanning events are displayed only when they actually happen.
The demo explicitly asks for a contribution from all three specialists so the
collaboration is visible; their speaking order is still chosen by the manager.

| Demo | Who controls the flow? |
|---|---|
| Sequential | A fixed destination -> itinerary -> budget pipeline |
| Existing group chat | A fixed round-robin speaker selection function |
| Magentic | An LLM manager using task and progress ledgers |

This distinction describes the workspace's particular group-chat example;
group chats in general can also use dynamic speaker selection.

## Boundaries

- Each run creates fresh agents and closes their clients afterward. Workflow
  state is not cached or shared across users or runs.
- Maximum coordination rounds: 3-10 (default 6); maximum runtime: 240 seconds.
  Stalls and replans are bounded too. These are coordination limits, not exact
  model-call or token budgets; planning and progress checks also use the model.
- If the manager stops without confirming task satisfaction, the UI labels the
  final synthesis as **partial**, not a successfully completed task.
- Specialist identity comes from actual workflow event metadata, never from a
  presumed speaking order. Completed responses are shown as they arrive.
- No live search, tools, bookings, or verified prices. Costs are illustrative.
- Prompts and team responses are sent to the configured Azure model. Use
  fictional demo requests, not personal travel details.
- `azd` is not required for this local Streamlit demo.

## Debug and test

Select **Debug Magentic Streamlit Demo** in VS Code and press **F5**. This starts
the Streamlit UI, not a hosted-agent/Agent Inspector server. It uses the same
Python 3.13 installation as the existing workspace debug tasks because the
workspace `.venv` is not populated with the demo dependencies.

```powershell
python -m unittest test_magentic_travel
```

[Microsoft Agent Framework Magentic documentation](https://learn.microsoft.com/agent-framework/workflows/orchestrations/magentic?pivots=programming-language-python)
