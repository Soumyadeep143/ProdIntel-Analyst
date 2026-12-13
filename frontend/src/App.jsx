import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { API_BASE, api } from './api.js'
import Icon from './components/icons.jsx'
import { Badge, Pill, Skeleton, Toasts } from './components/ui.jsx'
import DocumentPanel from './components/DocumentPanel.jsx'
import { useReducedMotion } from './lib/motion.js'
import { relativeTime } from './lib/format.js'

const Overview = lazy(() => import('./views/Overview.jsx'))
const Ask = lazy(() => import('./views/Ask.jsx'))
const Knowledge = lazy(() => import('./views/Knowledge.jsx'))
const Research = lazy(() => import('./views/Research.jsx'))
const Analytics = lazy(() => import('./views/Analytics.jsx'))
const System = lazy(() => import('./views/System.jsx'))

const NAV = [
  { key: 'overview', label: 'Overview', icon: 'overview', title: 'Overview', subtitle: 'Knowledge base health and activity', primary: true },
  { key: 'ask', label: 'Ask', icon: 'ask', title: 'Ask', subtitle: 'Grounded answers with citations', primary: true },
  { key: 'knowledge', label: 'Knowledge', icon: 'knowledge', title: 'Knowledge base', subtitle: 'Ingest, inspect and manage documents', primary: true },
  { key: 'research', label: 'Research', icon: 'research', title: 'Research', subtitle: 'Multi-stage briefs over the same evidence', primary: true },
  { key: 'analytics', label: 'Analytics', icon: 'analytics', title: 'Analytics', subtitle: 'Usage, history and retrieval quality', primary: false },
  { key: 'system', label: 'System', icon: 'system', title: 'System', subtitle: 'Service health, storage and model access', primary: false },
]

const MOBILE_NAV = ['overview', 'ask', 'knowledge', 'research']

