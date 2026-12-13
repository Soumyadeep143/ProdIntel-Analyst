import { useCallback, useEffect, useState } from 'react'
import { API_BASE, api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Banner, Card, CardHeader, CopyButton, ErrorState, KeyValue, Skeleton, Spinner } from '../components/ui.jsx'
import { dateTime, relativeTime } from '../lib/format.js'

export default function System({ health, refreshHealth, notify }) {
  const [detail, setDetail] = useState(null)
  const [info, setInfo] = useState(null)
  const [error, setError] = useState(null)
  const [probing, setProbing] = useState(false)
  const [loading, setLoading] = useState(true)
  const [checkedAt, setCheckedAt] = useState(null)

  const load = useCallback(async (probe = false) => {
    if (probe) setProbing(true)
    else setLoading(true)
    setError(null)
    try {
      const [healthData, infoData] = await Promise.all([api.health(probe), api.systemInfo()])
      setDetail(healthData)
      setInfo(infoData)
      setCheckedAt(new Date().toISOString())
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

  const rows = [
    ['Overall', <Badge key="o" tone={detail?.status === 'ok' ? 'mint' : 'warn'}>{detail?.status || '–'}</Badge>],
    ['Database', <Badge key="d" tone={database?.database === 'ok' ? 'mint' : 'danger'}>{database?.database || '–'} · {database?.fts_rows ?? 0} indexed chunks</Badge>],
    ['Backend', <span key="b" className="mono">{database?.backend || '–'}{database?.pgvector ? ` · pgvector ${database.pgvector}` : ''}</span>],
    ['Language model', <Badge key="m" tone={llmStatus === 'ok' ? 'mint' : llmStatus === 'not_configured' ? 'warn' : 'danger'}>{llmStatus === 'ok' ? detail.llm.resolved_model : llmStatus?.replace('_', ' ') || 'unknown'}</Badge>],
    ['Version', <span key="v" className="mono">{detail?.version} · Python {detail?.python}</span>],
    ['Uptime', <span key="u">{detail ? `${Math.round(detail.uptime_seconds / 60)} min` : '–'}</span>],
  ]

  return (
    <div className="page">
      <div className="grid split-even">
        <Card as="section">
          <CardHeader
            title="Service health"
            subtitle={detail ? `API ${API_BASE.replace('https://', '')}` : 'Loading'}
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
              <div className="stack" style={{ gap: 12 }} aria-busy="true">
                <Skeleton height={14} /><Skeleton height={14} /><Skeleton height={14} /><Skeleton width="60%" height={14} />
              </div>
            ) : (
              <div className="stack" style={{ gap: 0 }}>
                {rows.map(([label, value]) => (
                  <div className="health-row" key={label}>
                    <span className="label">{label}</span>
                    <span className="value">{value}</span>
                  </div>
                ))}
                {detail?.llm?.error ? (
                  <Banner tone="danger" icon="alert">
                    <strong>{detail.llm.error.code}</strong> {detail.llm.error.message}
                    {detail.llm.error.detail ? <div className="tiny faint" style={{ marginTop: 4 }}>{detail.llm.error.detail}</div> : null}
                  </Banner>
                ) : null}
                {checkedAt ? <span className="tiny faint" style={{ marginTop: 10 }}>Checked {relativeTime(checkedAt)}</span> : null}
              </div>
            )}
          </div>
        </Card>

        <Card as="section">
          <CardHeader title="Storage" subtitle="Where the knowledge base lives" icon="database" />
          <div className="card-body stack" style={{ gap: 12 }}>
            {storage ? (
              <>
                <div className="row-wrap">
                  <Badge tone={storage.mode === 'durable' ? 'mint' : 'warn'}>{storage.mode}</Badge>
                  <span className="tiny faint mono truncate">{storage.db_path}</span>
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

      <div className="grid split-even">
        <Card as="section">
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
                    <span className="micro">Chat-capable models on this key</span>
                    <div className="tag-cloud">
                      {detail.llm.chat_models.map((model) => (
                        <span key={model} className="code" style={model === detail.llm.resolved_model ? { borderColor: 'rgba(88,220,176,0.4)', color: '#93f0d2' } : undefined}>
                          {model}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}
              </>
            ) : <Skeleton height={80} />}
          </div>
        </Card>

        <Card as="section">
          <CardHeader title="Configuration" subtitle="Retrieval and limits" icon="sliders" />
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
                ['Rate limit', `${info.limits.requests_per_minute_per_ip} requests/min per IP`],
                ['Model calls', `${info.limits.model_calls_per_minute_per_ip} per minute per IP`],
                ['API key', info.limits.api_key_required ? `required on model endpoints (${info.limits.api_key_header})` : 'not required (public demo)'],
              ]} />
            ) : <Skeleton height={100} />}
          </div>
        </Card>
      </div>

      <Card as="section">
        <CardHeader title="Endpoints" subtitle="For uptime monitors, cold-start checks and API clients" icon="link" />
        <div className="card-body stack" style={{ gap: 12 }}>
          {[
            ['Liveness', `${API_BASE}/health`, 'Fast check, no model call'],
            ['Detailed health', `${API_BASE}/api/health`, 'Add ?probe=true for a live model check'],
            ['OpenAPI docs', `${API_BASE}/docs`, 'Interactive schema'],
          ].map(([label, url, note]) => (
            <div key={label} className="spread" style={{ gap: 10, flexWrap: 'wrap' }}>
              <div className="stack" style={{ gap: 2 }}>
                <span className="micro">{label}</span>
                <a className="code" href={url} target="_blank" rel="noreferrer">{url}</a>
                <span className="tiny faint">{note}</span>
              </div>
              <CopyButton text={url} label="Copy URL" notify={notify} />
            </div>
          ))}
          <p className="tiny faint">
            {health?.version ? `UI built against API ${health.version}. ` : ''}
            Every figure on this page is read from the live API on load, not cached in the browser.
          </p>
        </div>
      </Card>
    </div>
  )
}
