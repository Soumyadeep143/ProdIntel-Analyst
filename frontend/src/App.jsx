import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api.js'
import Icon from './components/icons.jsx'
import { Badge, Drawer, ErrorState, Skeleton, StatusPill, Toasts } from './components/ui.jsx'
import { dateTime, relativeTime, sourceLabel } from './lib/format.js'
import Overview from './views/Overview.jsx'
import Ask from './views/Ask.jsx'
import Knowledge from './views/Knowledge.jsx'
import Research from './views/Research.jsx'
import Analytics from './views/Analytics.jsx'
import System from './views/System.jsx'

const NAV = [
  { key: 'overview', label: 'Overview', icon: 'overview', title: 'Overview', subtitle: 'Knowledge base health and activity at a glance' },
  { key: 'ask', label: 'Ask', icon: 'ask', title: 'Ask', subtitle: 'Grounded answers with citations from your documents' },
  { key: 'knowledge', label: 'Knowledge base', icon: 'knowledge', title: 'Knowledge base', subtitle: 'Ingest, inspect and manage indexed documents' },
  { key: 'research', label: 'Research', icon: 'research', title: 'Research', subtitle: 'Multi-stage briefs built from the same evidence' },
  { key: 'analytics', label: 'Analytics', icon: 'analytics', title: 'Analytics', subtitle: 'Usage, history and retrieval quality' },
  { key: 'system', label: 'System', icon: 'system', title: 'System', subtitle: 'Service health, storage and model access' },
]

