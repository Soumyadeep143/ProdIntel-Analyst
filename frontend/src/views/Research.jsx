import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import Markdown from '../lib/markdown.jsx'
import { Badge, Banner, Card, CardHeader, EmptyState, ErrorState, Skeleton, Spinner } from '../components/ui.jsx'
import { relativeTime, sourceLabel, truncate } from '../lib/format.js'

const STAGES = [
  { key: 'planning', label: 'Plan', detail: 'Break the question into targeted searches' },
  { key: 'analysis', label: 'Analyse', detail: 'Read the evidence and quantify the themes' },
  { key: 'validation', label: 'Validate', detail: 'Remove anything the evidence does not support' },
  { key: 'writing', label: 'Write', detail: 'Compose the brief with citations' },
  { key: 'done', label: 'Done', detail: 'Brief ready' },
]

function stageIndex(stage) {
  const index = STAGES.findIndex((item) => item.key === stage)
  return index === -1 ? 0 : index
}

export default function Research({ sessionId, notify, onOpenDocument }) {
  const [question, setQuestion] = useState('')
  const [job, setJob] = useState(null)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState(null)
  const [recent, setRecent] = useState([])
  const [recentError, setRecentError] = useState(null)
  const pollRef = useRef(null)

  const loadRecent = useCallback(async () => {
    try {
      const data = await api.researchList(6)
      setRecent(data.items || [])
      setRecentError(null)
    } catch (err) {
      setRecentError(err)
    }
  }, [])

  useEffect(() => { loadRecent() }, [loadRecent])
  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current) }, [])

  const poll = useCallback((jobId) => {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = setInterval(async () => {
      try {
        const next = await api.researchJob(jobId)
        setJob(next)
        if (next.status !== 'running') {
          clearInterval(pollRef.current)
          pollRef.current = null
          loadRecent()
          if (next.status === 'failed') notify(next.error || 'The research run failed.', 'error')
        }
      } catch (err) {
        clearInterval(pollRef.current)
        pollRef.current = null
        setError(err)
      }
    }, 2000)
  }, [loadRecent, notify])

  const start = async (prompt) => {
    const text = (prompt ?? question).trim()
    if (!text || starting) return
    setStarting(true)
    setError(null)
    setJob(null)
    try {
      const started = await api.startResearch({ question: text, session_id: sessionId })
      setJob({ id: started.job_id, status: 'running', stage: 'planning', question: text, citations: [] })
      poll(started.job_id)
      setQuestion('')
    } catch (err) {
      setError(err)
      notify(err.message, 'error')
    } finally {
      setStarting(false)
    }
  }

  const openJob = async (jobId) => {
    setError(null)
    try {
      const next = await api.researchJob(jobId)
      setJob(next)
      if (next.status === 'running') poll(jobId)
    } catch (err) {
      setError(err)
    }
  }

  const currentStage = job ? stageIndex(job.stage) : -1

  return (
    <div className="stack" style={{ gap: 16 }}>
      <Card>
        <CardHeader title="Research brief" subtitle="A five-stage pipeline over your evidence, with real progress" icon="research" />
        <div className="card-body stack" style={{ gap: 12 }}>
          <div className="composer-row">
            <textarea
              className="textarea"
              placeholder="e.g. What should engineering prioritise next quarter to protect renewals?"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              rows={2}
              aria-label="Research question"
            />
            <button type="button" className="btn btn-primary" onClick={() => start()} disabled={starting || !question.trim()}>
              {starting ? <Spinner /> : <Icon name="research" size={14} />}
              Run
            </button>
          </div>
          <div className="tiny faint">
            Each stage is a separate model call, and the status below is read from the API rather than animated locally.
          </div>
        </div>
      </Card>

      {error ? <Card><ErrorState title="Research failed" message={error.message} code={error.code} /></Card> : null}

      {job ? (
        <div className="grid grid-1-2">
          <Card>
            <CardHeader
              title="Pipeline"
              subtitle={job.id}
              icon="layers"
              actions={job.status === 'running' ? <Badge tone="warn"><span className="pulse-soft">running</span></Badge> : null}
            />
            <div className="card-body">
              <div className="steps">
                {STAGES.map((stage, index) => {
                  const state = job.status === 'failed' && index === currentStage
                    ? 'failed'
                    : index < currentStage || (job.status === 'completed' && index <= currentStage)
                      ? 'done'
                      : index === currentStage
                        ? 'active'
                        : ''
                  return (
                    <div className={`step ${state}`} key={stage.key}>
                      <span className="step-marker">
                        {state === 'done' ? <Icon name="check" size={12} /> : state === 'failed' ? <Icon name="x" size={12} /> : index + 1}
                      </span>
                      <div className="stack" style={{ gap: 2 }}>
                        <span className="step-title">{stage.label}</span>
                        <span className="step-detail">
                          {index === currentStage && job.stage_detail ? job.stage_detail : stage.detail}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
              {job.status === 'failed' ? <Banner tone="danger" icon="alert">{job.error || 'The run failed.'}</Banner> : null}
              {job.status === 'no_evidence' ? <Banner tone="warn" icon="info">{job.error || 'No documents matched this question.'}</Banner> : null}
            </div>
          </Card>

          <Card>
            <CardHeader
              title={job.status === 'completed' ? 'Brief' : 'Working'}
              subtitle={job.model ? `Model ${job.model}` : undefined}
              icon="file"
              actions={job.status === 'completed' ? (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(job.result_md || '')
                      notify('Brief copied to the clipboard.', 'success')
                    } catch {
                      notify('The browser blocked clipboard access.', 'error')
                    }
                  }}
                >
                  <Icon name="copy" size={12} /> Copy
                </button>
              ) : null}
            />
            <div className="card-body">
              {job.status === 'completed' ? (
                <div className="stack" style={{ gap: 14 }}>
                  <Markdown text={job.result_md} />
                  {job.citations?.length ? (
                    <div className="stack" style={{ gap: 6 }}>
                      <span className="tiny faint">Sources used</span>
                      <div className="cite-chips">
                        {job.citations.map((citation) => (
                          <button type="button" key={citation.id} className="cite-chip" onClick={() => onOpenDocument(citation.id)} title={citation.title}>
                            <Icon name="file" size={11} />
                            <span>{citation.id}</span>
                            <Badge>{sourceLabel(citation.source_type)}</Badge>
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : (
                <div className="stack" style={{ gap: 10 }}>
                  <Skeleton width="72%" height={16} />
                  <Skeleton height={10} />
                  <Skeleton height={10} />
                  <Skeleton width="88%" height={10} />
                  <Skeleton width="64%" height={10} />
                </div>
              )}
            </div>
          </Card>
        </div>
      ) : null}

      <Card>
        <CardHeader
          title="Recent briefs"
          subtitle="Stored runs from this workspace"
          icon="clock"
          actions={<button type="button" className="btn btn-ghost btn-sm" onClick={loadRecent} aria-label="Reload briefs"><Icon name="refresh" size={12} /></button>}
        />
        <div className="card-body">
          {recentError ? (
            <ErrorState title="Could not load briefs" message={recentError.message} onRetry={loadRecent} />
          ) : recent.length ? (
            <div className="stack" style={{ gap: 2 }}>
              {recent.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className="health-row"
                  style={{ background: 'none', border: 'none', textAlign: 'left', width: '100%', cursor: 'pointer', padding: '10px 0' }}
                  onClick={() => openJob(item.id)}
                >
                  <span className="label" style={{ minWidth: 0, flex: 1, color: 'var(--text)' }}>{truncate(item.question, 72)}</span>
                  <span className="value row" style={{ gap: 8 }}>
                    <Badge tone={item.status === 'completed' ? 'accent' : item.status === 'failed' ? 'danger' : 'warn'}>{item.status}</Badge>
                    <span className="tiny faint">{relativeTime(item.started_at)}</span>
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <EmptyState icon="research" title="No briefs yet">
              Run the pipeline above; finished briefs stay listed here with their sources.
            </EmptyState>
          )}
        </div>
      </Card>
    </div>
  )
}
