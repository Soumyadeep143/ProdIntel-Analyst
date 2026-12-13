import React, { useCallback, useEffect, useState } from 'react'
import { API_BASE, api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Banner, Card, CardHeader, ErrorState, KeyValue, Skeleton, Spinner } from '../components/ui.jsx'
import { dateTime, relativeTime } from '../lib/format.js'

export default function System({ health, refreshHealth }) {
  const [detail, setDetail] = useState(null)
  const [info, setInfo] = useState(null)
  const [error, setError] = useState(null)
  const [probing, setProbing] = useState(false)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async (probe = false) => {
    if (probe) setProbing(true)
    else setLoading(true)
    setError(null)
    try {
      const [healthData, infoData] = await Promise.all([api.health(probe), api.systemInfo()])
      setDetail(healthData)
      setInfo(infoData)
      refreshHealth?.()
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
      setProbing(false)
    }
  }, [refreshHealth])

  useEffect(() => { load(false) }, [load])

  if (error && !detail) {
    return <Card><ErrorState title="Could not read system health" message={error.message} code={error.code} onRetry={() => load(false)} /></Card>
  }

  const llmStatus = detail?.llm?.status
  const storage = detail?.storage
  const database = detail?.database

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="grid grid-2">
        <Card>
          <CardHeader
            title="Service health"
            subtitle={detail ? `API ${API_BASE}` : 'Loading'}
            icon="system"
            actions={
              <button type="button" className="btn btn-sm" onClick={() => load(true)} disabled={probing}>
                {probing ? <Spinner size={12} /> : <Icon name="refresh" size={12} />}
                Live check
              </button>
            }
          />
          <div className="card-body">
            {loading && !detail ? (
              <div className="stack" style={{ gap: 12 }}>
                <Skeleton height={14} /><Skeleton height={14} /><Skeleton height={14} /><Skeleton width="60%" height={14} />
              </div>
            ) : (
              <div className="stack" style={{ gap: 0 }}>
                <div className="health-row">
                  <span className="label">Overall</span>
                  <span className="value">
                    <Badge tone={detail.status === 'ok' ? 'accent' : 'warn'}>{detail.status}</Badge>
                  </span>
                </div>
                <div className="health-row">
                  <span className="label">Database</span>
                  <span className="value">
                    <Badge tone={database?.database === 'ok' ? 'accent' : 'danger'}>
                      {database?.database} · {database?.fts_rows ?? 0} indexed chunks
                    </Badge>
                  </span>
                </div>
                <div className="health-row">
                  <span className="label">Language model</span>
                  <span className="value">
                    <Badge tone={llmStatus === 'ok' ? 'accent' : llmStatus === 'not_configured' ? 'warn' : 'danger'}>
                      {llmStatus === 'ok' ? detail.llm.resolved_model : llmStatus?.replace('_', ' ') || 'unknown'}
                    </Badge>
                  </span>
                </div>
                <div className="health-row">
                  <span className="label">Version</span>
                  <span className="value mono">{detail.version} · Python {detail.python}</span>
                </div>
                <div className="health-row">
                  <span className="label">Uptime</span>
                  <span className="value">{Math.round(detail.uptime_seconds / 60)} min</span>
                </div>
                {detail.llm?.error ? (
                  <Banner tone="danger" icon="alert">
                    <strong>{detail.llm.error.code}</strong> {detail.llm.error.message}
                    {detail.llm.error.detail ? <div className="tiny faint" style={{ marginTop: 4 }}>{detail.llm.error.detail}</div> : null}
                  </Banner>
                ) : null}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader title="Storage" subtitle="Where the knowledge base lives" icon="database" />
          <div className="card-body stack" style={{ gap: 12 }}>
            {storage ? (
              <>
                <div className="row" style={{ gap: 8 }}>
                  <Badge tone={storage.mode === 'durable' ? 'accent' : 'warn'}>{storage.mode}</Badge>
                  <span className="tiny faint">{storage.db_path}</span>
                </div>
                <Banner tone={storage.mode === 'durable' ? 'info' : 'warn'} icon={storage.mode === 'durable' ? 'check' : 'alert'}>
                  {storage.note}
                </Banner>
              </>
            ) : (
              <Skeleton height={60} />
            )}
            {detail?.counts ? (
              <KeyValue rows={[
                ['Documents', `${detail.counts.documents} (${detail.counts.uploads} uploaded, ${detail.counts.sample_documents} sample)`],
                ['Chunks', detail.counts.chunks],
                ['Questions', detail.counts.queries],
                ['Sessions', detail.counts.sessions],
                ['Last indexed', detail.counts.last_indexed_at ? dateTime(detail.counts.last_indexed_at) : '—'],
              ]} />
            ) : null}
          </div>
        </Card>
      </div>

      <div className="grid grid-2">
        <Card>
          <CardHeader title="Model access" subtitle="What this key can call" icon="zap" />
          <div className="card-body stack" style={{ gap: 12 }}>
            {detail?.llm ? (
              <>
                <KeyValue rows={[
                  ['Configured', detail.llm.configured ? 'yes' : 'no'],
                  ['Pinned model', detail.llm.model_setting || 'automatic'],
                  ['Resolved model', detail.llm.resolved_model || '—'],
                  ['Models available', detail.llm.models_available ?? '—'],
                ]} />
                {detail.llm.chat_models?.length ? (
                  <div className="stack" style={{ gap: 6 }}>
                    <span className="tiny faint">Chat-capable models on this key</span>
                    <div className="tag-cloud">
                      {detail.llm.chat_models.map((model) => (
                        <span key={model} className={`code-inline ${model === detail.llm.resolved_model ? 'badge-accent' : ''}`}>{model}</span>
                      ))}
                    </div>
                  </div>
                ) : null}
              </>
            ) : <Skeleton height={80} />}
          </div>
        </Card>

        <Card>
          <CardHeader title="Configuration" subtitle="Retrieval and limits" icon="shield" />
          <div className="card-body">
            {info ? (
              <KeyValue rows={[
                ['Retrieval', info.retrieval.method],
                ['Top-k', info.retrieval.top_k],
                ['Chunk size', `${info.retrieval.chunk_size} chars, ${info.retrieval.chunk_overlap} overlap`],
                ['Upload limit', `${info.limits.max_upload_mb} MB`],
                ['File types', info.limits.allowed_extensions.join(', ')],
                ['Batch limit', `${info.limits.max_batch_documents} documents`],
                ['Sample corpus', info.sample_version],
              ]} />
            ) : <Skeleton height={100} />}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Health endpoint" subtitle="For uptime monitors and cold-start checks" icon="external" />
        <div className="card-body stack" style={{ gap: 10 }}>
          <div className="stack" style={{ gap: 4 }}>
            <span className="tiny faint">Liveness (fast, no model call)</span>
            <code className="code-inline">{API_BASE}/health</code>
          </div>
          <div className="stack" style={{ gap: 4 }}>
            <span className="tiny faint">Detailed health (add ?probe=true for a live model check)</span>
            <code className="code-inline">{API_BASE}/api/health</code>
          </div>
          <div className="stack" style={{ gap: 4 }}>
            <span className="tiny faint">OpenAPI docs</span>
            <a className="code-inline" href={`${API_BASE}/docs`} target="_blank" rel="noreferrer">{API_BASE}/docs</a>
          </div>
          <div className="tiny faint">Checked {relativeTime(new Date().toISOString())}{health?.version ? ` · UI build against API ${health.version}` : ''}</div>
        </div>
      </Card>
    </div>
  )
}
