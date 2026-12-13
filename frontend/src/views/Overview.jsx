import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Banner, Card, CardHeader, EmptyState, ErrorState, Kpi, SlowNotice } from '../components/ui.jsx'
import { BarList, Donut, Sparkline, VolumeChart } from '../components/charts.jsx'
import { PALETTE } from '../lib/palette.js'
import KnowledgeMap from '../components/KnowledgeMap.jsx'
import { compactNumber, ms, relativeTime, sourceLabel, truncate } from '../lib/format.js'
import { revealProps, useReveal } from '../lib/motion.js'

const EMPTY_STATS = {
  documents: null,
  chunks: null,
  queries: null,
  average_latency_ms: null,
  p95_latency_ms: null,
  window_days: 14,
  queries_per_day: [],
  source_types: [],
  top_cited_documents: [],
  recent_questions: [],
  last_indexed_at: null,
}

export default function Overview({ health, onNavigate, onOpenDocument, refreshSignal }) {
  const [stats, setStats] = useState(null)
  const [documents, setDocuments] = useState([])
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const mapRef = useReveal()

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [statsData, docs] = await Promise.all([api.stats(14), api.documents({ limit: 200 })])
      setStats(statsData)
      setDocuments(docs.items || [])
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load, refreshSignal])

  if (error) {
    return <Card><ErrorState title="Could not load analytics" message={error.message} code={error.code} onRetry={load} /></Card>
  }

  // The page renders its real layout from the first paint, with the values absent until
  // they arrive: an em dash stands in for a number, and nothing is added or removed when
  // the data lands. A skeleton tree swapped for a different tree is what made the page jump.
  const s = stats || EMPTY_STATS

  const volume = s.queries_per_day || []
  const volumeValues = volume.map((item) => item.count)
  const sources = (s.source_types || []).map((item, index) => ({
    label: sourceLabel(item.source_type),
    value: item.count,
    color: PALETTE[index % PALETTE.length],
  }))
  const totalSources = sources.reduce((sum, item) => sum + item.value, 0)
  const sampleCount = s.sample_documents || 0
  const uploadCount = s.uploads || 0

  return (
    <div className="page">
      {loading ? <SlowNotice /> : null}
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-media" aria-hidden="true" />
        <div className="hero-inner">
          <div className="hero-copy">
            <span className="eyebrow">Grounded product intelligence</span>
            <h1 className="display" id="hero-title">
              Every answer, <em>traceable</em> to your own evidence.
            </h1>
            <p className="lede">
              Ask across support tickets, issues, PRDs, release notes and customer research. Retrieval runs
              first, the model only sees what was retrieved, and each claim carries the document it came from.
            </p>
            <div className="hero-actions">
              <button type="button" className="btn btn-primary btn-lg" onClick={() => onNavigate('ask')}>
                <Icon name="ask" size={15} /> Ask the knowledge base
              </button>
              <button type="button" className="btn btn-lg" onClick={() => onNavigate('knowledge')}>
                <Icon name="upload" size={15} /> Ingest documents
              </button>
            </div>
          </div>
          <div className="hero-metrics">
            <div className="hero-metric"><span>Documents</span><strong>{compactNumber(s.documents)}</strong></div>
            <div className="hero-metric"><span>Chunks</span><strong>{compactNumber(s.chunks)}</strong></div>
            <div className="hero-metric"><span>Questions</span><strong>{compactNumber(s.queries)}</strong></div>
            <div className="hero-metric"><span>Avg latency</span><strong>{ms(s.average_latency_ms)}</strong></div>
          </div>
        </div>
      </section>

      {sampleCount > 0 ? (
        <Banner tone="info" icon="info">
          <strong>{sampleCount} sample documents</strong> are loaded from the bundled demo corpus so the workspace
          is never empty, and they are labelled <em>Sample data</em> everywhere. Upload your own files to analyse
          real material alongside them.
        </Banner>
      ) : null}

      <div className="kpi-grid" {...revealProps(0)}>
        <Kpi
          label="Documents"
          icon="layers"
          value={s.documents}
          foot={<><Badge tone="mint">{uploadCount} uploaded</Badge><span>{sampleCount} sample</span></>}
        />
        <Kpi
          label="Indexed chunks"
          icon="database"
          value={s.chunks}
          foot={<span>Last indexed {relativeTime(s.last_indexed_at)}</span>}
        />
        <Kpi
          label="Questions answered"
          icon="ask"
          value={s.queries}
          spark={<Sparkline values={volumeValues} />}
          foot={<span>{volume.reduce((sum, item) => sum + item.count, 0)} in the last {s.window_days} days</span>}
        />
        <Kpi
          label="Answer latency"
          icon="clock"
          value={s.average_latency_ms}
          format={(value) => ms(value)}
          foot={<span>p95 {ms(s.p95_latency_ms)} · {health?.llm?.resolved_model?.split('/').pop() || 'model pending'}</span>}
        />
      </div>

      <div className="grid split">
        <Card as="section">
          <CardHeader
            title="Question volume"
            subtitle={`Questions per day, last ${s.window_days} days`}
            icon="analytics"
            actions={<button type="button" className="btn btn-ghost btn-sm" onClick={load}><Icon name="refresh" size={13} /> Refresh</button>}
          />
          <div className="card-body">
            <VolumeChart data={volume} />
          </div>
        </Card>

        <Card as="section">
          <CardHeader title="Knowledge base" subtitle="Documents by source type" icon="layers" />
          <div className="card-body">
            {sources.length ? (
              <div className="stack" style={{ gap: 16 }}>
                <div style={{ display: 'grid', placeItems: 'center' }}>
                  <Donut slices={sources} />
                </div>
                <div className="chart-legend" style={{ flexDirection: 'column', gap: 8 }}>
                  {sources.map((slice) => (
                    <div className="legend-item" key={slice.label} style={{ width: '100%' }}>
                      <span className="legend-swatch" style={{ background: slice.color }} />
                      <span>{slice.label}</span>
                      <span className="legend-value">{Math.round((slice.value / totalSources) * 100)}%</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <EmptyState icon="layers" title="No documents yet">
                Upload a file or re-seed the sample corpus to build the knowledge base.
              </EmptyState>
            )}
          </div>
        </Card>
      </div>

      <Card as="section" ref={mapRef} data-reveal>
        <CardHeader
          title="Corpus map"
          subtitle="Every indexed document, grouped by source type and sized by chunk count"
          icon="grid"
          actions={<button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('knowledge')}>Manage <Icon name="arrowRight" size={12} /></button>}
        />
        <div className="card-body">
          <KnowledgeMap documents={documents} onSelect={onOpenDocument} />
        </div>
      </Card>

      <div className="grid split-even">
        <Card as="section">
          <CardHeader title="Most cited documents" subtitle="Where answers draw their evidence" icon="quote" />
          <div className="card-body">
            {s.top_cited_documents?.length ? (
              <div className="stack" style={{ gap: 2 }}>
                {s.top_cited_documents.map((doc) => (
                  <button key={doc.id} type="button" className="health-row" onClick={() => onOpenDocument(doc.id)}>
                    <Badge mono tone="accent">{doc.id}</Badge>
                    <span className="label truncate" style={{ flex: 1, color: 'var(--text)' }}>{truncate(doc.title, 58)}</span>
                    <span className="value"><Badge tone="info">{doc.citations} citations</Badge></span>
                  </button>
                ))}
              </div>
            ) : (
              <EmptyState icon="search" title="No citations yet">
                Cited documents appear here once questions start returning evidence.
              </EmptyState>
            )}
          </div>
        </Card>

        <Card as="section">
          <CardHeader
            title="Recent questions"
            subtitle="Latest activity in this workspace"
            icon="ask"
            actions={<button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('analytics')}>View all</button>}
          />
          <div className="card-body">
            {s.recent_queries?.length ? (
              <div className="stack" style={{ gap: 2 }}>
                {s.recent_queries.map((item) => (
                  <div className="health-row" key={item.id}>
                    <span className="label truncate" style={{ flex: 1, color: 'var(--text)' }}>{truncate(item.question, 64)}</span>
                    <span className="value stack" style={{ gap: 2, alignItems: 'flex-end' }}>
                      <Badge tone={item.status === 'ok' ? 'mint' : item.status === 'no_evidence' ? 'warn' : 'danger'}>
                        {item.status === 'ok' ? `${item.citation_count} sources` : item.status.replace('_', ' ')}
                      </Badge>
                      <span className="tiny faint">{relativeTime(item.ts)}</span>
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState icon="ask" title="No questions asked yet" action={
                <button type="button" className="btn btn-primary btn-sm" onClick={() => onNavigate('ask')}>
                  Ask the first question
                </button>
              }>
                Answers are grounded in your documents and cite the source of every claim.
              </EmptyState>
            )}
          </div>
        </Card>
      </div>

      <div className="grid split-even">
        <Card as="section">
          <CardHeader title="Ingestion activity" subtitle="Runs recorded by the API" icon="upload" />
          <div className="card-body">
            {s.ingest_jobs?.length ? (
              <div className="stack" style={{ gap: 12 }}>
                {s.ingest_jobs.map((job) => (
                  <div className="spread" key={job.id}>
                    <div className="stack" style={{ gap: 2 }}>
                      <span style={{ fontSize: 'var(--fs-sm)' }}>{job.kind}</span>
                      <span className="tiny faint">{job.detail || `${job.documents} documents · ${job.chunks} chunks`}</span>
                    </div>
                    <div className="row" style={{ gap: 8 }}>
                      <Badge tone={job.status === 'completed' ? 'mint' : job.status === 'running' ? 'warn' : 'danger'}>{job.status}</Badge>
                      <span className="tiny faint">{relativeTime(job.started_at)}</span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState icon="upload" title="No ingestion runs recorded" />
            )}
          </div>
        </Card>

        <Card as="section">
          <CardHeader title="Source mix" subtitle="Where your evidence comes from" icon="database" />
          <div className="card-body">
            <BarList
              items={sources.map((slice) => ({ label: slice.label, value: slice.value }))}
              emptyLabel="Upload documents to see the source mix."
            />
          </div>
        </Card>
      </div>
    </div>
  )
}
