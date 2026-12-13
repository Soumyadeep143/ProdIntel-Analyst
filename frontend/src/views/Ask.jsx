import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import Markdown from '../lib/markdown.jsx'
import { Badge, Banner, Card, CardHeader, EmptyState, ErrorState, Skeleton, Spinner } from '../components/ui.jsx'
import { ms, relativeTime, sourceLabel, truncate } from '../lib/format.js'

const SUGGESTIONS = [
  'What are the top recurring complaints this quarter?',
  'Which accounts are at risk of churning, and why?',
  'What shipped in the latest release and what is still open?',
  'Where do billing and usage numbers disagree?',
]

function highlight(text, terms) {
  if (!text) return text
  const unique = [...new Set((terms || []).filter((term) => term && term.length > 3))]
  if (!unique.length) return text
  const pattern = new RegExp(`(${unique.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
  const parts = text.split(pattern)
  return parts.map((part, index) =>
    unique.some((term) => term.toLowerCase() === part.toLowerCase())
      ? <mark className="hit" key={index}>{part}</mark>
      : <React.Fragment key={index}>{part}</React.Fragment>,
  )
}

export default function Ask({ sessionId, onNewSession, sourceTypes, notify, onOpenDocument }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [pending, setPending] = useState(false)
  const [uploadedOnly, setUploadedOnly] = useState(false)
  const [sourceType, setSourceType] = useState('')
  const [selectedCitation, setSelectedCitation] = useState(null)
  const [sourceDetail, setSourceDetail] = useState(null)
  const [sourceLoading, setSourceLoading] = useState(false)
  const [sourceError, setSourceError] = useState(null)
  const [history, setHistory] = useState([])
  const [historyError, setHistoryError] = useState(null)
  const endRef = useRef(null)
  const textareaRef = useRef(null)

  const loadHistory = useCallback(async () => {
    try {
      const data = await api.history({ limit: 8, session_id: sessionId })
      setHistory(data.items || [])
      setHistoryError(null)
    } catch (err) {
      setHistoryError(err)
    }
  }, [sessionId])

  useEffect(() => { loadHistory() }, [loadHistory])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, pending])

  const openCitation = useCallback(async (citation) => {
    setSelectedCitation(citation)
    setSourceDetail(null)
    setSourceError(null)
    setSourceLoading(true)
    try {
      setSourceDetail(await api.document(citation.id))
    } catch (err) {
      setSourceError(err)
    } finally {
      setSourceLoading(false)
    }
  }, [])

  const ask = useCallback(async (question) => {
    const text = (question ?? input).trim()
    if (!text || pending) return
    setInput('')
    setMessages((prev) => [...prev, { role: 'user', text, at: new Date().toISOString() }])
    setPending(true)
    try {
      const result = await api.query({
        question: text,
        session_id: sessionId,
        uploaded_only: uploadedOnly,
        source_type: sourceType || null,
      })
      setMessages((prev) => [...prev, {
        role: 'assistant',
        status: result.status,
        text: result.answer,
        message: result.message,
        citations: result.citations || [],
        model: result.model,
        latency: result.latency_ms,
        usage: result.usage,
        at: new Date().toISOString(),
      }])
      if (result.citations?.length) openCitation(result.citations[0])
    } catch (err) {
      const citations = err.payload?.citations || []
      setMessages((prev) => [...prev, {
        role: 'assistant',
        status: 'error',
        text: null,
        error: { code: err.code, message: err.message },
        citations,
        at: new Date().toISOString(),
      }])
      if (citations.length) openCitation(citations[0])
      notify(err.message, 'error')
    } finally {
      setPending(false)
      loadHistory()
      textareaRef.current?.focus()
    }
  }, [input, pending, sessionId, uploadedOnly, sourceType, notify, openCitation, loadHistory])

  const onKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      ask()
    }
  }

  const copyAnswer = async (text) => {
    try {
      await navigator.clipboard.writeText(text)
      notify('Answer copied to the clipboard.', 'success')
    } catch {
      notify('The browser blocked clipboard access.', 'error')
    }
  }

  const activeCitations = useMemo(() => {
    const last = [...messages].reverse().find((message) => message.role === 'assistant' && message.citations?.length)
    return last?.citations || []
  }, [messages])

  return (
    <div className="ask-layout">
      <Card style={{ overflow: 'hidden' }}>
        <CardHeader
          title="Ask the knowledge base"
          subtitle={`Session ${sessionId}`}
          icon="ask"
          actions={
            <button type="button" className="btn btn-ghost btn-sm" onClick={onNewSession}>
              <Icon name="refresh" size={13} /> New session
            </button>
          }
        />
        <div className="thread">
          {messages.length === 0 ? (
            <div className="stack" style={{ gap: 14 }}>
              <EmptyState icon="search" title="Ask a question about your product evidence">
                Answers come only from indexed documents, and every claim is cited. Nothing is generated
                from outside the knowledge base.
              </EmptyState>
              <div className="suggestions">
                {SUGGESTIONS.map((suggestion) => (
                  <button type="button" className="suggestion" key={suggestion} onClick={() => ask(suggestion)}>
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {messages.map((message, index) => {
            if (message.role === 'user') {
              return (
                <div className="msg msg-user" key={`u-${index}`}>
                  <div className="msg-bubble-user">{message.text}</div>
                </div>
              )
            }
            return (
              <div className="msg msg-assistant fade-up" key={`a-${index}`}>
                <div className="msg-head">
                  <Icon name="zap" size={12} />
                  <span>Analyst</span>
                  <span>·</span>
                  <span>{relativeTime(message.at)}</span>
                </div>
                <div className="msg-body">
                  {message.status === 'ok' ? (
                    <>
                      <Markdown text={message.text} />
                      <div className="msg-meta">
                        <span>{message.model}</span>
                        <span>·</span>
                        <span>{ms(message.latency)}</span>
                        {message.usage?.total_tokens ? (<><span>·</span><span>{message.usage.total_tokens} tokens</span></>) : null}
                        <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 'auto' }} onClick={() => copyAnswer(message.text)}>
                          <Icon name="copy" size={12} /> Copy
                        </button>
                      </div>
                      {message.citations.length ? (
                        <div className="cite-chips">
                          {message.citations.map((citation) => (
                            <button
                              type="button"
                              key={citation.id}
                              className={`cite-chip ${selectedCitation?.id === citation.id ? 'active' : ''}`}
                              onClick={() => openCitation(citation)}
                              title={citation.title}
                            >
                              <Icon name="file" size={11} />
                              <span>{citation.id}</span>
                              <Badge>{sourceLabel(citation.source_type)}</Badge>
                            </button>
                          ))}
                        </div>
                      ) : null}
                    </>
                  ) : null}

                  {message.status === 'no_evidence' ? (
                    <Banner tone="warn" icon="info">
                      <strong>No evidence found.</strong> {message.message || 'Nothing in the knowledge base matches that question.'}
                    </Banner>
                  ) : null}

                  {message.status === 'error' ? (
                    <div className="stack" style={{ gap: 10 }}>
                      <Banner tone="danger" icon="alert">
                        <strong>The model could not answer ({message.error.code}).</strong> {message.error.message}
                        <div className="tiny faint" style={{ marginTop: 4 }}>
                          Evidence was still retrieved, so you can read the sources below.
                        </div>
                      </Banner>
                      {message.citations.length ? (
                        <div className="cite-chips">
                          {message.citations.map((citation) => (
                            <button
                              type="button"
                              key={citation.id}
                              className={`cite-chip ${selectedCitation?.id === citation.id ? 'active' : ''}`}
                              onClick={() => openCitation(citation)}
                            >
                              <Icon name="file" size={11} />
                              <span>{citation.id}</span>
                            </button>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            )
          })}

          {pending ? (
            <div className="msg msg-assistant">
              <div className="msg-head"><Spinner size={12} /><span>Retrieving evidence and writing the answer</span></div>
              <div className="msg-body stack" style={{ gap: 8 }}>
                <Skeleton width="92%" />
                <Skeleton width="78%" />
                <Skeleton width="64%" />
              </div>
            </div>
          ) : null}
          <div ref={endRef} />
        </div>

        <div className="composer">
          <div className="composer-row">
            <textarea
              ref={textareaRef}
              className="textarea"
              placeholder="Ask about complaints, churn risk, releases, billing...  (Enter to send, Shift+Enter for a new line)"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={onKeyDown}
              rows={2}
              aria-label="Your question"
            />
            <button type="button" className="btn btn-primary" onClick={() => ask()} disabled={pending || !input.trim()}>
              {pending ? <Spinner /> : <Icon name="send" size={14} />}
              Ask
            </button>
          </div>
          <div className="composer-controls">
            <button
              type="button"
              className={`chip-toggle ${uploadedOnly ? 'on' : ''}`}
              onClick={() => setUploadedOnly((value) => !value)}
              aria-pressed={uploadedOnly}
            >
              <Icon name={uploadedOnly ? 'check' : 'layers'} size={12} />
              Uploaded documents only
            </button>
            <select
              className="select"
              style={{ maxWidth: 190, height: 28, padding: '0 28px 0 10px', fontSize: 12 }}
              value={sourceType}
              onChange={(event) => setSourceType(event.target.value)}
              aria-label="Filter by source type"
            >
              <option value="">Any source type</option>
              {(sourceTypes || []).map((item) => (
                <option key={item.source_type} value={item.source_type}>
                  {sourceLabel(item.source_type)} ({item.count})
                </option>
              ))}
            </select>
            {activeCitations.length ? <span className="tiny faint">{activeCitations.length} sources in the last answer</span> : null}
          </div>
        </div>
      </Card>

      <div className="source-panel">
        <Card>
          <CardHeader
            title="Source preview"
            subtitle={selectedCitation ? sourceLabel(selectedCitation.source_type) : 'Pick a citation'}
            icon="file"
            actions={selectedCitation ? (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onOpenDocument(selectedCitation.id)}>
                <Icon name="external" size={12} /> Open
              </button>
            ) : null}
          />
          <div className="card-body">
            {!selectedCitation ? (
              <EmptyState icon="file" title="No source selected">
                Citations under an answer open here with the exact passage the answer used.
              </EmptyState>
            ) : sourceLoading ? (
              <div className="stack" style={{ gap: 10 }}>
                <Skeleton width="70%" height={14} />
                <Skeleton height={120} />
                <Skeleton width="50%" />
              </div>
            ) : sourceError ? (
              <ErrorState title="Could not load the document" message={sourceError.message} code={sourceError.code} />
            ) : sourceDetail ? (
              <div className="stack" style={{ gap: 12 }}>
                <div className="stack" style={{ gap: 6 }}>
                  <span className="source-title">{sourceDetail.title}</span>
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                    <Badge mono tone="accent">{sourceDetail.id}</Badge>
                    <Badge tone="info">{sourceLabel(sourceDetail.source_type)}</Badge>
                    <Badge tone={sourceDetail.dataset === 'sample' ? 'warn' : 'default'}>
                      {sourceDetail.dataset === 'sample' ? 'Sample data' : 'Uploaded'}
                    </Badge>
                  </div>
                </div>
                <div className="source-text">{highlight(sourceDetail.body, selectedCitation.matched_terms)}</div>
                <dl className="source-meta">
                  <dt>Matched</dt>
                  <dd>{selectedCitation.matched_terms?.length ? selectedCitation.matched_terms.join(', ') : 'semantic match'}</dd>
                  <dt>Chunks</dt>
                  <dd>{sourceDetail.chunk_count} · passage {(selectedCitation.chunk_index ?? 0) + 1}</dd>
                  <dt>Created</dt>
                  <dd>{relativeTime(sourceDetail.created_at)}</dd>
                  <dt>Author</dt>
                  <dd>{sourceDetail.author || '—'}</dd>
                </dl>
                {sourceDetail.related?.length ? (
                  <div className="stack" style={{ gap: 6 }}>
                    <span className="tiny faint">Linked documents</span>
                    <div className="cite-chips">
                      {sourceDetail.related.map((related) => (
                        <button
                          type="button"
                          key={related.id}
                          className="cite-chip"
                          onClick={() => openCitation({ id: related.id, source_type: related.source_type, title: related.title, matched_terms: [] })}
                        >
                          <Icon name="file" size={11} />
                          <span>{related.id}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Search history"
            subtitle="Questions from this session"
            icon="clock"
            actions={<button type="button" className="btn btn-ghost btn-sm" onClick={loadHistory} aria-label="Reload history"><Icon name="refresh" size={12} /></button>}
          />
          <div className="card-body">
            {historyError ? (
              <ErrorState title="History unavailable" message={historyError.message} onRetry={loadHistory} />
            ) : history.length ? (
              <div className="stack" style={{ gap: 4 }}>
                {history.map((item) => (
                  <button
                    type="button"
                    key={item.id}
                    className="health-row"
                    style={{ background: 'none', border: 'none', textAlign: 'left', width: '100%', cursor: 'pointer', padding: '9px 0' }}
                    onClick={() => ask(item.question)}
                    title="Ask again"
                  >
                    <span className="label" style={{ minWidth: 0, flex: 1, color: 'var(--text)' }}>{truncate(item.question, 54)}</span>
                    <span className="value tiny faint">{relativeTime(item.ts)}</span>
                  </button>
                ))}
              </div>
            ) : (
              <EmptyState icon="clock" title="No history in this session" />
            )}
          </div>
        </Card>
      </div>
    </div>
  )
}
