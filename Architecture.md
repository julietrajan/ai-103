# Architecture

## Purpose and scope

The application demonstrates five Azure-backed vision workflows: image analysis,
multimodal chat, insurance claim understanding, educational comic generation, and
architecture image generation. `vision-ui` is the browser client; `vision-api`
owns Azure authentication, model requests, document extraction, and session files.
This document describes the implementation as it exists, not a proposed design.

See [API.md](API.md) for backend contracts and configuration and [UI.md](UI.md)
for frontend behavior and development.

The repository also contains `streamlit-app`, a standalone Python Computer Vision
demo. It is not part of the React-to-ASP.NET request path described here.

## System context

```mermaid
flowchart LR
    User["User"] --> UI["vision-ui<br/>React SPA"]
    UI -->|"HTTP: multipart forms or JSON"| API["vision-api<br/>ASP.NET Core controllers"]
    API -->|"Markdown, JSON, images, or SSE"| UI
    API --> Credential["DefaultAzureCredential"]
    Credential --> Entra["Microsoft Entra ID"]
    API -->|"Bearer token: image analysis"| Responses["Azure Foundry<br/>Responses API"]
    API -->|"Bearer token: chat and claim answers"| Chat["Azure Foundry<br/>Chat Completions API"]
    API -->|"Bearer token: image generation"| Images["Azure Foundry<br/>Images API"]
    API -->|"Bearer token: extract and poll"| Documents["Azure Document Intelligence"]
    API --> Disk[("Local sessions directory")]
```

Azure credentials stay in the API process. The browser does not acquire Azure
tokens or call the model endpoints directly. Azure service authentication is
separate from application access control: no visitor authentication or
authorization middleware is configured.

## Application structure

| Area | Responsibility | Main files |
| --- | --- | --- |
| API composition | Options, dependency injection, CORS, HTTPS redirection, development OpenAPI | `vision-api/Program.cs` |
| Image workflows | Responses-based analysis and prompt-based image generation | `Controllers/ImageController.cs` |
| Vision conversation | JSON and streaming Chat Completions requests with saved history | `Controllers/VisionChatController.cs` |
| Claim workflow | Artifact extraction, cached grounding text, claim answers | `Controllers/ClaimsController.cs` |
| Session access | Read saved history and uploaded files | `Controllers/SessionsController.cs` |
| Shared services | Disk persistence, document extraction, response parsing, MIME mapping | `vision-api/Services/` |
| API contracts | Request/response records and Azure settings | `vision-api/Models/` |
| Browser application | All five workflows, requests, local state, Markdown and image display | `vision-ui/src/App.jsx` |
| Browser entry and styles | React mounting, global styles, responsive layouts | `src/main.jsx`, `src/index.css`, `src/App.css` |
| Development integration | React plugin and `/api` reverse proxy | `vision-ui/vite.config.js` |

The backend targets .NET 10 and uses controllers rather than minimal API handlers.
Azure calls use a named `HttpClient` (`foundry`) and hand-built REST payloads;
`Azure.Identity` supplies credentials. The frontend uses React 19, Vite 8, native
`fetch`, `react-markdown`, and `remark-gfm`. There is no client router, global
state library, database, queue, or separate worker.

## Workflow routing

| Workflow | UI request | Upstream processing | Persistence |
| --- | --- | --- | --- |
| Image analysis | `POST /api/image/analyze` | Image data URL and prompt to Responses | None |
| Vision chat | `POST /api/vision/chat/stream` | Entire saved conversation to streaming Chat Completions | Uploads and history |
| Claim understanding | `POST /api/claims/understand` | Document extraction, then grounded Chat Completions | Uploads, extraction context, history |
| Educational comic | `POST /api/images/comic` | Server-built comic prompt to Images | None |
| Architecture visual | `POST /api/images/generic` | Server-built non-comic prompt to Images | None |

The API also exposes non-streaming vision chat and session read endpoints that
the current UI does not use.

### Vision conversation

