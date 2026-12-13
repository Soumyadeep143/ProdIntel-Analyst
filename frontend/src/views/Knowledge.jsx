import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import Icon from '../components/icons.jsx'
import { Badge, Banner, Card, CardHeader, EmptyState, ErrorState, Skeleton, Spinner } from '../components/ui.jsx'
import { compactNumber, relativeTime, sourceLabel } from '../lib/format.js'

const PAGE_SIZE = 12
const ACCEPT = '.txt,.md,.json,.csv,.docx,.pdf'

export default function Knowledge({ sourceTypes, notify, onOpenDocument, refreshSignal }) {
  const [documents, setDocuments] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [query, setQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [sourceType, setSourceType] = useState('')
  const [dataset, setDataset] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [uploads, setUploads] = useState([])
  const [uploading, setUploading] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [reseeding, setReseeding] = useState(false)
  const [jobs, setJobs] = useState([])
  const inputRef = useRef(null)

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query), 280)
    return () => clearTimeout(timer)
  }, [query])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [listing, jobList] = await Promise.all([
        api.documents({
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
          q: debouncedQuery || undefined,
          source_type: sourceType || undefined,
          dataset: dataset || undefined,
        }),
        api.ingestJobs(5),
      ])
      setDocuments(listing.items || [])
      setTotal(listing.total || 0)
      setJobs(jobList.items || [])
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [page, debouncedQuery, sourceType, dataset])

  useEffect(() => { load() }, [load, refreshSignal])
  useEffect(() => { setPage(0) }, [debouncedQuery, sourceType, dataset])

  const handleFiles = useCallback(async (fileList) => {
    const files = Array.from(fileList || [])
    if (!files.length) return
    setUploading(true)
    for (const file of files) {
      const entry = { id: `${file.name}-${Date.now()}`, name: file.name, size: file.size, state: 'uploading', message: '' }
      setUploads((prev) => [entry, ...prev])
      try {
        const result = await api.upload(file, {})
        setUploads((prev) => prev.map((item) => item.id === entry.id
          ? { ...item, state: 'ok', message: `${result.chunks} chunk${result.chunks === 1 ? '' : 's'} indexed` }
          : item))
        notify(`${file.name} indexed (${result.chunks} chunks).`, 'success')
      } catch (err) {
        setUploads((prev) => prev.map((item) => item.id === entry.id
          ? { ...item, state: 'error', message: err.message }
          : item))
        notify(`${file.name}: ${err.message}`, 'error')
      }
    }
    setUploading(false)
    setPage(0)
    load()
  }, [notify, load])

  const onDrop = (event) => {
    event.preventDefault()
    setDragging(false)
    handleFiles(event.dataTransfer.files)
  }

  const reseed = async () => {
    setReseeding(true)
    try {
      const result = await api.reseedSample()
      notify(`Sample corpus re-seeded: ${result.documents} documents, ${result.chunks} chunks.`, 'success')
      load()
    } catch (err) {
      notify(err.message, 'error')
    } finally {
      setReseeding(false)
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <div className="stack" style={{ gap: 16 }}>
      <Card>
        <CardHeader
          title="Ingest documents"
          subtitle="TXT, Markdown, JSON, CSV, DOCX and text-based PDF up to 10 MB each"
          icon="upload"
          actions={
            <button type="button" className="btn btn-sm" onClick={reseed} disabled={reseeding}>
              {reseeding ? <Spinner size={12} /> : <Icon name="database" size={13} />}
              Re-seed sample corpus
            </button>
          }
        />
        <div className="card-body">
          <label
            className={`dropzone ${dragging ? 'dragging' : ''}`}
            onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPT}
              multiple
              onChange={(event) => { handleFiles(event.target.files); event.target.value = '' }}
              disabled={uploading}
            />
            <Icon name={uploading ? 'loader' : 'upload'} size={20} className={uploading ? 'spin' : ''} />
            <strong>{uploading ? 'Indexing…' : 'Drop files here or click to choose'}</strong>
            <span>Files are parsed, chunked and indexed immediately. Duplicates and unreadable files are rejected with a reason.</span>
          </label>

          {uploads.length ? (
            <div className="upload-list">
              {uploads.slice(0, 6).map((item) => (
                <div key={item.id} className={`upload-item ${item.state === 'error' ? 'error' : item.state === 'ok' ? 'ok' : ''}`}>
                  <Icon name={item.state === 'error' ? 'alert' : item.state === 'ok' ? 'check' : 'loader'} size={13} className={item.state === 'uploading' ? 'spin' : ''} />
                  <span className="name">{item.name}</span>
                  <span className="reason">{item.message || 'uploading…'}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </Card>

      <Card>
        <div className="toolbar">
          <div className="search-wrap">
            <Icon name="search" size={14} />
            <input
              className="input"
              placeholder="Search titles and text"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Search documents"
            />
          </div>
          <select className="select" value={sourceType} onChange={(event) => setSourceType(event.target.value)} aria-label="Source type">
            <option value="">All source types</option>
            {(sourceTypes || []).map((item) => (
              <option key={item.source_type} value={item.source_type}>{sourceLabel(item.source_type)} ({item.count})</option>
            ))}
          </select>
          <select className="select" value={dataset} onChange={(event) => setDataset(event.target.value)} aria-label="Dataset">
            <option value="">All datasets</option>
            <option value="sample">Sample data</option>
            <option value="upload">Uploaded</option>
            <option value="api">API ingest</option>
          </select>
          <span className="tiny faint" style={{ marginLeft: 'auto' }}>
            {loading ? 'Loading…' : `${total} document${total === 1 ? '' : 's'}`}
          </span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={load} aria-label="Reload documents"><Icon name="refresh" size={13} /></button>
        </div>

        {error ? (
          <ErrorState title="Could not load documents" message={error.message} code={error.code} onRetry={load} />
        ) : loading && !documents.length ? (
          <div className="card-body stack" style={{ gap: 12 }}>
            {[0, 1, 2, 3, 4].map((key) => <Skeleton key={key} height={16} />)}
          </div>
        ) : documents.length ? (
          <>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Source</th>
                    <th>Dataset</th>
                    <th className="num">Chunks</th>
                    <th className="num">Size</th>
                    <th>Indexed</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc) => (
                    <tr key={doc.id} className="clickable" onClick={() => onOpenDocument(doc.id)}>
                      <td>
                        <div className="cell-title">
                          <strong>{doc.title}</strong>
                          <span className="mono">{doc.id}</span>
                        </div>
                      </td>
                      <td><Badge tone="info">{sourceLabel(doc.source_type)}</Badge></td>
                      <td>
                        <Badge tone={doc.dataset === 'sample' ? 'warn' : doc.dataset === 'upload' ? 'accent' : 'default'}>
                          {doc.dataset === 'sample' ? 'Sample data' : doc.dataset}
                        </Badge>
                      </td>
                      <td className="num">{doc.chunk_count}</td>
                      <td className="num">{compactNumber(doc.char_count)}</td>
                      <td className="faint tiny">{relativeTime(doc.ingested_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pager">
              <span>Page {page + 1} of {pages}</span>
              <button type="button" className="btn btn-sm" disabled={page === 0} onClick={() => setPage((value) => Math.max(0, value - 1))}>
                <Icon name="chevronLeft" size={13} /> Previous
              </button>
              <button type="button" className="btn btn-sm" disabled={page + 1 >= pages} onClick={() => setPage((value) => value + 1)}>
                Next <Icon name="chevronRight" size={13} />
              </button>
            </div>
          </>
        ) : (
          <EmptyState icon="layers" title="No documents match these filters" action={
            <button type="button" className="btn btn-sm" onClick={() => { setQuery(''); setSourceType(''); setDataset('') }}>
              Clear filters
            </button>
          }>
            Upload a document above, or re-seed the bundled sample corpus to have something to query.
          </EmptyState>
        )}
      </Card>

      <Card>
        <CardHeader title="Ingestion log" subtitle="Every run the API recorded" icon="clock" />
        <div className="card-body">
          {jobs.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr><th>Run</th><th>Kind</th><th>Status</th><th className="num">Documents</th><th className="num">Chunks</th><th>Started</th></tr>
                </thead>
                <tbody>
                  {jobs.map((job) => (
                    <tr key={job.id}>
                      <td className="mono faint">{job.id}</td>
                      <td>{job.kind}</td>
                      <td><Badge tone={job.status === 'completed' ? 'accent' : job.status === 'running' ? 'warn' : 'danger'}>{job.status}</Badge></td>
                      <td className="num">{job.documents}</td>
                      <td className="num">{job.chunks}</td>
                      <td className="faint tiny">{relativeTime(job.started_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState icon="clock" title="No ingestion runs yet" />
          )}
        </div>
      </Card>
    </div>
  )
}
