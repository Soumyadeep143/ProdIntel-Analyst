import { useEffect, useState } from 'react'
import { api } from '../api.js'
import Icon from './icons.jsx'
import { Badge, ErrorState, Sheet, Skeleton } from './ui.jsx'
import { dateTime, relativeTime, sourceLabel } from '../lib/format.js'

// Document preview panel: metadata, the full text split at the exact chunk
// boundaries the indexer used, and the documents this one is linked to.
export default function DocumentPanel({ docId, onClose, onOpenDocument, notify, onDeleted, onReindexed }) {
  const [document, setDocument] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [reindexing, setReindexing] = useState(false)
  const [showChunks, setShowChunks] = useState(false)

  useEffect(() => {
    if (!docId) {
      setDocument(null)
      setError(null)
      setShowChunks(false)
      return undefined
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
      notify(`${document.id} deleted from the knowledge base.`)
      onDeleted?.()
      onClose()
    } catch (err) {
      notify(err.message, 'error')
    } finally {
      setDeleting(false)
    }
  }

  const reindex = async () => {
    if (!document) return
    setReindexing(true)
    try {
      const result = await api.reindexDocument(document.id)
      notify(`Re-indexed ${document.id} to version ${result.version} (${result.chunks} chunks).`)
      setDocument(await api.document(document.id))
      onReindexed?.()
    } catch (err) {
      notify(err.message, 'error')
    } finally {
      setReindexing(false)
    }
  }

  const toggleArchive = async () => {
    if (!document) return
    const next = document.status !== 'archived'
    setReindexing(true)
    try {
      await api.setArchived(document.id, next)
      notify(next ? `${document.id} archived; it leaves the listing and retrieval.` : `${document.id} restored to the index.`)
      setDocument(await api.document(document.id))
      onReindexed?.()
    } catch (err) {
      notify(err.message, 'error')
    } finally {
      setReindexing(false)
    }
  }

  const chunks = document?.chunks || []

  return (
    <Sheet
      open={Boolean(docId)}
      title={document?.title || docId || 'Document'}
      subtitle={document
        ? `${sourceLabel(document.source_type)} · ${document.chunk_count} chunk${document.chunk_count === 1 ? '' : 's'} · indexed ${relativeTime(document.ingested_at)}`
        : 'Loading document'}
      onClose={onClose}
      actions={document ? (
        <>
          <button type="button" className="btn btn-sm" onClick={toggleArchive} disabled={reindexing}>
            <Icon name={document.status === 'archived' ? 'check' : 'clock'} size={12} />
            {document.status === 'archived' ? 'Restore' : 'Archive'}
          </button>
          <button type="button" className="btn btn-sm" onClick={reindex} disabled={reindexing}>
            <Icon name={reindexing ? 'loader' : 'refresh'} size={12} className={reindexing ? 'spin' : ''} /> Re-index
          </button>
          <button type="button" className="btn btn-sm btn-danger" onClick={remove} disabled={deleting}>
            <Icon name="trash" size={12} /> Delete
          </button>
        </>
      ) : null}
    >
      {loading && !document ? (
        <div className="stack" style={{ gap: 10 }} aria-busy="true">
          <Skeleton width="70%" height={14} />
          <Skeleton height={160} />
          <Skeleton width="50%" />
        </div>
      ) : error ? (
        <ErrorState title="Could not load this document" message={error.message} code={error.code} />
      ) : document ? (
        <div className="stack" style={{ gap: 16 }}>
          <div className="row-wrap">
            <Badge mono tone="accent">{document.id}</Badge>
            <Badge tone="info">{sourceLabel(document.source_type)}</Badge>
            <Badge tone={document.dataset === 'sample' ? 'warn' : 'mint'}>
              {document.dataset === 'sample' ? 'Sample data' : document.dataset === 'upload' ? 'Uploaded' : document.dataset}
            </Badge>
            {document.session_id ? <Badge>session {document.session_id}</Badge> : null}
          </div>

          <dl className="doc-meta">
            <dt>Author</dt><dd>{document.author || '—'}</dd>
            <dt>Created</dt><dd>{dateTime(document.created_at)}</dd>
            <dt>Indexed</dt><dd>{dateTime(document.ingested_at)}</dd>
            <dt>Size</dt><dd>{document.char_count} characters</dd>
            <dt>Tags</dt><dd>{(document.tags || []).join(', ') || '—'}</dd>
            <dt>Status</dt><dd>{document.status || 'indexed'}{document.version ? ` · version ${document.version}` : ''}</dd>
          </dl>

          <div className="row" style={{ gap: 8 }}>
            <span className="micro">Preview</span>
            {chunks.length > 1 ? (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowChunks((value) => !value)}
                aria-pressed={showChunks}
                style={{ marginLeft: 'auto' }}
              >
                <Icon name="layers" size={12} /> {showChunks ? 'Chunk view' : 'Plain text'}
              </button>
            ) : null}
          </div>

          {showChunks && chunks.length ? (
            <div className="stack" style={{ gap: 8 }}>
              {chunks.map((chunk) => (
                <div key={chunk.idx} className="citation-card" style={{ cursor: 'default' }}>
                  <div className="citation-card-head">
                    <Badge mono>chunk {chunk.idx + 1}</Badge>
                    <span className="tiny faint">chars {chunk.char_start}–{chunk.char_end}</span>
                  </div>
                  <div className="citation-quote">{chunk.text}</div>
                </div>
              ))}
            </div>
          ) : (
            <div className="doc-body">{document.body}</div>
          )}

          {document.related?.length ? (
            <div className="stack" style={{ gap: 6 }}>
              <span className="micro">Linked documents</span>
              <div className="cite-chips">
                {document.related.map((related) => (
                  <button type="button" key={related.id} className="cite-chip" onClick={() => onOpenDocument(related.id)}>
                    <Icon name="link" size={11} />
                    <span>{related.id}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </Sheet>
  )
}
