# Two-agent A2A demo

This demo contains two independent applications and two different agent implementations:

1. **Immigration Specialist** — an Agent Framework agent hosted as an A2A JSON-RPC service by `a2a_immigration_app.py`.
2. **Travel Coordinator** — an Agent Framework agent in `a2a_travel_app.py`. It treats the remote specialist as a tool and communicates with it exclusively through A2A.

## Architecture

```text
User
  |
  v
Application 2: Streamlit Travel Coordinator (localhost:8501)
  |
  | A2A JSON-RPC + agent card discovery
  v
Application 1: Immigration Specialist (localhost:9999)
  |
  v
Microsoft Foundry model
```

The coordinator also uses the configured Microsoft Foundry model to synthesize the specialist's response into the final travel plan.

## Configuration

The existing `.env` values are used:

```text
FOUNDRY_PROJECT_ENDPOINT=https://<resource>.services.ai.azure.com/api/projects/<project>
FOUNDRY_MODEL=<deployed-model-name>
```

Optional settings:

```text
A2A_SPECIALIST_HOST=0.0.0.0
A2A_SPECIALIST_PORT=9999
A2A_SPECIALIST_PUBLIC_URL=http://localhost:9999/
A2A_SPECIALIST_URL=http://localhost:9999/
```

## Run locally

Install dependencies from `requirements.txt`, then use two terminals.

Terminal 1:

```powershell
python a2a_immigration_app.py
```

Terminal 2:

```powershell
streamlit run a2a_travel_app.py
```

Open `http://localhost:8501` and submit a request containing nationality, destination, purpose, dates, and trip length.

To confirm A2A discovery, open `http://localhost:9999/.well-known/agent-card.json`.