```mermaid
sequenceDiagram
    participant UI as Browser
    participant API as VisionChatController
    participant Store as SessionStore
    participant Model as Chat Completions
    UI->>API: Multipart message, optional file and sessionId
    API->>Store: Save upload and user turn
    API->>Store: Load history and convert saved images to data URLs
    API->>Model: Full conversation, stream=true
    Model-->>API: SSE data frames
    API-->>UI: x-session-id and forwarded SSE frames
    UI->>UI: Decode deltas and render Markdown incrementally
    API->>Store: Save assistant output after upstream EOF
```

The streaming controller forwards upstream frames without translating them into
a custom event schema. Its final history parser expects JSON rather than an SSE
transcript, so streaming history can contain raw SSE instead of clean assistant
text. A successful streamed display is therefore not a guarantee of clean
persisted assistant history.

### Claim understanding

```mermaid
flowchart TD
    Request["Question and optional artifacts"] --> Uploaded{"New artifacts?"}
    Uploaded -->|Yes| Save["Save each artifact locally"]
    Save --> Extract["Document Intelligence analyze<br/>and operation polling"]
    Extract --> Combine["Combine Markdown under artifact headings"]
    Combine --> Cache["Replace saved claim extraction context"]
    Uploaded -->|No| Load["Load existing claim extraction context"]
    Load --> Exists{"Context available?"}
    Exists -->|No| Error["400: upload an artifact first"]
    Exists -->|Yes| Ground["Ground question in extracted content"]
    Cache --> Ground
    Ground --> Answer["Chat Completions: answer, evidence,<br/>and missing information"]
    Answer --> History["Save question and answer to history"]
    History --> Result["Return Markdown, extraction preview,<br/>session ID, model, and timestamp"]
```

Despite the UI and service naming, extraction calls the **Document Intelligence**
`documentintelligence/documentModels/...:analyze` REST API, defaulting to
`prebuilt-layout`. It extracts text/Markdown; it does not define a custom claim
entity schema. New uploads replace the cached extraction set rather than append
to it. Follow-ups reuse that text, but previous conversation turns are not sent
to the claim-answer model.

## State and data lifecycle

Browser state is held in `App` hooks. Chat and claims have separate session IDs.
Switching feature cards preserves state while the page remains mounted; refreshing
loses the IDs and displayed results because there is no browser persistence or
history restoration.

Server state lives under `Path.Combine(AppContext.BaseDirectory, "sessions")`:

```text
sessions/
  <sessionId>/
    history.json
    claim-context.json
    images/
      <generated-file-id>.<original-extension>
```

`claim-context.json` exists for claim extraction; `images/` can contain PDFs as
well as images. Analysis uploads are processed in memory, and generated images
are returned to the browser without being saved by the API.

The session store has no expiry, deletion endpoint, per-session locking, or
distributed coordination. Files survive process restarts only when the hosting
filesystem survives. Multiple instances do not share state automatically.

## Runtime and deployment boundaries

During development, Vite proxies `/api` to `http://localhost:5280`. The API launch
profiles also provide HTTPS at `https://localhost:7067`. OpenAPI JSON is mapped
only in Development, normally at `/openapi/v1.json`; no Swagger UI is configured.

Production requires separate static hosting for the Vite build and hosting for
the API, or a reverse proxy joining the two. The API does not serve the React
build. `VITE_API_BASE_URL` is compiled into frontend assets; the checked-in
production value points to localhost and must be overridden for remote hosting.
See [UI.md](UI.md#production-build-and-hosting).

Before exposing this demonstration publicly, account for the current boundaries:

- CORS allows every origin, header, and method; it is not access control.
- Session IDs are caller-supplied lookup keys, not authenticated ownership.
- Uploaded artifacts and extracted claim text remain on disk without a retention
  policy; no application-level encryption is implemented.
- Only single-image analysis has explicit image MIME and 10 MiB size checks.
  Chat and claim uploads do not share those controller-level checks.
- Requests wait for Azure processing; claim polling is bounded, but there is no
  background job API, general retry policy, or conversation truncation.

These are implementation constraints, not capabilities supplied by deployment
configuration.
