# vision-ui

## Overview

`vision-ui` is a React 19 single-page application built with Vite 8. It presents
five feature cards and renders one workflow at a time. It communicates only with
`vision-api`; Azure authentication and model calls happen on the server.

See [Architecture.md](Architecture.md) for the overall design and [API.md](API.md)
for HTTP contracts.

## Source structure

| File | Responsibility |
| --- | --- |
| `vision-ui/index.html` | Browser HTML entry and root element |
| `vision-ui/src/main.jsx` | Mounts `App` in React `StrictMode` |
| `vision-ui/src/App.jsx` | All feature forms, hook state, fetch handlers, SSE parsing, output, and zoom viewer |
| `vision-ui/src/App.css` | Feature cards, forms, Markdown, conversations, image viewer, responsive layout |
| `vision-ui/src/index.css` | Global box sizing and page/root sizing |
| `vision-ui/vite.config.js` | React plugin and development API proxy |
| `vision-ui/eslint.config.js` | JavaScript, React Hooks, and React Refresh lint rules |
| `vision-ui/.env.production` | Production-mode API base URL |

There are no separate feature components, client-side routes, shared state
provider, authentication UI, or generated API client. Switching cards changes
`activeFeature`; it does not navigate to another URL.

```mermaid
flowchart TD
    Entry["main.jsx: StrictMode"] --> App["App"]
    App --> Cards["Feature selector"]
    Cards --> Analyze["model: Image analysis"]
    Cards --> Chat["chat: Vision chat"]
    Cards --> Claim["claim: Claim understanding"]
    Cards --> Comic["comic: Educational comic"]
    Cards --> Generic["generic: Architecture visual"]
    Analyze --> Markdown["ReactMarkdown and remark-gfm"]
    Chat --> Markdown
    Claim --> Markdown
    Comic --> Viewer["Shared image zoom viewer"]
    Generic --> Viewer
    App --> Fetch["Native fetch handlers"]
    Fetch --> API["vision-api"]
```

## Local development

Use Node.js 22.13+ on the Node 22 line, or Node.js 24+, with npm. These ranges
satisfy the locked Vite and ESLint engine requirements.

The repository currently splits dependency declarations: React, React DOM, and
Vite tooling are declared in `vision-ui/package.json`; `react-markdown` and
`remark-gfm`, imported by `App.jsx`, are declared in the repository-root
`package.json`. Install both sets from the repository root:

```sh
npm ci
npm --prefix vision-ui ci
npm --prefix vision-ui run dev
```

Start the API separately:

```sh
dotnet run --project vision-api/vision-api.csproj --launch-profile http
```

Open the address printed by Vite, normally `http://localhost:5173`. If no
`VITE_API_BASE_URL` is supplied, requests use relative `/api/...` URLs.
The development server proxies `/api` to `http://localhost:5280` with
`changeOrigin: true`.

To target a different API, set `VITE_API_BASE_URL` before starting Vite. Use an
origin or base path **without a trailing slash**, since handlers append
`/api/...`. An absolute API URL bypasses the development proxy and requires
working browser CORS and compatible HTTP/HTTPS schemes.

## Workflows and UI behavior

| Feature | Input | API integration | Output |
| --- | --- | --- | --- |
| Vision capable model | One image and editable report prompt | Multipart `POST /api/image/analyze` | Markdown report and model badge |
| Vision chat | Message, optional image, retained session ID | Multipart `POST /api/vision/chat/stream` | Incrementally rendered conversation and session badge |
| Insurance claim processing | Multiple images/PDFs or text-only follow-up | Multipart `POST /api/claims/understand` | Markdown answer plus extracted-content preview |
| Generate images with AI | Concept, panel count 1-12, audience level | JSON `POST /api/images/comic` | Comic image, model badge, expanded prompt |
| Generate architecture visuals | Scene, audience, optional style | JSON `POST /api/images/generic` | Non-comic image, model badge, expanded prompt |

### Image analysis

The default selected feature is `model`. Selecting a file creates a local
preview; submitting without a file displays an error. The initial prompt asks
for Summary, Key Details, Notable Risks, and Suggested Next Steps. Submission
clears the previous result, disables the submit button, and renders returned
`markdown` with GitHub-flavored Markdown support.

The picker accepts `image/*`, but the UI does not enforce a byte-size limit.
The API enforces the analysis endpoint's 10 MiB maximum.

### Vision chat

The composer requires a nonblank message. An image is suggested for the first
turn but is not required by the client or server. The UI appends the user message
optimistically and sends the current `sessionId` when available.

```mermaid
sequenceDiagram
    participant User
    participant App
    participant API
    User->>App: Submit message and optional image
    App->>App: Append user message and set loading
    App->>API: POST multipart chat/stream
    API-->>App: x-session-id and SSE body
    App->>App: Retain session ID and append assistant placeholder
    loop Incoming network chunks
        API-->>App: Partial SSE lines
        App->>App: Decode UTF-8, buffer lines, parse data frames
        App->>App: Append delta text to assistant Markdown
    end
    API-->>App: DONE marker or EOF
    App->>App: Clear message and selected file; stop loading
```

