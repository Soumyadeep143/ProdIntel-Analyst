import React, { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Banner, Card, CardHeader, EmptyState, ErrorState, Skeleton, Stat } from '../components/ui.jsx'
import { BarList, Donut, PALETTE, QueryVolumeChart, Sparkline } from '../components/charts.jsx'
import { compactNumber, ms, relativeTime, sourceLabel, truncate } from '../lib/format.js'

export default function Overview({ health, onNavigate, onOpenDocument }) {
  const [stats, setStats] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setStats(await api.stats(14))
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  if (loading && !stats) {
    return (
      <div className="stack" style={{ gap: 16 }}>
        <div className="grid grid-4">
          {[0, 1, 2, 3].map((key) => (
            <div className="stat" key={key}>
              <Skeleton width="52%" height={11} />
              <Skeleton width="38%" height={26} />
              <Skeleton width="70%" height={11} />
            </div>
          ))}
        </div>
        <div className="grid grid-2-1">
          <Card><div className="card-body"><Skeleton height={190} /></div></Card>
          <Card><div className="card-body"><Skeleton height={190} /></div></Card>
        </div>
      </div>
    )
  }

  if (error) {
    return <Card><ErrorState title="Could not load analytics" message={error.message} code={error.code} onRetry={load} /></Card>
  }

  const volume = stats.queries_per_day || []
  const volumeValues = volume.map((item) => item.count)
  const sources = (stats.source_types || []).map((item, index) => ({
    label: sourceLabel(item.source_type),
    value: item.count,
    color: PALETTE[index % PALETTE.length],
  }))
  const totalSourceCount = sources.reduce((sum, item) => sum + item.value, 0)
  const sampleCount = stats.sample_documents || 0
  const uploadCount = stats.uploads || 0

  return (
    <div className="stack" style={{ gap: 16 }}>
      {sampleCount > 0 ? (
        <Banner tone="info" icon="info">
          <strong>{sampleCount} sample documents</strong> are loaded from the bundled demo corpus so the
          workspace is never empty. They are labelled <em>Sample data</em> everywhere. Upload your own
          documents to analyse real material alongside them.
        </Banner>
      ) : null}

      <div className="grid grid-4">
        <Stat
          label="Documents"
          icon="layers"
          value={compactNumber(stats.documents)}
          foot={<><Badge tone="accent">{uploadCount} uploaded</Badge><span>{sampleCount} sample</span></>}
        />
        <Stat
          label="Indexed chunks"
          icon="database"
          value={compactNumber(stats.chunks)}
          foot={<span>Last indexed {relativeTime(stats.last_indexed_at)}</span>}
        />
        <Stat
          label="Questions answered"
          icon="ask"
          value={compactNumber(stats.queries)}
          spark={<Sparkline values={volumeValues} />}
          foot={<span>{volume.reduce((sum, item) => sum + item.count, 0)} in the last {stats.window_days} days</span>}
        />
        <Stat
          label="Answer latency"
          icon="clock"
          value={ms(stats.average_latency_ms)}
          foot={<span>p95 {ms(stats.p95_latency_ms)} · {health?.llm?.resolved_model || 'model pending'}</span>}
        />
      </div>

      <div className="grid grid-2-1">
        <Card>
          <CardHeader
            title="Question volume"
            subtitle={`Questions per day, last ${stats.window_days} days`}
            icon="analytics"
            actions={<button type="button" className="btn btn-ghost btn-sm" onClick={load}><Icon name="refresh" size={13} /> Refresh</button>}
          />
          <div className="card-body">
            <QueryVolumeChart data={volume} />
          </div>
        </Card>

        <Card>
          <CardHeader title="Knowledge base" subtitle="Documents by source" icon="layers" />
          <div className="card-body">
            {sources.length ? (
              <div className="stack" style={{ gap: 16 }}>
                <div style={{ display: 'grid', placeItems: 'center' }}>
                  <Donut slices={sources} />
                </div>
                <div className="legend" style={{ flexDirection: 'column', gap: 8 }}>
                  {sources.map((slice) => (
                    <div className="legend-item" key={slice.label} style={{ width: '100%' }}>
                      <span className="legend-swatch" style={{ background: slice.color }} />
                      <span>{slice.label}</span>
                      <span className="legend-value">{Math.round((slice.value / totalSourceCount) * 100)}%</span>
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

      <div className="grid grid-2">
        <Card>
          <CardHeader title="Most cited documents" subtitle="Where answers draw their evidence" icon="file" />
          <div className="card-body">
            {stats.top_cited_documents?.length ? (
              <div className="stack" style={{ gap: 2 }}>
                {stats.top_cited_documents.map((doc) => (
                  <button
                    key={doc.id}
                    type="button"
                    className="health-row"
                    style={{ background: 'none', border: 'none', width: '100%', textAlign: 'left', cursor: 'pointer', padding: '10px 0' }}
                    onClick={() => onOpenDocument(doc.id)}
                  >
                    <Badge mono tone="accent">{doc.id}</Badge>
                    <span className="label" style={{ minWidth: 0, flex: 1, color: 'var(--text)' }}>{truncate(doc.title, 58)}</span>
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

        <Card>
          <CardHeader
            title="Recent questions"
            subtitle="Latest activity in the workspace"
            icon="ask"
            actions={<button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('analytics')}>View all</button>}
          />
          <div className="card-body">
            {stats.recent_queries?.length ? (
              <div className="stack" style={{ gap: 2 }}>
                {stats.recent_queries.map((item) => (
                  <div className="health-row" key={item.id}>
                    <span className="label" style={{ minWidth: 0, flex: 1, color: 'var(--text)' }}>{truncate(item.question, 64)}</span>
                    <span className="value stack" style={{ gap: 2, alignItems: 'flex-end' }}>
                      <Badge tone={item.status === 'ok' ? 'accent' : item.status === 'no_evidence' ? 'warn' : 'danger'}>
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

      <div className="grid grid-2">
        <Card>
          <CardHeader title="Ingestion activity" subtitle="Real runs recorded by the API" icon="upload" />
          <div className="card-body">
            {stats.ingest_jobs?.length ? (
              <div className="stack" style={{ gap: 10 }}>
                {stats.ingest_jobs.map((job) => (
                  <div className="spread" key={job.id}>
                    <div className="stack" style={{ gap: 2, minWidth: 0 }}>
                      <span style={{ fontSize: 12.6 }}>{job.kind}</span>
                      <span className="tiny faint">{job.detail || `${job.documents} documents · ${job.chunks} chunks`}</span>
                    </div>
                    <div className="row" style={{ gap: 8 }}>
                      <Badge tone={job.status === 'completed' ? 'accent' : job.status === 'running' ? 'warn' : 'danger'}>{job.status}</Badge>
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

        <Card>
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
