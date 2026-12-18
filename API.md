# vision-api

## Overview

`vision-api` is an ASP.NET Core controller application targeting `net10.0`.
It accepts browser uploads and prompts, authenticates to Azure through
`DefaultAzureCredential`, calls Azure REST endpoints, and stores chat/claim
sessions locally.

See [Architecture.md](Architecture.md) for the system design and [UI.md](UI.md)
for the browser client.

## Run locally

Prerequisites: .NET 10 SDK, an Azure identity available to
`DefaultAzureCredential`, accessible Azure resources, and deployed models matching
the configured deployment names. The identity needs appropriate data-plane
permissions on the model and Document Intelligence resources; subscription
management permissions alone are not sufficient.

For Azure CLI-based local credentials, sign in with `az login`, then start:

```sh
dotnet run --project vision-api/vision-api.csproj --launch-profile http
```

The HTTP profile listens at `http://localhost:5280` in Development. For HTTPS:

```sh
dotnet dev-certs https --trust
dotnet run --project vision-api/vision-api.csproj --launch-profile https
```

Trust support is platform-dependent. The HTTPS profile includes
`https://localhost:7067` and HTTP port 5280. HTTPS redirection is enabled in the
pipeline, so use a trusted HTTPS endpoint when that profile redirects requests.

Development exposes OpenAPI JSON at `/openapi/v1.json`. There is no Swagger UI or
health endpoint. The checked-in `vision-api.http` still requests the template's
`/weatherforecast/` route; that route is not implemented.

## Configuration and Azure authentication

Settings are bound from `AzureAI` in `appsettings.json` and the
environment-specific settings file. Standard ASP.NET Core environment variables
can override them, using double underscores, for example
`AzureAI__ResponsesEndpoint`.

| Setting | Default or fallback | Purpose |
| --- | --- | --- |
| `ResponsesEndpoint` | Resource-specific URL in checked-in settings | Full Responses URL for image analysis |
| `ChatCompletionsEndpoint` | Replace `/responses` in `ResponsesEndpoint` with `/chat/completions` if empty | Full chat URL |
| `ImagesEndpoint` | Replace `/responses` in `ResponsesEndpoint` with `/images/generations` if empty | Full image-generation URL |
| `ContentUnderstandingEndpoint` | Derived resource origin if empty | Document Intelligence resource base URL |
| `ContentUnderstandingModelId` | `prebuilt-layout` | Document extraction model |
| `ContentUnderstandingApiVersion` | `2024-11-30` | Document Intelligence API version |
| `Model` | `gpt-5.4` | Responses model/deployment; fallback for empty `ChatModel` |
| `ChatModel` | `gpt-5.4` | Chat and claim-answer model/deployment |
| `ImageModel` | `gpt-image-2` | Image-generation model/deployment |
| `Scope` | `https://cognitiveservices.azure.com/.default` | Entra token scope; runtime fallback applies when null |

Example overrides with placeholder resources:

```sh
export AzureAI__ResponsesEndpoint="https://<resource>.services.ai.azure.com/openai/v1/responses"
export AzureAI__ChatCompletionsEndpoint="https://<resource>.services.ai.azure.com/openai/v1/chat/completions"
export AzureAI__ImagesEndpoint="https://<resource>.services.ai.azure.com/openai/v1/images/generations"
export AzureAI__ContentUnderstandingEndpoint="https://<document-resource>.cognitiveservices.azure.com"
```

Document endpoint derivation takes the first configured endpoint in this order:
Responses, Chat Completions, Images. It discards the path and changes a
`.services.ai.azure.com` host suffix to `.cognitiveservices.azure.com`. Configure
the Document Intelligence endpoint explicitly if it is a separate resource.
Chat and image fallback derivation is string replacement, not service discovery;
explicit full URLs avoid assumptions about endpoint layout.

The singleton `DefaultAzureCredential` allows interactive browser credentials in
addition to its normal credential chain. In Azure hosting, a configured managed
identity can supply tokens. No API key setting is used. This authenticates the
server to Azure, not callers to this API.

## HTTP conventions

All application routes are under `/api`. JSON fields use ASP.NET Core's default
camel casing; timestamps are UTC date-time strings. Multipart requests use the
field names shown below. Let the HTTP client set the multipart boundary.

Validation errors explicitly returned by controllers commonly have
`{"error":"..."}`. Framework model-binding errors can instead return validation
Problem Details. Upstream/configuration errors use Problem Details with fields
such as `title`, `status`, and `detail`.