function readRoute() {
  const hash = window.location.hash.replace(/^#\/?/, '')
  return NAV.some((item) => item.key === hash) ? hash : 'overview'
}

function newSessionId() {
  return `sess-${Math.random().toString(36).slice(2, 8)}${Date.now().toString(36).slice(-3)}`
}

function ViewFallback() {
  return (
    <div className="stack" style={{ gap: 14 }} aria-busy="true" aria-label="Loading view">
      <div className="kpi-grid">
        {[0, 1, 2, 3].map((key) => (
          <div className="kpi" key={key}>
            <Skeleton width="52%" height={10} />
            <Skeleton width="38%" height={24} />
            <Skeleton width="70%" height={10} />
          </div>
        ))}
      </div>
      <div className="card"><div className="card-body"><Skeleton height={190} /></div></div>
    </div>
  )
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
  const [moreOpen, setMoreOpen] = useState(false)
  const toastTimers = useRef([])
  const reduced = useReducedMotion()

  const notify = useCallback((message, tone = 'success') => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
    setToasts((prev) => [...prev.slice(-2), { id, message, tone }])
    const timer = setTimeout(() => setToasts((prev) => prev.filter((item) => item.id !== id)), 6000)
    toastTimers.current.push(timer)
  }, [])

  useEffect(() => () => { toastTimers.current.forEach(clearTimeout) }, [])

  useEffect(() => { window.localStorage.setItem('prodintel.session', sessionId) }, [sessionId])

  useEffect(() => {
    const onHash = () => setView(readRoute())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const navigate = useCallback((key) => {
    window.location.hash = `#/${key}`
    setView(key)
    setMoreOpen(false)
    window.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' })
  }, [reduced])

  const loadHealth = useCallback(async () => {
    try {
      setHealth(await api.health(false))
      setHealthError(null)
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
      /* filters fall back to "any source type" */
    }
  }, [])

  useEffect(() => {
    loadHealth()
    loadSourceTypes()
    const timer = setInterval(loadHealth, 30000)
    return () => clearInterval(timer)
  }, [loadHealth, loadSourceTypes, refreshSignal])

  const active = useMemo(() => NAV.find((item) => item.key === view) || NAV[0], [view])
  const counts = health?.counts || {}
  const storageMode = health?.storage?.mode
  const apiState = healthError ? 'error' : health?.status === 'ok' ? 'ok' : 'warn'
  const llmState = health?.llm?.status === 'ok' ? 'ok' : health?.llm?.status === 'not_configured' ? 'warn' : 'error'
  const modelName = health?.llm?.resolved_model ? health.llm.resolved_model.split('/').pop() : 'model'

  const refreshAll = useCallback(() => {
    loadHealth()
    loadSourceTypes()
    setRefreshSignal((value) => value + 1)
  }, [loadHealth, loadSourceTypes])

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
        return <System health={health} refreshHealth={loadHealth} notify={notify} />
      default:
        return <Overview health={health} onNavigate={navigate} onOpenDocument={setDrawerDocId} refreshSignal={refreshSignal} />
    }
  }

  const brand = (
    <>
      <span className="brand-mark" aria-hidden="true">Pi</span>
      <span className="brand-text">
        <span className="brand-name">ProdIntel</span>
        <span className="brand-sub">Analyst</span>
      </span>
    </>
  )

  return (
    <div className="shell">
      <a className="sr-only" href="#main-content">Skip to content</a>

      <aside className="rail" aria-label="Workspace">
        <a href="#/overview" className="rail-brand" style={{ textDecoration: 'none', color: 'inherit' }} aria-label="ProdIntel Analyst home">
          {brand}
        </a>

        <nav className="rail-nav" aria-label="Main">
          <span className="rail-label">Workspace</span>
          {NAV.map((item) => (
            <button
              key={item.key}
              type="button"
              className="rail-item"
              onClick={() => navigate(item.key)}
              aria-current={view === item.key ? 'page' : undefined}
            >
              <Icon name={item.icon} size={16} />
              <span>{item.label}</span>
              {item.key === 'knowledge' && counts.documents ? <span className="rail-count">{counts.documents}</span> : null}
            </button>
          ))}
        </nav>

        <div className="rail-footer">
          <div className="rail-card">
            <span className="rail-card-title">Knowledge base</span>
            <div className="rail-row"><span>Documents</span><strong>{counts.documents ?? '–'}</strong></div>
            <div className="rail-row"><span>Chunks</span><strong>{counts.chunks ?? '–'}</strong></div>
            <div className="rail-row"><span>Questions</span><strong>{counts.queries ?? '–'}</strong></div>
            <div className="rail-row">
              <span>Storage</span>
              <Badge tone={storageMode === 'durable' ? 'mint' : 'warn'}>{storageMode || 'unknown'}</Badge>
            </div>
          </div>
          <div className="rail-card">
            <span className="rail-card-title">Session</span>
            <span className="mono faint truncate">{sessionId}</span>
            <button
              type="button"
              className="btn btn-sm btn-block"
              onClick={() => { setSessionId(newSessionId()); notify('Started a new session.'); }}
            >
              <Icon name="refresh" size={12} /> New session
            </button>
          </div>
        </div>
      </aside>

      <div className="main">
        <header className="appbar">
          <a href="#/overview" aria-label="ProdIntel Analyst home" style={{ color: 'inherit', textDecoration: 'none' }}>
            <span className="brand-mark" aria-hidden="true">Pi</span>
          </a>
          <div className="appbar-titles">
            <span className="appbar-title">{active.title}</span>
            <span className="appbar-sub">{active.subtitle}</span>
          </div>
          <div className="appbar-actions">
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={refreshAll} aria-label="Refresh data">
              <Icon name="refresh" size={16} />
            </button>
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => setMoreOpen(true)} aria-label="More views and session">
              <Icon name="more" size={18} />
            </button>
          </div>
        </header>

        <header className="topbar">
          <div className="topbar-titles">
            <h1 className="topbar-title">{active.title}</h1>
            <span className="topbar-sub">{active.subtitle}</span>
          </div>
          <div className="topbar-actions">
            <Pill tone={apiState} live={apiState === 'ok'} title={`API ${API_BASE}`}>
              API {healthError ? 'unreachable' : health?.status || 'checking'}
            </Pill>
            <Pill tone={llmState} title={health?.llm?.resolved_model || 'Model not resolved yet'}>
              <Icon name="zap" size={12} /> {modelName}
            </Pill>
            <button type="button" className="btn btn-ghost btn-icon" onClick={refreshAll} aria-label="Refresh data">
              <Icon name="refresh" size={15} />
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => navigate('ask')}>
              <Icon name="ask" size={13} /> Ask
            </button>
          </div>
        </header>

        <main className="content" id="main-content">
          {healthError && view !== 'system' ? (
            <div className="banner banner-danger" role="alert">
              <Icon name="alert" size={15} />
              <div>
                <strong>The API is not responding.</strong> {healthError.message} Anything shown below may be stale.
              </div>
            </div>
          ) : null}

          <Suspense fallback={<ViewFallback />}>
            <AnimatePresence mode="wait" initial={false}>
              <motion.div
                key={view}
                initial={reduced ? false : { opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={reduced ? { opacity: 1 } : { opacity: 0, y: -6 }}
                transition={{ duration: reduced ? 0 : 0.22, ease: [0.16, 1, 0.3, 1] }}
                className="page"
              >
                {renderView()}
              </motion.div>
            </AnimatePresence>
          </Suspense>

          <footer className="footnote">
            <span>Grounded in {counts.documents ?? '–'} documents · {counts.chunks ?? '–'} indexed chunks</span>
            <span>API {API_BASE.replace('https://', '')}</span>
            <a href={`${API_BASE}/docs`} target="_blank" rel="noreferrer">OpenAPI docs <Icon name="external" size={11} style={{ display: 'inline' }} /></a>
            <span>Model {modelName}</span>
          </footer>
        </main>

        <nav className="bottomnav" aria-label="Main">
          {MOBILE_NAV.map((key) => {
            const item = NAV.find((entry) => entry.key === key)
            return (
              <button
                key={key}
                type="button"
                className="bottomnav-item"
                onClick={() => navigate(key)}
                aria-current={view === key ? 'page' : undefined}
              >
                <Icon name={item.icon} size={19} />
                <span>{item.label}</span>
              </button>
            )
          })}
          <button
            type="button"
            className="bottomnav-item"
            onClick={() => setMoreOpen(true)}
            aria-current={!NAV.slice(0, 4).some((item) => item.key === view) ? 'page' : undefined}
          >
            <Icon name="menu" size={19} />
            <span>More</span>
          </button>
        </nav>
      </div>

      {moreOpen ? (
        <>
          <div className="backdrop" onClick={() => setMoreOpen(false)} aria-hidden="true" />
          <div className="sheet" role="dialog" aria-modal="true" aria-label="More views" style={{ maxHeight: '70dvh' }}>
            <div className="sheet-grab" aria-hidden="true" />
            <header className="sheet-header">
              <div className="stack" style={{ gap: 2 }}>
                <h3 className="sheet-title">Workspace</h3>
                <p className="sheet-sub">All views, session and service status</p>
              </div>
              <div className="card-actions">
                <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => setMoreOpen(false)} aria-label="Close">
                  <Icon name="x" size={16} />
                </button>
              </div>
            </header>
            <div className="sheet-body">
              <div className="stack" style={{ gap: 4 }}>
                {NAV.map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    className="rail-item"
                    onClick={() => navigate(item.key)}
                    aria-current={view === item.key ? 'page' : undefined}
                    style={{ border: '1px solid var(--line)' }}
                  >
                    <Icon name={item.icon} size={16} />
                    <span>{item.label}</span>
                    {item.key === 'knowledge' && counts.documents ? <span className="rail-count">{counts.documents}</span> : null}
                  </button>
                ))}
              </div>
              <div className="row-wrap">
                <Pill tone={apiState} live={apiState === 'ok'}>API {healthError ? 'unreachable' : health?.status || 'checking'}</Pill>
                <Pill tone={llmState}>{modelName}</Pill>
                <Badge tone={storageMode === 'durable' ? 'mint' : 'warn'}>{storageMode || 'storage unknown'}</Badge>
              </div>
              <div className="card-body card" style={{ padding: 14 }}>
                <div className="stack" style={{ gap: 8 }}>
                  <span className="micro">Session</span>
                  <span className="mono faint truncate">{sessionId}</span>
                  <span className="tiny faint">Last checked {relativeTime(new Date().toISOString())}</span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => { setSessionId(newSessionId()); setMoreOpen(false); notify('Started a new session.') }}
                  >
                    <Icon name="refresh" size={12} /> New session
                  </button>
                </div>
              </div>
            </div>
          </div>
        </>
      ) : null}

      <DocumentPanel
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
