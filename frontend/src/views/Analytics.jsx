import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Card, CardHeader, EmptyState, ErrorState, Kpi, Skeleton, Spinner } from '../components/ui.jsx'
import { BarList, Gauge, VolumeChart } from '../components/charts.jsx'
import { dateTime, ms, relativeTime, truncate } from '../lib/format.js'
import { revealProps } from '../lib/motion.js'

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
      const [statsData, historyData] = await Promise.all([api.stats(30), api.history({ limit: 20 })])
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
      notify('History entry removed.')
      setHistory(await api.history({ limit: 20 }))
    } catch (err) {
      notify(err.message, 'error')
    }
  }

  const clearAll = async () => {
    try {
      const result = await api.clearHistory()
      notify(`${result.deleted} history entries cleared.`)
      setHistory({ total: 0, items: [] })
      setStats(await api.stats(30))
    } catch (err) {
      notify(err.message, 'error')
    }
  }

  if (loading && !stats) {
    return (
      <div className="stack" style={{ gap: 16 }} aria-busy="true">
        <Card><div className="card-body"><Skeleton height={180} /></div></Card>
        <Card><div className="card-body"><Skeleton height={220} /></div></Card>
      </div>
    )
  }

  if (error) {
    return <Card><ErrorState title="Could not load analytics" message={error.message} code={error.code} onRetry={load} /></Card>
  }

  return (
    <div className="page">
      <div className="kpi-grid" {...revealProps(0)}>
        <Kpi label="Questions" icon="ask" value={stats.queries} foot={<span>Last {stats.window_days} days</span>} />
        <Kpi label="Average latency" icon="clock" value={stats.average_latency_ms} format={(value) => ms(value)} foot={<span>p95 {ms(stats.p95_latency_ms)}</span>} />
        <Kpi label="Sessions" icon="users" value={stats.sessions} foot={<span>Distinct session ids</span>} />
        <Kpi label="Documents" icon="layers" value={stats.documents} foot={<span>{stats.chunks} chunks indexed</span>} />
      </div>

      <div className="grid split">
        <Card as="section">
          <CardHeader title="Question volume" subtitle={`Questions per day, last ${stats.window_days} days`} icon="analytics" />
          <div className="card-body">
            <VolumeChart data={stats.queries_per_day || []} height={190} />
          </div>
        </Card>

        <Card as="section">
          <CardHeader title="Where answers come from" subtitle="Models used and documents cited" icon="zap" />
          <div className="card-body stack" style={{ gap: 16 }}>
            <div className="stack" style={{ gap: 8 }}>
              <span className="micro">Answers per model</span>
              <BarList
                items={(stats.models || []).map((item) => ({ label: item.model, value: item.count }))}
                emptyLabel="No model calls recorded yet."
              />
            </div>
            <hr className="divider" />
            <div className="stack" style={{ gap: 8 }}>
              <span className="micro">Most cited documents</span>
              <BarList
                items={(stats.top_cited_documents || []).map((item) => ({ label: item.id, value: item.citations }))}
                emptyLabel="Citations appear once answers are generated."
              />
            </div>
          </div>
        </Card>
      </div>

      <Card as="section">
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
              <caption className="sr-only">Search history</caption>
              <thead>
                <tr>
                  <th scope="col">Question</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="right">Sources</th>
                  <th scope="col" className="right">Latency</th>
                  <th scope="col">When</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {history.items.map((item) => (
                  <tr key={item.id}>
                    <td className="cell-main">
                      <div className="cell-stack">
                        <strong>{truncate(item.question, 88)}</strong>
                        <span>{item.model || 'no model call'}</span>
                      </div>
                    </td>
                    <td data-label="Status">
                      <Badge tone={item.status === 'ok' ? 'mint' : item.status === 'no_evidence' ? 'warn' : 'danger'}>
                        {item.status.replace('_', ' ')}
                      </Badge>
                    </td>
                    <td data-label="Sources" className="right num">{item.citation_count}</td>
                    <td data-label="Latency" className="right num">{ms(item.latency_ms)}</td>
                    <td data-label="When" className="faint tiny" title={dateTime(item.ts)}>{relativeTime(item.ts)}</td>
                    <td data-label="">
                      <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => removeEntry(item.id)} aria-label={`Delete entry: ${truncate(item.question, 40)}`}>
                        <Icon name="trash" size={13} />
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

      <Card as="section">
        <CardHeader
          title="Retrieval evaluation"
          subtitle="Runs the labelled cases against the live index"
          icon="target"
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
            <div className="stack" style={{ gap: 18 }}>
              <div className="row-wrap" style={{ justifyContent: 'space-around', gap: 18 }}>
                <Gauge value={evals.mean_recall} label="Mean recall@k" />
                <Gauge value={evals.mean_precision} label="Mean precision@k" />
                <Gauge value={evals.mrr} label="MRR" />
                <div className="stack" style={{ gap: 2, alignItems: 'center' }}>
                  <span style={{ fontSize: '1.6rem', fontWeight: 640, letterSpacing: '-0.03em' }}>{evals.cases}</span>
                  <span className="micro">Cases</span>
                </div>
              </div>
              <div className="table-wrap">
                <table className="table">
                  <caption className="sr-only">Evaluation results per case</caption>
                  <thead>
                    <tr>
                      <th scope="col">Case</th>
                      <th scope="col" className="right">Recall</th>
                      <th scope="col" className="right">Precision</th>
                      <th scope="col" className="right">MRR</th>
                      <th scope="col">Retrieved</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evals.results.map((row) => (
                      <tr key={row.question}>
                        <td className="cell-main">
                          <div className="cell-stack">
                            <strong>{truncate(row.question, 70)}</strong>
                            <span>gold: {row.gold.join(', ')}</span>
                          </div>
                        </td>
                        <td data-label="Recall" className="right num">{row.recall}</td>
                        <td data-label="Precision" className="right num">{row.precision}</td>
                        <td data-label="MRR" className="right num">{row.mrr}</td>
                        <td data-label="Retrieved" className="mono faint tiny">{row.retrieved.join(', ')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <EmptyState icon="target" title="No evaluation run in this session">
              The harness measures recall, precision and MRR against labelled questions over the bundled corpus.
              Numbers appear only after a real run.
            </EmptyState>
          )}
        </div>
      </Card>
    </div>
  )
}
