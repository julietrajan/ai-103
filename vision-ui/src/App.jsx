import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''

async function parseApiResponse(response) {
  const raw = await response.text()
  if (!raw) {
    return { body: null, raw: '' }
  }

  try {
    return { body: JSON.parse(raw), raw }
  } catch {
    return { body: null, raw }
  }
}

function getApiErrorMessage(response, body, raw) {
  if (body?.detail) return body.detail
  if (body?.error) return body.error
  if (raw) return raw
  return `Request failed with status ${response.status}`
}

function App() {
  const [activeFeature, setActiveFeature] = useState('model')

  const [analyzeFile, setAnalyzeFile] = useState(null)
  const [analyzePreviewUrl, setAnalyzePreviewUrl] = useState('')
  const [analyzePrompt, setAnalyzePrompt] = useState(
    'Analyze this image and return a report with Summary, Key Details, Notable Risks, and Suggested Next Steps.'
  )
  const [analyzeLoading, setAnalyzeLoading] = useState(false)
  const [analyzeError, setAnalyzeError] = useState('')
  const [analyzeResult, setAnalyzeResult] = useState(null)

  const [chatFile, setChatFile] = useState(null)
  const [chatPreviewUrl, setChatPreviewUrl] = useState('')
  const [chatMessage, setChatMessage] = useState('Describe what is in this image and what actions you recommend.')
  const [chatLoading, setChatLoading] = useState(false)
  const [chatError, setChatError] = useState('')
  const [chatMessages, setChatMessages] = useState([])
  const [chatSessionId, setChatSessionId] = useState('')

  const [claimFiles, setClaimFiles] = useState([])
  const [claimPreviewUrl, setClaimPreviewUrl] = useState('')
  const [claimMessage, setClaimMessage] = useState('Summarize this claim.')
  const [claimLoading, setClaimLoading] = useState(false)
  const [claimError, setClaimError] = useState('')
  const [claimMessages, setClaimMessages] = useState([])
  const [claimSessionId, setClaimSessionId] = useState('')

  const [comicConcept, setComicConcept] = useState('What is Azure Event-Driven Architecture?')
  const [comicPanels, setComicPanels] = useState(4)
  const [comicLevel, setComicLevel] = useState('beginner')
  const [comicLoading, setComicLoading] = useState(false)
  const [comicError, setComicError] = useState('')
  const [comicResult, setComicResult] = useState(null)

  const [genericPrompt, setGenericPrompt] = useState(
    'Create a modern insurance claims operations center powered by AI agents, real-time analytics, document intelligence, and fraud detection dashboards.'
  )
  const [genericAudience, setGenericAudience] = useState('architects')
  const [genericStyle, setGenericStyle] = useState('clean enterprise concept art')
  const [genericLoading, setGenericLoading] = useState(false)
  const [genericError, setGenericError] = useState('')
  const [genericResult, setGenericResult] = useState(null)

  const [zoomImageUrl, setZoomImageUrl] = useState('')
  const [zoomImageAlt, setZoomImageAlt] = useState('Generated image preview')
  const [zoomLevel, setZoomLevel] = useState(1)

  useEffect(() => {
    if (!analyzeFile) {
      setAnalyzePreviewUrl('')
      return
    }

    const url = URL.createObjectURL(analyzeFile)
    setAnalyzePreviewUrl(url)

    return () => URL.revokeObjectURL(url)
  }, [analyzeFile])

  useEffect(() => {
    if (!chatFile) {
      setChatPreviewUrl('')
      return
    }

    const url = URL.createObjectURL(chatFile)
    setChatPreviewUrl(url)

    return () => URL.revokeObjectURL(url)
  }, [chatFile])

  useEffect(() => {
    const firstImageFile = claimFiles.find((file) => file.type?.startsWith('image/'))
    if (!firstImageFile) {
      setClaimPreviewUrl('')
      return
    }

    const url = URL.createObjectURL(firstImageFile)
    setClaimPreviewUrl(url)

    return () => URL.revokeObjectURL(url)
  }, [claimFiles])

  async function onAnalyzeSubmit(event) {
    event.preventDefault()
    setAnalyzeError('')
    setAnalyzeResult(null)

    if (!analyzeFile) {
      setAnalyzeError('Please select an image first.')
      return
    }

    const form = new FormData()
    form.append('file', analyzeFile)
    form.append('prompt', analyzePrompt)

    try {
      setAnalyzeLoading(true)
      const response = await fetch(`${API_BASE}/api/image/analyze`, {
        method: 'POST',
        body: form,
      })

      const { body, raw } = await parseApiResponse(response)
      if (!response.ok) {
        throw new Error(getApiErrorMessage(response, body, raw))
      }

      if (!body) {
        throw new Error('API returned an empty response body.')
      }

      setAnalyzeResult(body)
    } catch (err) {
      setAnalyzeError(err.message || 'Unexpected error')
    } finally {
      setAnalyzeLoading(false)
    }
  }

  async function onChatSubmit(event) {
    event.preventDefault()
    setChatError('')

    if (!chatMessage.trim()) {
      setChatError('Please enter a message.')
      return
    }

    const form = new FormData()
    form.append('message', chatMessage)
    if (chatFile) {
      form.append('file', chatFile)
    }
    if (chatSessionId) {
      form.append('sessionId', chatSessionId)
    }

    const userMessage = {
      role: 'user',
      content: chatMessage,
      imagePreviewUrl: chatPreviewUrl,
    }

    setChatMessages((existing) => [...existing, userMessage])

    try {
      setChatLoading(true)

      // Start streaming request
      const response = await fetch(`${API_BASE}/api/vision/chat/stream`, {
        method: 'POST',
        body: form,
      })

      const sessionHeader = response.headers.get('x-session-id')
      if (sessionHeader) {
        setChatSessionId(sessionHeader)
      }

      if (!response.ok || !response.body) {
        const body = await response.text()
        throw new Error(body || 'Request failed')
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let assistantContent = ''
      let sseBuffer = ''
      let streamCompleted = false

      // Add assistant placeholder message which we will update as tokens arrive
      setChatMessages((existing) => [
        ...existing,
        { role: 'assistant', content: '' },
      ])

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        sseBuffer += decoder.decode(value, { stream: true })
        const lines = sseBuffer.split('\n')
        sseBuffer = lines.pop() ?? ''

        for (const rawLine of lines) {
          const line = rawLine.trim()
          if (!line.startsWith('data:')) continue

          const data = line.slice(5).trim()
          if (!data) continue
          if (data === '[DONE]') {
            streamCompleted = true
            break
          }

          try {
            const parsed = JSON.parse(data)
            const delta = parsed?.choices?.[0]?.delta
            let token = delta?.content ?? ''

            if (Array.isArray(token)) {
              token = token
                .map((part) => part?.text ?? '')
                .filter(Boolean)
                .join('')
            }

            if (typeof token === 'string' && token.length > 0) {
              assistantContent += token

              // Update last assistant message incrementally.
              setChatMessages((existing) => {
                if (existing.length === 0) return existing
                const copy = [...existing]
                const last = copy[copy.length - 1]
                copy[copy.length - 1] = { ...last, content: assistantContent }
                return copy
              })
            }
          } catch {
            // Ignore non-JSON frames and keep consuming.
          }
        }

        if (streamCompleted) {
          try {
            await reader.cancel()
          } catch {
            // ignore cancel errors
          }
          break
        }
      }

      setChatMessage('')
      setChatFile(null)
    } catch (err) {
      setChatError(err.message || 'Unexpected error')
      setChatMessages((existing) => existing.slice(0, -1))
    } finally {
      setChatLoading(false)
    }
  }

  async function onComicSubmit(event) {
    event.preventDefault()
    setComicError('')
    setComicResult(null)

    if (!comicConcept.trim()) {
      setComicError('Please enter a concept to learn.')
      return
    }

    try {
      setComicLoading(true)
      const response = await fetch(`${API_BASE}/api/images/comic`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          concept: comicConcept,
          panelCount: Number(comicPanels),
          level: comicLevel,
        }),
      })

      const { body, raw } = await parseApiResponse(response)
      if (!response.ok) {
        throw new Error(getApiErrorMessage(response, body, raw))
      }

      if (!body) {
        throw new Error('API returned an empty response body.')
      }

      setComicResult(body)
    } catch (err) {
      setComicError(err.message || 'Unexpected error')
    } finally {
      setComicLoading(false)
    }
  }

  async function sendClaimMessage(messageOverride) {
    setClaimError('')

    const outgoingMessage = (messageOverride ?? claimMessage).trim()
    if (!outgoingMessage) {
      setClaimError('Please enter a claim question.')
      return
    }

    const form = new FormData()
    form.append('message', outgoingMessage)
    if (claimFiles.length > 0) {
      for (const file of claimFiles) {
        form.append('files', file)
      }
    }
    if (claimSessionId) {
      form.append('sessionId', claimSessionId)
    }

    const userMessage = {
      role: 'user',
      content: outgoingMessage,
      imagePreviewUrl: claimPreviewUrl,
      attachmentNames: claimFiles.map((file) => file.name),
    }

    setClaimMessages((existing) => [...existing, userMessage])

    try {
      setClaimLoading(true)
      const response = await fetch(`${API_BASE}/api/claims/understand`, {
        method: 'POST',
        body: form,
      })

      const { body, raw } = await parseApiResponse(response)
      if (!response.ok) {
        throw new Error(getApiErrorMessage(response, body, raw))
      }

      if (!body) {
        throw new Error('API returned an empty response body.')
      }

      if (body?.sessionId) {
        setClaimSessionId(body.sessionId)
      }

      const extractedPreview = body?.extractedContentPreview
      const assistantText = extractedPreview
        ? `${body.answerMarkdown}\n\n---\n\n### Content Understanding Extract (Preview)\n\n${extractedPreview}`
        : body.answerMarkdown

      setClaimMessages((existing) => [
        ...existing,
        {
          role: 'assistant',
          content: assistantText,
          model: body?.contentUnderstandingModel,
        },
      ])

      setClaimMessage('')
      setClaimFiles([])
    } catch (err) {
      setClaimError(err.message || 'Unexpected error')
      setClaimMessages((existing) => existing.slice(0, -1))
    } finally {
      setClaimLoading(false)
    }
  }

  async function onClaimSubmit(event) {
    event.preventDefault()
    await sendClaimMessage()
  }

  async function onClaimPresetClick(message) {
    setClaimMessage(message)
    await sendClaimMessage(message)
  }

  async function onGenericSubmit(event) {
    event.preventDefault()
    setGenericError('')
    setGenericResult(null)

    if (!genericPrompt.trim()) {
      setGenericError('Please enter what image you want to generate.')
      return
    }

    try {
      setGenericLoading(true)
      const response = await fetch(`${API_BASE}/api/images/generic`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          prompt: genericPrompt,
          audience: genericAudience,
          style: genericStyle,
        }),
      })

      const { body, raw } = await parseApiResponse(response)
      if (!response.ok) {
        throw new Error(getApiErrorMessage(response, body, raw))
      }

      if (!body) {
        throw new Error('API returned an empty response body.')
      }

      setGenericResult(body)
    } catch (err) {
      setGenericError(err.message || 'Unexpected error')
    } finally {
      setGenericLoading(false)
    }
  }

  function openZoomViewer(imageUrl, imageAlt) {
    if (!imageUrl) {
      return
    }

    setZoomImageUrl(imageUrl)
    setZoomImageAlt(imageAlt || 'Generated image preview')
    setZoomLevel(1)
  }

  function closeZoomViewer() {
    setZoomImageUrl('')
    setZoomImageAlt('Generated image preview')
    setZoomLevel(1)
  }

  function zoomIn() {
    setZoomLevel((existing) => Math.min(existing + 0.25, 3))
  }

  function zoomOut() {
    setZoomLevel((existing) => Math.max(existing - 0.25, 0.5))
  }

  function resetZoom() {
    setZoomLevel(1)
  }

  return (
    <div className="page">
      <header className="hero">
        <p className="eyebrow">Azure Foundry Vision Experiences</p>
        <h1>Choose a vision workflow and run it with your model.</h1>
        <p className="subtitle">
          The browser sends files to ASP.NET Core. The API authenticates with Default
          Azure Credentials and calls Azure Foundry.
        </p>
      </header>

      <section className="feature-cards">
        <button
          type="button"
          className={`feature-card ${activeFeature === 'model' ? 'active' : ''}`}
          onClick={() => setActiveFeature('model')}
        >
          <h2>Vision capable model</h2>
          <p>Upload once and get a structured analysis response.</p>
        </button>

        <button
          type="button"
          className={`feature-card ${activeFeature === 'chat' ? 'active' : ''}`}
          onClick={() => setActiveFeature('chat')}
        >
          <h2># Develop a vision-based chat app</h2>
          <p>Send multi-part user messages with text and image using Chat Completions.</p>
        </button>

        <button
          type="button"
          className={`feature-card ${activeFeature === 'claim' ? 'active' : ''}`}
          onClick={() => setActiveFeature('claim')}
        >
          <h2>Insurance Claim Processing (Content Understanding)</h2>
          <p>Upload claim artifacts and run adjuster-focused claim understanding prompts.</p>
        </button>

        <button
          type="button"
          className={`feature-card ${activeFeature === 'comic' ? 'active' : ''}`}
          onClick={() => setActiveFeature('comic')}
        >
          <h2>Generate images with AI</h2>
          <p>Create a comic that simplifies a concept using gpt-image-2.</p>
        </button>

        <button
          type="button"
          className={`feature-card ${activeFeature === 'generic' ? 'active' : ''}`}
          onClick={() => setActiveFeature('generic')}
        >
          <h2>Generate architecture visuals</h2>
          <p>Create modern non-comic AI architecture images for solution design.</p>
        </button>

      </section>

      {activeFeature === 'model' && (
        <main className="layout">
          <section className="card input-card">
            <h2>Input</h2>
            <form className="form" onSubmit={onAnalyzeSubmit}>
              <label className="label">
                Image file
                <input
                  type="file"
                  accept="image/*"
                  onChange={(event) => setAnalyzeFile(event.target.files?.[0] ?? null)}
                />
              </label>

              <label className="label">
                Prompt
                <textarea
                  rows={6}
                  value={analyzePrompt}
                  onChange={(event) => setAnalyzePrompt(event.target.value)}
                />
              </label>

              <button className="cta" disabled={analyzeLoading} type="submit">
                {analyzeLoading ? 'Analyzing...' : 'Analyze Image'}
              </button>
            </form>

            {analyzePreviewUrl && (
              <div className="preview-wrap">
                <p>Preview</p>
                <img src={analyzePreviewUrl} alt="Selected image preview" className="preview" />
              </div>
            )}
          </section>

          <section className="card output-card">
            <div className="output-header">
              <h2>Analysis</h2>
              {analyzeResult?.model && <span className="pill">{analyzeResult.model}</span>}
            </div>

            {analyzeError && <div className="error">{analyzeError}</div>}

            {!analyzeError && !analyzeResult && !analyzeLoading && (
              <p className="empty">Your formatted model response will appear here.</p>
            )}

            {analyzeResult?.markdown && (
              <article className="markdown">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{analyzeResult.markdown}</ReactMarkdown>
              </article>
            )}
          </section>
        </main>
      )}

      {activeFeature === 'chat' && (
        <main className="chat-layout-single">
          <section className="card chat-shell">
            <div className="output-header">
              <h2>Vision Chat</h2>
              {chatSessionId && <span className="pill small">session: {chatSessionId.slice(0, 8)}</span>}
            </div>

            {chatMessages.length === 0 && !chatLoading && (
              <p className="empty">Start with text + an image. Follow-ups can be text only.</p>
            )}

            <div className="messages">
              {chatMessages.map((message, index) => (
                <article
                  key={`${message.role}-${index}`}
                  className={`message-bubble ${message.role === 'assistant' ? 'assistant' : 'user'}`}
                >
                  <div className="message-meta">
                    <span>{message.role === 'assistant' ? 'Assistant' : 'You'}</span>
                    {message.model && <span className="pill small">{message.model}</span>}
                  </div>
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                  {message.imagePreviewUrl && (
                    <img
                      src={message.imagePreviewUrl}
                      alt="Message attachment"
                      className="message-image"
                    />
                  )}
                </article>
              ))}
            </div>

            <form className="form chat-composer" onSubmit={onChatSubmit}>
              {chatError && <div className="error">{chatError}</div>}

              <label className="label">
                Message
                <textarea
                  rows={3}
                  value={chatMessage}
                  onChange={(event) => setChatMessage(event.target.value)}
                />
              </label>

              <label className="label">
                Image (optional for follow-up)
                <input
                  type="file"
                  accept="image/*"
                  onChange={(event) => setChatFile(event.target.files?.[0] ?? null)}
                />
              </label>

              {chatPreviewUrl && (
                <div className="preview-wrap compact">
                  <p>Current image</p>
                  <img src={chatPreviewUrl} alt="Current chat image" className="preview" />
                </div>
              )}

              <button className="cta" disabled={chatLoading} type="submit">
                {chatLoading ? 'Sending...' : 'Send'}
              </button>
            </form>
          </section>
        </main>
      )}

      {activeFeature === 'comic' && (
        <main className="layout">
          <section className="card input-card">
            <h2>Comic Input</h2>
            <form className="form" onSubmit={onComicSubmit}>
              <label className="label">
                What concept are you planning to learn?
                <textarea
                  rows={4}
                  value={comicConcept}
                  onChange={(event) => setComicConcept(event.target.value)}
                />
              </label>

              <label className="label">
                Number of comic panels
                <input
                  type="number"
                  min={1}
                  max={12}
                  value={comicPanels}
                  onChange={(event) => setComicPanels(event.target.value)}
                />
              </label>

              <label className="label">
                Level
                <select value={comicLevel} onChange={(event) => setComicLevel(event.target.value)}>
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </label>

              <button className="cta" disabled={comicLoading} type="submit">
                {comicLoading ? 'Generating Comic...' : 'Generate Comic'}
              </button>
            </form>
          </section>

          <section className="card output-card">
            <div className="output-header">
              <h2>Generated Comic</h2>
              {comicResult?.model && <span className="pill">{comicResult.model}</span>}
            </div>

            {comicError && <div className="error">{comicError}</div>}

            {!comicError && !comicResult && !comicLoading && (
              <p className="empty">Your generated educational comic will appear here.</p>
            )}

            {comicResult?.imageDataUrl && (
              <div className="comic-result">
                <button
                  type="button"
                  className="image-open-button"
                  onClick={() => openZoomViewer(comicResult.imageDataUrl, 'Generated educational comic')}
                >
                  <img src={comicResult.imageDataUrl} alt="Generated educational comic" className="comic-image" />
                </button>
                <p className="image-hint">Click image to enlarge and zoom.</p>
                <details>
                  <summary>Prompt used</summary>
                  <pre>{comicResult.promptUsed}</pre>
                </details>
              </div>
            )}
          </section>
        </main>
      )}

      {activeFeature === 'generic' && (
        <main className="layout">
          <section className="card input-card">
            <h2>Generic Image Input</h2>
            <form className="form" onSubmit={onGenericSubmit}>
              <label className="label">
                Describe the scene
                <textarea
                  rows={5}
                  value={genericPrompt}
                  onChange={(event) => setGenericPrompt(event.target.value)}
                />
              </label>

              <label className="label">
                Primary audience
                <select value={genericAudience} onChange={(event) => setGenericAudience(event.target.value)}>
                  <option value="architects">Architects</option>
                  <option value="engineering teams">Engineering teams</option>
                  <option value="business stakeholders">Business stakeholders</option>
                </select>
              </label>

              <label className="label">
                Style guidance (optional)
                <input
                  type="text"
                  value={genericStyle}
                  onChange={(event) => setGenericStyle(event.target.value)}
                />
              </label>

              <button className="cta" disabled={genericLoading} type="submit">
                {genericLoading ? 'Generating Image...' : 'Generate Generic Image'}
              </button>
            </form>
          </section>

          <section className="card output-card">
            <div className="output-header">
              <h2>Generated Image</h2>
              {genericResult?.model && <span className="pill">{genericResult.model}</span>}
            </div>

            {genericError && <div className="error">{genericError}</div>}

            {!genericError && !genericResult && !genericLoading && (
              <p className="empty">Your generated architecture-focused image will appear here.</p>
            )}

            {genericResult?.imageDataUrl && (
              <div className="comic-result">
                <button
                  type="button"
                  className="image-open-button"
                  onClick={() => openZoomViewer(genericResult.imageDataUrl, 'Generated architecture visual')}
                >
                  <img src={genericResult.imageDataUrl} alt="Generated architecture visual" className="comic-image" />
                </button>
                <p className="image-hint">Click image to enlarge and zoom.</p>
                <details>
                  <summary>Prompt used</summary>
                  <pre>{genericResult.promptUsed}</pre>
                </details>
              </div>
            )}
          </section>
        </main>
      )}

      {activeFeature === 'claim' && (
        <main className="layout">
          <section className="card input-card">
            <h2>Claim Input</h2>

            <div className="claim-guide">
              <h3>Customer submits</h3>
              <ul>
                <li>Claim form (PDF)</li>
                <li>Accident photos</li>
                <li>Repair estimate</li>
                <li>Driver statement</li>
                <li>Police report</li>
              </ul>

              <h3>Content Understanding</h3>
              <ul>
                <li>Identifies claim number</li>
                <li>Recognizes accident damage</li>
                <li>Determines document types</li>
                <li>Extracts key entities</li>
                <li>Generates structured business information</li>
              </ul>
            </div>

            <form className="form" onSubmit={onClaimSubmit}>
              <label className="label">
                Upload claim artifacts
                <input
                  type="file"
                  accept="image/*,.pdf"
                  multiple
                  onChange={(event) => setClaimFiles(Array.from(event.target.files ?? []))}
                />
              </label>

              {claimFiles.length > 0 && !claimPreviewUrl && (
                <div className="file-chip-row">
                  {claimFiles.map((file) => (
                    <p key={file.name} className="file-chip">Attached document: {file.name}</p>
                  ))}
                </div>
              )}

              <label className="label">
                Ask
                <textarea
                  rows={3}
                  value={claimMessage}
                  onChange={(event) => setClaimMessage(event.target.value)}
                />
              </label>

              <div className="preset-buttons">
                <button
                  type="button"
                  className="subtle-btn"
                  disabled={claimLoading}
                  onClick={() => onClaimPresetClick('Summarize this claim.')}
                >
                  Summarize this claim.
                </button>
                <button
                  type="button"
                  className="subtle-btn"
                  disabled={claimLoading}
                  onClick={() => onClaimPresetClick('What are the key damages identified?')}
                >
                  What are the key damages identified?
                </button>
                <button
                  type="button"
                  className="subtle-btn"
                  disabled={claimLoading}
                  onClick={() => onClaimPresetClick('What information would an insurance adjuster need to review?')}
                >
                  What information would an insurance adjuster need to review?
                </button>
              </div>

              <button className="cta" disabled={claimLoading} type="submit">
                {claimLoading ? 'Processing Claim...' : 'Run Claim Understanding'}
              </button>
            </form>

            {claimPreviewUrl && (
              <div className="preview-wrap compact">
                <p>Current image artifact</p>
                <img src={claimPreviewUrl} alt="Current claim image" className="preview" />
              </div>
            )}
          </section>

          <section className="card output-card">
            <div className="output-header">
              <h2>Claim Understanding Output</h2>
              {claimSessionId && <span className="pill small">session: {claimSessionId.slice(0, 8)}</span>}
            </div>

            {claimError && <div className="error">{claimError}</div>}

            {!claimError && claimMessages.length === 0 && !claimLoading && (
              <p className="empty">Upload a claim artifact, then ask one of the guided insurance questions.</p>
            )}

            <div className="messages">
              {claimMessages.map((message, index) => (
                <article
                  key={`claim-${message.role}-${index}`}
                  className={`message-bubble ${message.role === 'assistant' ? 'assistant' : 'user'}`}
                >
                  <div className="message-meta">
                    <span>{message.role === 'assistant' ? 'Assistant' : 'You'}</span>
                  </div>
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                  {message.imagePreviewUrl && (
                    <img
                      src={message.imagePreviewUrl}
                      alt="Claim attachment"
                      className="message-image"
                    />
                  )}
                  {message.attachmentNames?.length > 0 && !message.imagePreviewUrl && (
                    <div className="file-chip-row">
                      {message.attachmentNames.map((name) => (
                        <p key={name} className="file-chip">Attached document: {name}</p>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>
          </section>
        </main>
      )}

      {zoomImageUrl && (
        <div
          className="zoom-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="Image zoom viewer"
          onClick={closeZoomViewer}
        >
          <div className="zoom-content" onClick={(event) => event.stopPropagation()}>
            <div className="zoom-toolbar">
              <button type="button" className="zoom-btn" onClick={zoomOut}>-</button>
              <span className="zoom-level">{Math.round(zoomLevel * 100)}%</span>
              <button type="button" className="zoom-btn" onClick={zoomIn}>+</button>
              <button type="button" className="zoom-btn" onClick={resetZoom}>Reset</button>
              <button type="button" className="zoom-btn" onClick={closeZoomViewer}>Close</button>
            </div>

            <div className="zoom-frame">
              <img
                src={zoomImageUrl}
                alt={zoomImageAlt}
                className="zoom-image"
                style={{ transform: `scale(${zoomLevel})` }}
              />
            </div>
          </div>
        </div>
      )}

    </div>
  )
}

export default App
