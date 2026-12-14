import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import Markdown from '../lib/markdown.jsx'
import { answerReport, reportFilename } from '../lib/report.js'
import { formatCoverage } from '../lib/coverage.js'
import { Badge, Banner, Card, CardHeader, EmptyState, ErrorState, Sheet, Skeleton, Spinner } from '../components/ui.jsx'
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
  return text.split(pattern).map((part, index) =>
    unique.some((term) => term.toLowerCase() === part.toLowerCase())
      ? <mark className="hit" key={index}>{part}</mark>
      : <React.Fragment key={index}>{part}</React.Fragment>,
  )
}

function useIsDesktop() {
  const [desktop, setDesktop] = useState(() => (typeof window === 'undefined' ? true : window.matchMedia('(min-width: 1024px)').matches))
  useEffect(() => {
    const query = window.matchMedia('(min-width: 1024px)')
    const onChange = (event) => setDesktop(event.matches)
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [])
  return desktop
}

export default function Ask({ sessionId, onNewSession, sourceTypes, notify, onOpenDocument }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [pending, setPending] = useState(false)
  const [uploadedOnly, setUploadedOnly] = useState(false)
  const [sourceType, setSourceType] = useState('')
  const [sinceDays, setSinceDays] = useState('')
  const [meta, setMeta] = useState('')
  const [facets, setFacets] = useState({ authors: [], tags: [] })
  const [collections, setCollections] = useState([])
  const [saved, setSaved] = useState([])
  const [pinned, setPinned] = useState([])
  const [scopeId, setScopeId] = useState('')
  const [selectedCitation, setSelectedCitation] = useState(null)
  const [sourceDetail, setSourceDetail] = useState(null)
  const [sourceLoading, setSourceLoading] = useState(false)
  const [sourceError, setSourceError] = useState(null)
  const [history, setHistory] = useState([])
  const [historyError, setHistoryError] = useState(null)
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [waitSeconds, setWaitSeconds] = useState(0)
  const endRef = useRef(null)
  const textareaRef = useRef(null)
  const isDesktop = useIsDesktop()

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

  // Honest wait reporting: the API runs on a free instance that sleeps when idle,
  // so the first answer can take a minute. Show the elapsed time rather than a
  // spinner that pretends nothing unusual is happening.
  useEffect(() => {
    if (!pending) {
      setWaitSeconds(0)
      return undefined
    }
    const started = Date.now()
    const timer = setInterval(() => setWaitSeconds(Math.round((Date.now() - started) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [pending])

  const threadRef = useRef(null)
  useEffect(() => {
    // With no question asked yet, the top of the thread is what a reader needs: the thread
    // mounting already scrolled 449px into the suggestion list put the first suggestion above
    // the visible box. Only a conversation scrolls to its end.
    if (messages.length === 0 && !pending) {
      if (threadRef.current) threadRef.current.scrollTop = 0
      return
    }
    endRef.current?.scrollIntoView({ block: 'end', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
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

  const loadSaved = useCallback(async () => {
    try {
      const payload = await api.savedSearches()
      setSaved(payload.items || [])
    } catch (err) {
      // A swallowed failure here looks identical to "you have saved nothing", which is the
      // quiet absence that costs an hour to debug. Say it out loud instead.
      setSaved([])
      notify(`Saved searches could not be loaded: ${err.message}`, 'error')
    }
  }, [notify])

  useEffect(() => { loadSaved() }, [loadSaved])

  const loadPinned = useCallback(async () => {
    try {
      const payload = await api.savedEvidence()
      setPinned(payload.items || [])
    } catch (err) {
      setPinned([])
      notify(`Saved evidence could not be loaded: ${err.message}`, 'error')
    }
  }, [notify])

  useEffect(() => { loadPinned() }, [loadPinned])

  useEffect(() => {
    let cancelled = false
    api.documents({ limit: 200 })
      .then((payload) => {
        if (cancelled) return
        const items = payload.items || []
        const authors = [...new Set(items.map((doc) => (doc.author || '').trim()).filter(Boolean))].sort()
        const tags = [...new Set(items.flatMap((doc) => (doc.tags || []).map((tag) => String(tag).trim()).filter(Boolean)))].sort()
        setFacets({ authors, tags })
      })
      .catch((err) => {
        if (cancelled) return
        setFacets({ authors: [], tags: [] })
        notify(`Author and tag filters are unavailable: ${err.message}`, 'error')
      })
    return () => { cancelled = true }
  }, [notify])

  useEffect(() => {
    let cancelled = false
    api.collections()
      .then((payload) => { if (!cancelled) setCollections(payload.items || []) })
      .catch((err) => {
        if (cancelled) return
        setCollections([])
        notify(`Collections could not be loaded: ${err.message}`, 'error')
      })
    return () => { cancelled = true }
  }, [notify])

  const saveCurrent = useCallback(async () => {
    const text = input.trim()
    if (text.length < 3) {
      notify('Type the question you want to save first.', 'error')
      return
    }
    try {
      await api.createSavedSearch({
        name: text.length > 60 ? `${text.slice(0, 57)}...` : text,
        question: text,
        source_type: sourceType || null,
        uploaded_only: uploadedOnly,
        collection_ids: scopeId ? [scopeId] : [],
        since_days: sinceDays ? Number(sinceDays) : null,
      })
      await loadSaved()
      notify('Search saved.')
    } catch (err) {
      notify(err.message, 'error')
    }
  }, [input, sourceType, uploadedOnly, sinceDays, scopeId, loadSaved, notify])

  const forgetSaved = useCallback(async (id) => {
    try {
      await api.deleteSavedSearch(id)
      await loadSaved()
    } catch (err) {
      notify(err.message, 'error')
    }
  }, [loadSaved, notify])

  const pinPassage = useCallback(async () => {
    if (!selectedCitation) return
    const quote = (selectedCitation.snippet || '').trim()
    if (quote.length < 1) {
      notify('This passage has no text to pin.', 'error')
      return
    }
    const asked = [...messages].reverse().find((message) => message.role === 'user')
    try {
      await api.createSavedEvidence({
        document_id: selectedCitation.id,
        document_title: sourceDetail?.title || selectedCitation.title || null,
        quote: quote.slice(0, 2000),
        question: asked?.text || null,
      })
      await loadPinned()
      notify('Passage pinned.')
    } catch (err) {
      notify(err.message, 'error')
    }
  }, [selectedCitation, sourceDetail, messages, loadPinned, notify])

  const forgetPinned = useCallback(async (id) => {
    try {
      await api.deleteSavedEvidence(id)
      await loadPinned()
    } catch (err) {
      notify(err.message, 'error')
    }
  }, [loadPinned, notify])

  const ask = useCallback(async (question, overrides = {}) => {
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
        collection_ids: scopeId ? [scopeId] : [],
        since_days: overrides.since_days ?? (sinceDays ? Number(sinceDays) : null),
        author: meta.startsWith('author:') ? meta.slice(7) : null,
        tag: meta.startsWith('tag:') ? meta.slice(4) : null,
      })
      setMessages((prev) => [...prev, {
        role: 'assistant',
        status: result.status,
        text: result.answer,
        message: result.message,
        citations: result.citations || [],
        scope: scopeId ? (collections.find((item) => item.id === scopeId)?.name || scopeId) : null,
        model: result.model,
        latency: result.latency_ms,
        usage: result.usage,
        coverage: result.coverage || null,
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
        coverage: err.payload?.coverage || null,
        at: new Date().toISOString(),
      }])
      if (citations.length) openCitation(citations[0])
      notify(err.message, 'error')
    } finally {
      setPending(false)
      loadHistory()
      textareaRef.current?.focus()
    }
  }, [input, pending, sessionId, uploadedOnly, sourceType, sinceDays, meta, scopeId, collections, notify, openCitation, loadHistory])

  const runSaved = useCallback((item) => {
    setScopeId(item.collection_ids?.[0] || '')
    setSourceType(item.source_type || '')
    setUploadedOnly(Boolean(item.uploaded_only))
    // The window the search was saved with, so running it asks the question it was saved
    // from rather than the same words with a wider net.
    const days = item.since_days ? String(item.since_days) : ''
    setSinceDays(days)
    ask(item.question, { since_days: days ? Number(days) : null })
  }, [ask])


  const onKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      ask()
    }
  }

  const exportReport = (question, message) => {
    const generatedAt = new Date()
    const text = answerReport({ question, message, scope: message.scope || '', pinned, generatedAt })
    const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = reportFilename(generatedAt)
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    notify('Report downloaded with its evidence.')
  }

  const copyAnswer = async (text) => {
    try {
      await navigator.clipboard.writeText(text)
      notify('Answer copied to the clipboard.')
    } catch {
      notify('The browser blocked clipboard access.', 'error')
    }
  }

  const activeCitations = useMemo(() => {
    const last = [...messages].reverse().find((message) => message.role === 'assistant' && message.citations?.length)
    return last?.citations || []
  }, [messages])

  const selectCitation = (citation) => {
    openCitation(citation)
    if (!isDesktop) setEvidenceOpen(true)
  }

  const evidence = (
    <div className="stack" style={{ gap: 14 }}>
      {activeCitations.length ? (
        <div className="stack" style={{ gap: 8 }}>
          <span className="micro">Retrieved for the last answer</span>
          {activeCitations.map((citation) => (
            <button
              type="button"
              key={citation.id}
              className="citation-card"
              onClick={() => openCitation(citation)}
              aria-pressed={selectedCitation?.id === citation.id}
              style={selectedCitation?.id === citation.id ? { borderColor: 'rgba(109,141,255,0.6)', background: 'rgba(109,141,255,0.09)' } : undefined}
            >
              <span className="citation-card-head">
                <Badge mono tone="accent">{citation.id}</Badge>
                <Badge tone="info">{sourceLabel(citation.source_type)}</Badge>
                {citation.chunk_index !== undefined ? <span className="tiny faint">passage {citation.chunk_index + 1}</span> : null}
                {citation.undated ? (
                  <span className="tiny" style={{ color: 'var(--c-warn, #f5b83d)' }} title="This document has no usable date, so the date filter did not apply to it">
                    undated
                  </span>
                ) : null}
              </span>
              <span className="tiny" style={{ color: 'var(--text)', fontWeight: 550 }}>{truncate(citation.title, 80)}</span>
              {citation.matched_terms?.length ? (
                <span className="tiny faint">matched: {citation.matched_terms.slice(0, 6).join(', ')}</span>
              ) : <span className="tiny faint">semantic match</span>}
            </button>
          ))}
        </div>
      ) : (
        <p className="tiny faint">
          Citations appear here once an answer comes back. Every claim in an answer points at one of them.
        </p>
      )}

      {selectedCitation ? (
        <div className="stack" style={{ gap: 10 }}>
          <div className="spread">
            <span className="micro">Source preview</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onOpenDocument(selectedCitation.id)}>
              <Icon name="external" size={12} /> Open
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={pinPassage} title="Keep this passage with the question it answered">
              <Icon name="book" size={12} /> Pin passage
            </button>
          </div>
          {sourceLoading ? (
            <div className="stack" style={{ gap: 8 }} aria-busy="true">
              <Skeleton width="70%" height={13} />
              <Skeleton height={120} />
            </div>
          ) : sourceError ? (
            <ErrorState title="Could not load the document" message={sourceError.message} code={sourceError.code} />
          ) : sourceDetail ? (
            <div className="stack" style={{ gap: 10 }}>
              <span style={{ fontSize: 'var(--fs-sm)', fontWeight: 600, lineHeight: 1.4 }}>{sourceDetail.title}</span>
              <div className="row-wrap">
                <Badge mono tone="accent">{sourceDetail.id}</Badge>
                <Badge tone={sourceDetail.dataset === 'sample' ? 'warn' : 'mint'}>
                  {sourceDetail.dataset === 'sample' ? 'Sample data' : 'Uploaded'}
                </Badge>
                <Badge>{sourceDetail.chunk_count} chunks</Badge>
              </div>
              <div className="doc-body" style={{ maxHeight: 300 }}>
                {highlight(sourceDetail.body, selectedCitation.matched_terms)}
              </div>
              <dl className="doc-meta">
                <dt>Passage</dt><dd>{(selectedCitation.chunk_index ?? 0) + 1} of {sourceDetail.chunk_count}</dd>
                <dt>Author</dt><dd>{sourceDetail.author || '—'}</dd>
                <dt>Created</dt><dd>{relativeTime(sourceDetail.created_at)}</dd>
              </dl>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )

  return (
    <div className="ask">
      <Card as="section">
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
        <div className="thread" ref={threadRef}>
          {messages.length === 0 ? (
            <div className="stack" style={{ gap: 14 }}>
              <EmptyState icon="search" title="Ask a question about your product evidence">
                Answers come only from indexed documents, and every claim is cited. Nothing is generated from
                outside the knowledge base.
              </EmptyState>
              <div className="suggestions">
                {SUGGESTIONS.map((suggestion) => (
                  <button type="button" className="suggestion" key={suggestion} onClick={() => ask(suggestion)}>
                    <Icon name="sparkle" size={14} />
                    <span>{suggestion}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {messages.map((message, index) => {
            if (message.role === 'user') {
              return (
                <div className="msg msg-user" key={`u-${index}`}>
                  <div className="msg-bubble">{message.text}</div>
                </div>
              )
            }
            return (
              <div className="msg fade-up" key={`a-${index}`}>
                <div className="msg-head">
                  <Icon name="zap" size={12} />
                  <span className="analyst">Analyst</span>
                  <span>·</span>
                  <span>{relativeTime(message.at)}</span>
                </div>
                <div className="msg-body">
                  {message.status === 'ok' ? (
                    <>
                      <Markdown text={message.text} />
                      <div className="msg-meta">
                        {message.scope ? (
                          <Badge tone="warn" icon="layers">Scoped to {message.scope}</Badge>
                        ) : null}
                        <span>{message.model}</span>
                        <span>·</span>
                        <span>{ms(message.latency)}</span>
                        {message.usage?.total_tokens ? (<><span>·</span><span>{message.usage.total_tokens} tokens</span></>) : null}
                        <button type="button" className="btn btn-ghost btn-sm spacer" onClick={() => copyAnswer(message.text)}>
                          <Icon name="copy" size={12} /> Copy
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => exportReport(
                            messages.slice(0, index).reverse().find((item) => item.role === 'user')?.text || '',
                            message,
                          )}
                          title="Download this answer with the passages it cites"
                        >
                          <Icon name="download" size={12} /> Report
                        </button>
                      </div>
                      {formatCoverage(message.coverage) ? (
                        <div className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
                          <Badge tone={formatCoverage(message.coverage).tone} title={formatCoverage(message.coverage).caveat}>
                            {formatCoverage(message.coverage).label}
                          </Badge>
                          <span className="tiny faint" style={{ flex: 1 }}>
                            {formatCoverage(message.coverage).summary}
                          </span>
                        </div>
                      ) : null}
                      {message.citations.length ? (
                        <div className="cite-chips">
                          {message.citations.map((citation) => (
                            <button
                              type="button"
                              key={citation.id}
                              className="cite-chip"
                              onClick={() => selectCitation(citation)}
                              aria-pressed={selectedCitation?.id === citation.id}
                              title={citation.title}
                            >
                              <Icon name="file" size={11} />
                              <span>{citation.id}</span>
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
                            <button type="button" key={citation.id} className="cite-chip" onClick={() => selectCitation(citation)}>
                              <Icon name="file" size={11} />
                              <span>{citation.id}</span>
                            </button>
                          ))}
                        </div>
                      ) : null}
                      {formatCoverage(message.coverage) ? (
                        <div className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
                          <Badge tone={formatCoverage(message.coverage).tone} title={formatCoverage(message.coverage).caveat}>
                            {formatCoverage(message.coverage).label}
                          </Badge>
                          <span className="tiny faint" style={{ flex: 1 }}>
                            {formatCoverage(message.coverage).summary}
                          </span>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            )
          })}

          {pending ? (
            <div className="msg" aria-busy="true">
              <div className="msg-head">
                <Spinner size={12} />
                <span>Retrieving evidence, then writing the answer{waitSeconds ? ` · ${waitSeconds}s` : ''}</span>
              </div>
              <div className="msg-body stack" style={{ gap: 8 }}>
                <Skeleton width="92%" />
                <Skeleton width="78%" />
                <Skeleton width="64%" />
                {waitSeconds >= 6 ? (
                  <p className="tiny faint" style={{ marginTop: 4 }}>
                    Still waiting. The API runs on a free instance that sleeps when idle, so the first answer after a
                    quiet spell can take up to a minute while it wakes. Later answers come back in a few seconds.
                  </p>
                ) : null}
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
              placeholder="Ask about your evidence…"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={onKeyDown}
              rows={2}
              aria-label="Your question"
            />
            <button type="button" className="btn btn-primary" onClick={() => ask()} disabled={pending || !input.trim()}>
              {pending ? <Spinner /> : <Icon name="send" size={14} />}
              <span>Ask</span>
            </button>
          </div>
          <div className="composer-controls">
            <span className="composer-hint tiny faint">Enter to send, Shift+Enter for a new line</span>
            <button type="button" className="chip-toggle" onClick={saveCurrent} title="Save this question and its filters">
              <Icon name="book" size={12} /> Save
            </button>
            <button
              type="button"
              className="chip-toggle"
              onClick={() => setUploadedOnly((value) => !value)}
              aria-pressed={uploadedOnly}
            >
              <Icon name={uploadedOnly ? 'check' : 'layers'} size={12} />
              Uploaded
            </button>
            <select
              className="select"
              style={{ width: 'auto', minHeight: 30, height: 30, padding: '0 30px 0 10px', fontSize: 'var(--fs-xs)' }}
              value={sourceType}
              onChange={(event) => setSourceType(event.target.value)}
              aria-label="Filter by source type"
            >
              <option value="">Any source</option>
              {(sourceTypes || []).map((item) => (
                <option key={item.source_type} value={item.source_type}>
                  {sourceLabel(item.source_type)} ({item.count})
                </option>
              ))}
            </select>
            <select
              className="select"
              style={{ width: 'auto', minHeight: 30, height: 30, padding: '0 30px 0 10px', fontSize: 'var(--fs-xs)' }}
              value={scopeId}
              onChange={(event) => setScopeId(event.target.value)}
              aria-label="Scope this question to a collection"
            >
              <option value="">Whole corpus</option>
              {collections.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} ({item.document_count})
                </option>
              ))}
            </select>
            {facets.authors.length || facets.tags.length ? (
              <select
                className="select"
                style={{ width: 'auto', minHeight: 30, height: 30, padding: '0 30px 0 10px', fontSize: 'var(--fs-xs)' }}
                value={meta}
                onChange={(event) => setMeta(event.target.value)}
                aria-label="Filter by author or tag"
              >
                <option value="">Any author</option>
                {facets.authors.length ? (
                  <optgroup label="Author">
                    {facets.authors.map((author) => (
                      <option key={`a-${author}`} value={`author:${author}`}>{author}</option>
                    ))}
                  </optgroup>
                ) : null}
                {facets.tags.length ? (
                  <optgroup label="Tag">
                    {facets.tags.map((tag) => (
                      <option key={`t-${tag}`} value={`tag:${tag}`}>{tag}</option>
                    ))}
                  </optgroup>
                ) : null}
              </select>
            ) : null}
            <select
              className="select"
              style={{ width: 'auto', minHeight: 30, height: 30, padding: '0 30px 0 10px', fontSize: 'var(--fs-xs)' }}
              value={sinceDays}
              onChange={(event) => setSinceDays(event.target.value)}
              aria-label="Filter by document date"
            >
              <option value="">Any time</option>
              <option value="7">Last 7 days</option>
              <option value="30">Last 30 days</option>
              <option value="90">Last 90 days</option>
            </select>
            {activeCitations.length ? (
              <button type="button" className="chip-toggle" onClick={() => setEvidenceOpen(true)}>
                <Icon name="quote" size={12} /> {activeCitations.length} sources
              </button>
            ) : null}
          </div>
        </div>
      </Card>

      <div className="evidence-rail">
        <Card as="section">
          <CardHeader title="Evidence" subtitle="The passages behind the answer" icon="quote" />
          <div className="card-body">{evidence}</div>
        </Card>
        <Card as="section">
          <CardHeader
            title="Saved searches"
            subtitle="Questions you keep coming back to"
            icon="book"
            actions={<button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={loadSaved} aria-label="Reload saved searches"><Icon name="refresh" size={12} /></button>}
          />
          <div className="card-body">
            {saved.length ? (
              <div className="stack" style={{ gap: 2 }}>
                {saved.map((item) => (
                  <div className="health-row" key={item.id}>
                    <button type="button" className="label truncate" style={{ flex: 1, textAlign: 'left', color: 'var(--text)', background: 'none', border: 0 }} onClick={() => runSaved(item)} title="Run this saved search">
                      {truncate(item.name, 44)}
                    </button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => forgetSaved(item.id)} aria-label={`Delete saved search ${item.name}`}>
                      <Icon name="trash" size={12} />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted">Nothing saved yet. Type a question and press Save search to keep it with its filters.</p>
            )}
          </div>
        </Card>

        <Card as="section">
          <CardHeader
            title="Saved evidence"
            subtitle="Passages you kept, with the question they answered"
            icon="quote"
            actions={<button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={loadPinned} aria-label="Reload saved evidence"><Icon name="refresh" size={12} /></button>}
          />
          <div className="card-body">
            {pinned.length ? (
              <div className="stack" style={{ gap: 8 }}>
                {pinned.map((item) => (
                  <div className="stack" key={item.id} style={{ gap: 4 }}>
                    <div className="row-wrap" style={{ alignItems: 'center', gap: 6 }}>
                      <Badge mono tone="accent">{item.document_id}</Badge>
                      <span className="tiny faint truncate" style={{ flex: 1 }}>{truncate(item.document_title || item.document_id, 34)}</span>
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => forgetPinned(item.id)} aria-label={`Forget saved evidence ${item.id}`}>
                        <Icon name="trash" size={12} />
                      </button>
                    </div>
                    <span className="tiny" style={{ color: 'var(--text-2)', lineHeight: 1.45 }}>{truncate(item.quote, 160)}</span>
                    {item.question ? <span className="tiny faint">for: {truncate(item.question, 70)}</span> : null}
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted">Nothing pinned yet. Select a citation, then press Pin passage to keep it with the question it answered.</p>
            )}
          </div>
        </Card>

        <Card as="section">
          <CardHeader
            title="This session"
            subtitle="Questions asked in this session"
            icon="clock"
            actions={<button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={loadHistory} aria-label="Reload history"><Icon name="refresh" size={12} /></button>}
          />
          <div className="card-body">
            {historyError ? (
              <ErrorState title="History unavailable" message={historyError.message} onRetry={loadHistory} />
            ) : history.length ? (
              <div className="stack" style={{ gap: 2 }}>
                {history.map((item) => (
                  <button key={item.id} type="button" className="health-row" onClick={() => ask(item.question)} title="Ask again">
                    <span className="label truncate" style={{ flex: 1, color: 'var(--text)' }}>{truncate(item.question, 52)}</span>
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

      <Sheet
        open={evidenceOpen && !isDesktop}
        title="Evidence"
        subtitle={selectedCitation ? sourceLabel(selectedCitation.source_type) : 'Passages behind the answer'}
        onClose={() => setEvidenceOpen(false)}
      >
        {evidence}
      </Sheet>
    </div>
  )
}