function readRoute() {
  const hash = window.location.hash.replace(/^#\/?/, '')
  return NAV.some((item) => item.key === hash) ? hash : 'overview'
}

function newSessionId() {
  return `sess-${Math.random().toString(36).slice(2, 8)}${Date.now().toString(36).slice(-3)}`
}

export default function App() {
  const [view, setView] = useState(readRoute)
  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState(null)
  const [toasts, setToasts] = useState([])
  const [sessionId, setSessionId] = useState(() => window.localStorage.getItem('prodintel.session') || newSessionId())
  const [sourceTypes, setSourceTypes] = useState([])
  const [drawerDocId, setDrawerDocId] = useState(null)
  const [refreshSignal, setRefreshSignal] = useState(0)
  const toastTimers = useRef([])

  const notify = useCallback((message, tone = 'success') => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
    setToasts((prev) => [...prev.slice(-2), { id, message, tone }])
    const timer = setTimeout(() => setToasts((prev) => prev.filter((item) => item.id !== id)), 6000)
    toastTimers.current.push(timer)
  }, [])

  useEffect(() => () => { toastTimers.current.forEach(clearTimeout) }, [])

  useEffect(() => {
    window.localStorage.setItem('prodintel.session', sessionId)
  }, [sessionId])

  useEffect(() => {
    const onHash = () => setView(readRoute())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const navigate = useCallback((key) => {
    window.location.hash = `#/${key}`
    setView(key)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [])

  const loadHealth = useCallback(async () => {
    try {
      const data = await api.health(false)
      setHealth(data)
      setHealthError(null)
      setSourceTypes(data?.counts ? [] : [])
    } catch (err) {
      setHealthError(err)
      setHealth(null)
    }
  }, [])

  const loadSourceTypes = useCallback(async () => {
    try {
      const stats = await api.stats(1)
      setSourceTypes(stats.source_types || [])
    } catch {
      /* the filters degrade to "any source type" if stats are unavailable */
    }
  }, [])

  useEffect(() => {
    loadHealth()
    loadSourceTypes()
    const timer = setInterval(loadHealth, 30000)
    return () => clearInterval(timer)
  }, [loadHealth, loadSourceTypes, refreshSignal])

  const apiState = healthError ? 'error' : health?.status === 'ok' ? 'ok' : health ? 'warn' : 'warn'
  const llmState = health?.llm?.status === 'ok' ? 'ok' : health?.llm?.status === 'not_configured' ? 'warn' : 'error'
  const active = useMemo(() => NAV.find((item) => item.key === view) || NAV[0], [view])

  const counts = health?.counts || {}
  const storageMode = health?.storage?.mode

  const renderView = () => {
    switch (view) {
      case 'ask':
        return (
          <Ask
            sessionId={sessionId}
            onNewSession={() => setSessionId(newSessionId())}
            sourceTypes={sourceTypes}
            notify={notify}
            onOpenDocument={setDrawerDocId}
          />
        )
      case 'knowledge':
        return (
          <Knowledge
            sourceTypes={sourceTypes}
            notify={notify}
            onOpenDocument={setDrawerDocId}
            refreshSignal={refreshSignal}
          />
        )
      case 'research':
        return <Research sessionId={sessionId} notify={notify} onOpenDocument={setDrawerDocId} />
      case 'analytics':
        return <Analytics notify={notify} />
      case 'system':
        return <System health={health} refreshHealth={loadHealth} />
      default:
        return (
          <Overview
            health={health}
            onNavigate={navigate}
            onOpenDocument={setDrawerDocId}
          />
        )
    }
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">PI</span>
          <span className="brand-text">
            <span className="brand-name">ProdIntel</span>
            <span className="brand-sub">Analyst</span>
          </span>
        </div>

        <nav className="nav" aria-label="Main">
          <span className="nav-label">Workspace</span>
          {NAV.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`nav-item ${view === item.key ? 'active' : ''}`}
              onClick={() => navigate(item.key)}
              aria-current={view === item.key ? 'page' : undefined}
            >
              <span className="nav-icon"><Icon name={item.icon} size={16} /></span>
              <span className="nav-text">{item.label}</span>
              {item.key === 'knowledge' && counts.documents ? <span className="nav-count">{counts.documents}</span> : null}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-card">
            <span className="sidebar-card-title">Workspace</span>
            <div className="sidebar-row"><span>Documents</span><strong>{counts.documents ?? '–'}</strong></div>
            <div className="sidebar-row"><span>Chunks</span><strong>{counts.chunks ?? '–'}</strong></div>
            <div className="sidebar-row"><span>Questions</span><strong>{counts.queries ?? '–'}</strong></div>
            <div className="sidebar-row">
              <span>Storage</span>
              <Badge tone={storageMode === 'durable' ? 'accent' : 'warn'}>{storageMode || 'unknown'}</Badge>
            </div>
          </div>
          <div className="sidebar-card">
            <span className="sidebar-card-title">Session</span>
            <div className="sidebar-row"><span className="mono tiny">{sessionId}</span></div>
            <button type="button" className="btn btn-sm" onClick={() => { setSessionId(newSessionId()); notify('Started a new session.', 'success') }}>
              <Icon name="refresh" size={12} /> New session
            </button>
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div className="topbar-titles">
            <h1 className="topbar-title">{active.title}</h1>
            <span className="topbar-sub">{active.subtitle}</span>
          </div>
          <div className="topbar-actions">
            <StatusPill state={apiState}>
              <span className={`dot dot-${apiState === 'ok' ? 'ok' : apiState === 'error' ? 'error' : 'warn'}`} />
              API {healthError ? 'unreachable' : health?.status || 'checking'}
            </StatusPill>
            <StatusPill state={llmState}>
              <span className={`dot dot-${llmState === 'ok' ? 'ok' : llmState === 'warn' ? 'warn' : 'error'}`} />
              {health?.llm?.resolved_model ? health.llm.resolved_model.split('/').pop() : 'model'}
            </StatusPill>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { loadHealth(); loadSourceTypes(); setRefreshSignal((value) => value + 1) }} aria-label="Refresh data">
              <Icon name="refresh" size={14} />
            </button>
          </div>
        </header>

        <div className="content">
          {healthError && view !== 'system' ? (
            <div className="banner banner-danger">
              <Icon name="alert" size={15} />
              <div>
                <strong>The API is not responding.</strong> {healthError.message} Data below may be stale.
              </div>
            </div>
          ) : null}
          {renderView()}
        </div>
      </main>

      <DocumentDrawer
        docId={drawerDocId}
        onClose={() => setDrawerDocId(null)}
        onOpenDocument={setDrawerDocId}
        notify={notify}
        onDeleted={() => setRefreshSignal((value) => value + 1)}
      />

      <Toasts items={toasts} onDismiss={(id) => setToasts((prev) => prev.filter((item) => item.id !== id))} />
    </div>
  )
}

function DocumentDrawer({ docId, onClose, onOpenDocument, notify, onDeleted }) {
  const [document, setDocument] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    if (!docId) {
      setDocument(null)
      setError(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    api.document(docId)
      .then((data) => { if (!cancelled) setDocument(data) })
      .catch((err) => { if (!cancelled) setError(err) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [docId])

  const remove = async () => {
    if (!document) return
    setDeleting(true)
    try {
      await api.deleteDocument(document.id)
      notify(`${document.id} deleted from the knowledge base.`, 'success')
      onDeleted?.()
      onClose()
    } catch (err) {
      notify(err.message, 'error')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <Drawer
      open={Boolean(docId)}
      title={document?.title || docId || ''}
      subtitle={document ? `${sourceLabel(document.source_type)} · ${document.chunk_count} chunks · indexed ${relativeTime(document.ingested_at)}` : 'Loading document'}
      onClose={onClose}
      actions={document ? (
        <button type="button" className="btn btn-sm btn-danger" onClick={remove} disabled={deleting}>
          <Icon name="trash" size={12} /> Delete
        </button>
      ) : null}
    >
      {loading && !document ? (
        <div className="stack" style={{ gap: 10 }}>
          <Skeleton width="70%" height={14} />
          <Skeleton height={160} />
        </div>
      ) : error ? (
        <ErrorState title="Could not load this document" message={error.message} code={error.code} />
      ) : document ? (
        <div className="stack" style={{ gap: 16 }}>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
            <Badge mono tone="accent">{document.id}</Badge>
            <Badge tone="info">{sourceLabel(document.source_type)}</Badge>
            <Badge tone={document.dataset === 'sample' ? 'warn' : 'default'}>
              {document.dataset === 'sample' ? 'Sample data' : document.dataset}
            </Badge>
            {document.session_id ? <Badge>session {document.session_id}</Badge> : null}
          </div>
          <dl className="source-meta">
            <dt>Author</dt><dd>{document.author || '—'}</dd>
            <dt>Created</dt><dd>{dateTime(document.created_at)}</dd>
            <dt>Indexed</dt><dd>{dateTime(document.ingested_at)}</dd>
            <dt>Characters</dt><dd>{document.char_count}</dd>
            <dt>Tags</dt><dd>{(document.tags || []).join(', ') || '—'}</dd>
          </dl>
          <div className="source-text" style={{ maxHeight: 'none' }}>{document.body}</div>
          {document.related?.length ? (
            <div className="stack" style={{ gap: 6 }}>
              <span className="tiny faint">Linked documents</span>
              <div className="cite-chips">
                {document.related.map((related) => (
                  <button type="button" key={related.id} className="cite-chip" onClick={() => onOpenDocument(related.id)}>
                    <Icon name="file" size={11} />
                    <span>{related.id}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </Drawer>
  )
}
