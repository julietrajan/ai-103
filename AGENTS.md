# Agent development guidance

This project was built with the microsoft-foundry skill. Before working on or answering questions about Foundry agents, read the microsoft-foundry skill first. If you are in VS Code, read the vscode-microsoft-foundry skill first.

- Keep Azure credentials out of source control and use `AzureCliCredential` only for local development.
- Keep A2A boundaries explicit: remote-agent behavior belongs in the server application; the coordinator consumes it through `A2AAgent`.
- Preserve the independent startup and deployment lifecycle of each application.