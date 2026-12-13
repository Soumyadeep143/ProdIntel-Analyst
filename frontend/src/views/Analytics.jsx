import React, { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Card, CardHeader, EmptyState, ErrorState, Skeleton, Spinner } from '../components/ui.jsx'
import { BarList, QueryVolumeChart } from '../components/charts.jsx'
import { compactNumber, dateTime, ms, relativeTime, truncate } from '../lib/format.js'

export default function Analytics({ notify }) {
  const [stats, setStats] = useState(null)
  const [history, setHistory] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [evals, setEvals] = useState(null)
  const [evalError, setEvalError] = useState(null)
  const [runningEvals, setRunningEvals] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [statsData, historyData] = await Promise.all([
        api.stats(30),
        api.history({ limit: 20 }),
      ])
      setStats(statsData)
      setHistory(historyData)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const runEvals = async () => {
    setRunningEvals(true)
    setEvalError(null)
    try {
      setEvals(await api.runEvals(4))
    } catch (err) {
      setEvalError(err)
    } finally {
      setRunningEvals(false)
    }
  }

  const removeEntry = async (id) => {
    try {
      await api.deleteHistoryItem(id)
      notify('History entry removed.', 'success')
      const next = await api.history({ limit: 20 })
      setHistory(next)
    } catch (err) {
      notify(err.message, 'error')
    }
  }

  const clearAll = async () => {
    try {
      const result = await api.clearHistory()
      notify(`${result.deleted} history entries cleared.`, 'success')
      setHistory({ total: 0, items: [] })
      const next = await api.stats(30)
      setStats(next)
    } catch (err) {
      notify(err.message, 'error')
    }
  }

  if (loading && !stats) {
    return (
      <div className="stack" style={{ gap: 16 }}>
        <Card><div className="card-body"><Skeleton height={180} /></div></Card>
        <Card><div className="card-body"><Skeleton height={220} /></div></Card>
      </div>
    )
  }

  if (error) {
    return <Card><ErrorState title="Could not load analytics" message={error.message} code={error.code} onRetry={load} /></Card>
  }

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="grid grid-2">
        <Card>
          <CardHeader title="Usage" subtitle={`Last ${stats.window_days} days`} icon="analytics" />
          <div className="card-body stack" style={{ gap: 18 }}>
            <div className="kpi-inline">
              <div><span>Questions</span><strong>{compactNumber(stats.queries)}</strong></div>
              <div><span>Average</span><strong>{ms(stats.average_latency_ms)}</strong></div>
              <div><span>p95</span><strong>{ms(stats.p95_latency_ms)}</strong></div>
              <div><span>Sessions</span><strong>{compactNumber(stats.sessions)}</strong></div>
            </div>
            <QueryVolumeChart data={stats.queries_per_day || []} height={170} />
          </div>
        </Card>

        <Card>
          <CardHeader title="Models used" subtitle="Answers per model" icon="zap" />
          <div className="card-body">
            <BarList
              items={(stats.models || []).map((item) => ({ label: item.model, value: item.count }))}
              emptyLabel="No model calls recorded yet."
            />
            <div className="divider" style={{ margin: '16px 0' }} />
            <div className="stack" style={{ gap: 8 }}>
              <span className="tiny faint">Most cited documents</span>
              <BarList
                items={(stats.top_cited_documents || []).map((item) => ({ label: item.id, value: item.citations }))}
                emptyLabel="Citations appear once answers are generated."
              />
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Search history"
          subtitle="Every question the API answered, with its outcome"
          icon="clock"
          actions={
            <>
              <button type="button" className="btn btn-ghost btn-sm" onClick={load}><Icon name="refresh" size={12} /> Refresh</button>
              <button type="button" className="btn btn-sm btn-danger" onClick={clearAll} disabled={!history?.items?.length}>
                <Icon name="trash" size={12} /> Clear all
              </button>
            </>
          }
        />
        {history?.items?.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Question</th><th>Status</th><th className="num">Sources</th><th className="num">Latency</th><th>When</th><th /></tr>
              </thead>
              <tbody>
                {history.items.map((item) => (
                  <tr key={item.id}>
                    <td><div className="cell-title"><strong>{truncate(item.question, 88)}</strong><span>{item.model || 'no model call'}</span></div></td>
                    <td>
                      <Badge tone={item.status === 'ok' ? 'accent' : item.status === 'no_evidence' ? 'warn' : 'danger'}>
                        {item.status.replace('_', ' ')}
                      </Badge>
                    </td>
                    <td className="num">{item.citation_count}</td>
                    <td className="num">{ms(item.latency_ms)}</td>
                    <td className="faint tiny" title={dateTime(item.ts)}>{relativeTime(item.ts)}</td>
                    <td>
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => removeEntry(item.id)} aria-label="Delete entry">
                        <Icon name="trash" size={12} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState icon="clock" title="No questions recorded yet">
            Ask something in the Ask view and it will appear here with its citations and latency.
          </EmptyState>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Retrieval evaluation"
          subtitle="Runs the labelled cases against the live index"
          icon="shield"
          actions={
            <button type="button" className="btn btn-sm" onClick={runEvals} disabled={runningEvals}>
              {runningEvals ? <Spinner size={12} /> : <Icon name="zap" size={12} />}
              Run evaluation
            </button>
          }
        />
        <div className="card-body">
          {evalError ? (
            <ErrorState title="Evaluation failed" message={evalError.message} code={evalError.code} onRetry={runEvals} />
          ) : evals ? (
            <div className="stack" style={{ gap: 16 }}>
              <div className="kpi-inline">
                <div><span>Mean recall@k</span><strong>{evals.mean_recall}</strong></div>
                <div><span>Mean precision@k</span><strong>{evals.mean_precision}</strong></div>
                <div><span>MRR</span><strong>{evals.mrr}</strong></div>
                <div><span>Cases</span><strong>{evals.cases}</strong></div>
              </div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr><th>Case</th><th className="num">Recall</th><th className="num">Precision</th><th className="num">MRR</th><th>Retrieved</th></tr>
                  </thead>
                  <tbody>
                    {evals.results.map((row) => (
                      <tr key={row.question}>
                        <td><div className="cell-title"><strong>{truncate(row.question, 70)}</strong><span>gold: {row.gold.join(', ')}</span></div></td>
                        <td className="num">{row.recall}</td>
                        <td className="num">{row.precision}</td>
                        <td className="num">{row.mrr}</td>
                        <td className="mono faint tiny">{row.retrieved.join(', ')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <EmptyState icon="shield" title="No evaluation run in this session">
              The harness measures recall, precision and MRR against labelled questions over the bundled corpus.
            </EmptyState>
          )}
        </div>
      </Card>
    </div>
  )
}