| Method | Route | Request | Success |
| --- | --- | --- | --- |
| POST | `/api/image/analyze` | Multipart | Analysis JSON |
| POST | `/api/vision/chat` | Multipart | Reply JSON |
| POST | `/api/vision/chat/stream` | Multipart | `text/event-stream` |
| POST | `/api/claims/understand` | Multipart | Claim answer JSON |
| POST | `/api/images/comic` | JSON | Generated-image JSON |
| POST | `/api/images/generic` | JSON | Generated-image JSON |
| GET | `/api/sessions/{sessionId}/history` | None | Turn array |
| GET | `/api/sessions/{sessionId}/images/{imageName}` | None | File bytes |

### POST `/api/image/analyze`

Multipart fields:

| Field | Required | Behavior |
| --- | --- | --- |
| `file` | Yes | Nonempty upload; declared MIME must begin with `image/`; maximum 10 MiB |
| `prompt` | No | Blank uses a report prompt with Summary, Key Details, Notable Risks, and Suggested Next Steps |

The image is encoded as a data URL and sent to the Responses API as
`input_image` alongside `input_text`. It is not persisted.

```sh
curl http://localhost:5280/api/image/analyze \
  -F "file=@./photo.jpg;type=image/jpeg" \
  -F "prompt=Describe the image and notable risks."
```

Success shape:

```json
{
  "markdown": "## Summary\n...",
  "model": "gpt-5.4",
  "createdAtUtc": "2026-12-18T00:00:00Z"
}
```

Invalid uploads return 400; missing endpoint or model returns 500. Missing model
text is replaced with `No text returned by model.`.

### POST `/api/vision/chat`

Multipart fields: required nonblank `message`, optional `file`, optional
`sessionId`. A missing/blank session ID creates a GUID in `N` format. A file is
optional even for the first message; this controller has no explicit image MIME
or 10 MiB validation.

The API saves the upload and user turn before calling Azure, then builds a Chat
Completions request from the entire saved history. Saved PNG, JPEG, and GIF files
are embedded as data URLs. Other saved extensions become document-description
text rather than image input.

```json
{
  "reply": "The image shows...",
  "model": "gpt-5.4",
  "createdAtUtc": "2026-12-18T00:00:00Z",
  "sessionId": "0123456789abcdef0123456789abcdef"
}
```

Reuse `sessionId` for follow-ups. A failed upstream request can still leave the
user turn and upload on disk.

### POST `/api/vision/chat/stream`

Uses the same fields, session behavior, and full-history construction as
non-streaming chat, but sets upstream `stream: true` and `temperature: 0.2`.
On success the response is `text/event-stream`; `x-session-id` carries the
session ID and is exposed by CORS.

```sh
curl -N -D - http://localhost:5280/api/vision/chat/stream \
  -F "message=Describe this image." \
  -F "file=@./photo.jpg;type=image/jpeg"
```

The body forwards the upstream Chat Completions SSE stream, for example:

```text
data: {"choices":[{"delta":{"content":"The image"}}]}

data: {"choices":[{"delta":{"content":" shows..."}}]}

data: [DONE]
```

Clients must buffer partial lines across network chunks and read text from
`choices[0].delta.content`. Content may be a string or an array of text parts.
This is a streamed POST response, not an `EventSource` GET endpoint.

The API flushes each received chunk and saves the assistant turn after upstream
EOF. The persistence parser does not decode SSE deltas; when JSON parsing fails,
it saves the raw transcript. Cancellation or disconnection can prevent the final
assistant save.

### POST `/api/claims/understand`

Multipart fields:

| Field | Required | Behavior |
| --- | --- | --- |
| `message` | Yes | Nonblank claim question |
| `files` | For initial extraction | Repeated field for multiple artifacts |
| `file` | No | Single-file alternative when the `files` collection is absent/empty |
| `sessionId` | No | Creates a session when blank; reuse for text-only follow-ups |

At least one usable artifact or previously saved extraction context is needed.
When a nonempty `files` collection is supplied, it takes precedence over `file`;
zero-length artifacts are filtered out. There are no controller-level file type,
count, or size limits here; framework and host limits still apply.

```sh
curl http://localhost:5280/api/claims/understand \
  -F "message=Summarize this claim." \
  -F "files=@./claim.pdf;type=application/pdf" \
  -F "files=@./damage.jpg;type=image/jpeg"
```

Artifacts are saved and processed sequentially. `ContentUnderstandingService`
calls Document Intelligence with `outputContentFormat=markdown`, follows
`operation-location`, and polls up to 30 times, delaying one second after each
nonterminal result. Network request time is additional. Immediate extraction
responses are also supported.

Extracted content is combined under `# Artifact: <filename>` headings and saved.
New artifacts replace the previous cached context. Without uploads, the stored
context is reused; missing context returns 400.