The stream reader buffers incomplete lines, ignores non-`data:` lines, and reads
`choices[0].delta.content` as a string or text-part array. It ignores malformed
JSON frames and cancels the reader when `[DONE]` arrives. There is no user-facing
stop button or reconnect/retry mechanism.

On failure, the UI shows an error and removes its most recent message. That
rollback is not synchronized with persisted API history and does not guarantee
removal of the optimistic user turn when an assistant placeholder already exists.

### Claim understanding

The file picker accepts multiple images and PDFs. Only the first selected image
gets a preview; when there is no image preview, attachment filenames are shown
as chips. All selected files are sent under repeated `files` fields.

Three preset buttons immediately submit questions to summarize the claim,
identify damages, or list information an adjuster needs. They use any currently
selected artifacts and the retained claim session ID.

After success, the UI stores `sessionId`, appends the answer, and adds a
`Content Understanding Extract (Preview)` section when extraction text is
returned. The message and selected files are cleared, allowing text-only
follow-ups against server-cached extraction. A follow-up without an initial
artifact/context is rejected by the API.

The guidance panel describes business goals, not a guaranteed extraction
contract. The backend uses Document Intelligence layout extraction and a
grounded model prompt rather than a typed claim-entity response.

### Image generation and zoom

Comic level options are beginner, intermediate, and advanced. Architecture
visual audiences are architects, engineering teams, and business stakeholders.
Generation requests clear their previous result and require a nonblank concept
or scene prompt.

Both result panels show the returned image and expandable `promptUsed` text.
Clicking the image opens the shared modal viewer at 100%. Controls adjust scale
in 25% steps from 50% to 300%, reset to 100%, or close the viewer. Clicking the
backdrop also closes it. The dialog has an accessible label and `aria-modal`,
but no Escape-key handler or focus trap is implemented.

## State, previews, and errors

Each workflow has separate input, loading, error, and result/conversation state
inside `App`. Chat and claims use independent session IDs. Card switching
preserves this state while `App` stays mounted. Nothing is saved to localStorage,
sessionStorage, or the URL, and the UI does not call the session history/image
read endpoints to restore conversations after refresh.

File previews use `URL.createObjectURL`, with effect cleanup calling
`URL.revokeObjectURL` when the selected file changes or the component unmounts.
Conversation attachment previews reuse those URLs; they are not durable image
references and can become unavailable after selection cleanup.

Non-streaming requests share response helpers: read the body as text, attempt
JSON parsing, then choose error text from `detail`, `error`, raw body, or HTTP
status. Empty successful bodies are treated as errors. Chat streaming handles
HTTP failures separately and displays the raw error body.

Loading flags disable each workflow's submit/preset buttons. There is no global
request queue, automatic retry, request cancellation control, or client-side
Azure credential handling.

## Styling and responsiveness

The interface uses custom CSS, translucent cards, gradients, model/session pills,
and distinct user/assistant message bubbles. Most workflows use two columns;
vision chat uses a single conversation shell with a composer below it. Message
lists scroll within a height limit.

At viewport widths of 900px or less, feature cards and two-column layouts collapse
to one column and page padding decreases. Generated images use a scrollable,
fixed-overlay zoom viewer.

## Production build and hosting

```sh
npm --prefix vision-ui run build
npm --prefix vision-ui run preview
```

`build` outputs static assets to `vision-ui/dist`. `preview` is for checking a
build locally, not production hosting. The configured `/api` proxy belongs to
the development server; do not rely on it for preview or static deployment.

The checked-in `.env.production` sets
`VITE_API_BASE_URL=http://localhost:5280`. In a deployed browser, localhost means
the visitor's machine. Override it at build time with the deployed API origin:

```sh
VITE_API_BASE_URL=https://api.example.com npm --prefix vision-ui run build
```

For a same-origin reverse proxy that routes `/api` to the backend:

```sh
VITE_API_BASE_URL= npm --prefix vision-ui run build
```

Vite embeds this value during the build; changing server environment variables
after deployment does not rewrite existing assets. Never place secrets in
`VITE_` variables. Serve both UI and API over HTTPS in remote deployments to avoid
mixed-content blocking, and ensure the proxy forwards streaming responses without
buffering them.

Host the static build separately from the API or configure an external reverse
proxy; `vision-api` does not serve these assets. A standalone checkout containing
only `vision-ui` is also insufficient for its current Markdown imports because
those dependencies are declared at the repository root.

## Available checks

```sh
npm --prefix vision-ui run lint
npm --prefix vision-ui run build
```

No frontend test script or automated component/end-to-end test suite is present.