The chat model receives the extracted text and current question, with
instructions to use only that text and produce Answer, Evidence from extracted
content, and Missing information for adjuster review sections. It does not receive
the prior conversation, although successful question/answer turns are saved.
These are prompt instructions, not a validated structured claim schema.

```json
{
  "sessionId": "0123456789abcdef0123456789abcdef",
  "answerMarkdown": "## Answer\n...",
  "extractedContentPreview": "# Artifact: claim.pdf\n\n...",
  "contentUnderstandingModel": "prebuilt-layout",
  "createdAtUtc": "2026-12-18T00:00:00Z"
}
```

The preview contains up to 800 characters plus `...` when truncated. Extraction
failure returns 502. A later answer-generation failure can leave successfully
extracted context available for another request.

### POST `/api/images/comic`

```json
{
  "concept": "Event-driven architecture",
  "panelCount": 4,
  "level": "beginner"
}
```

`concept` must be nonblank. `panelCount` is clamped to 1-12; blank `level`
defaults to `beginner`. The controller constructs a prompt asking for exactly
that many panels in one educational comic image. It requests `1024x1024` from
the Images API; panel layout and caption accuracy are model-generated, not
validated by the server.

### POST `/api/images/generic`

```json
{
  "prompt": "An insurance claims operations center with AI agents",
  "audience": "architects",
  "style": "clean enterprise concept art"
}
```

`prompt` must be nonblank. Missing/blank `audience` defaults to `architects`;
missing/blank `style` defaults to `clean enterprise concept art`. The controller
adds enterprise architecture guidance and instructions to avoid comic panels,
speech bubbles, and cartoon styling, then requests one `1024x1024` image.

Both generation endpoints return:

```json
{
  "imageDataUrl": "data:image/png;base64,...",
  "promptUsed": "The complete server-expanded prompt...",
  "model": "gpt-image-2",
  "createdAtUtc": "2026-12-18T00:00:00Z"
}
```

Despite the field name, `imageDataUrl` can contain an upstream image URL instead
of a data URL. The parser reads the first `data` item, preferring `b64_json` to
`url`. Missing image content returns 502. Generation does not create a session.

### GET `/api/sessions/{sessionId}/history`

Returns the saved chat/claim turns:

```json
[
  {
    "role": "user",
    "text": "Describe this image.",
    "imageUrl": "/api/sessions/0123456789abcdef0123456789abcdef/images/example.jpg"
  },
  {
    "role": "assistant",
    "text": "The image shows...",
    "imageUrl": null
  }
]
```

Unknown sessions return an empty array, not 404. Read/deserialization failures
also return an empty array in the current store implementation. Streaming
assistant text can contain raw SSE as described above.

### GET `/api/sessions/{sessionId}/images/{imageName}`

Returns uploaded file bytes or 404 when the file is absent. Extension-based MIME
mapping supports `.png`, `.jpg`, `.jpeg`, and `.gif`; everything else is
`application/octet-stream`, including PDFs. There is no session ownership check.

## Service collaboration and storage

```mermaid
flowchart TD
    Program["Program.cs: DI and pipeline"] --> Controllers["Image, VisionChat, Claims,<br/>Sessions controllers"]
    Controllers --> Options["AzureAiOptions"]
    Controllers --> Credential["TokenCredential"]
    Controllers --> HTTP["Named HttpClient: foundry"]
    Controllers --> Store["SessionStore"]
    Controllers --> Parser["ResponseParsing"]
    Controllers --> CU["ContentUnderstandingService"]
    CU --> HTTP
    CU --> Credential
    CU --> Options
    Store --> Disk[("AppContext.BaseDirectory/sessions")]
```

`SessionStore` writes indented JSON with default .NET serialization, so on-disk
record fields use names such as `Role`, `Text`, and `ImageUrl`, while HTTP output
uses camel casing. Claim context stores `ExtractedContent`,
`ContentUnderstandingModel`, and `UpdatedAtUtc`. Upload names are generated GUIDs
with the original extension. There is no database, expiry, cleanup endpoint, or
write synchronization.

## Errors and operational limits

Foundry HTTP failures generally preserve the upstream status in Problem Details;
caught `HttpRequestException` network failures return 503. Some network details
include DNS resolution information. Credential, filesystem, and other uncaught
exceptions follow framework handling rather than a custom error contract.
Errors after streaming has begun cannot be assumed to have a JSON response body.

CORS allows any origin, method, and header. The API has no caller authentication,
authorization, rate limiter, or configured upload-retention policy. The 10 MiB
analysis limit is not a global upload policy. Sessions are local to the API's
application base directory and require writable, persistent storage when hosted.

To build without making model requests:

```sh
dotnet build vision-api/vision-api.csproj
```

No automated test project for `vision-api` is present.
