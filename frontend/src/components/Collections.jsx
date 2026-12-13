import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import Icon from './icons.jsx'
import { Badge, Card, CardHeader, EmptyState, ErrorState, Spinner } from './ui.jsx'

// Collections are workspaces over the same corpus. Membership is enforced by the API when
// a question carries collection_ids, so this panel is a control surface, not the boundary.
export default function Collections({ documents = [], notify }) {
  const [items, setItems] = useState([])
  const [selected, setSelected] = useState(null)
  const [name, setName] = useState('')
  const [pick, setPick] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    try {
      const payload = await api.collections()
      setItems(payload.items || [])
      setError(null)
    } catch (err) {
      setError(err)
    }
  }, [])

  const open = useCallback(async (id) => {
    try {
      setSelected(await api.collection(id))
    } catch (err) {
      setError(err)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const create = async (event) => {
    event.preventDefault()
    if (name.trim().length < 2) return
    setBusy(true)
    try {
      const created = await api.createCollection({ name: name.trim() })
      setName('')
      await load()
      await open(created.id)
      notify?.(`Collection "${created.name}" created.`)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const add = async () => {
    if (!pick || !selected) return
    setBusy(true)
    try {
      await api.addToCollection(selected.id, pick)
      setPick('')
      await open(selected.id)
      await load()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (documentId) => {
    if (!selected) return
    setBusy(true)
    try {
      await api.removeFromCollection(selected.id, documentId)
      await open(selected.id)
      await load()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const destroy = async (id) => {
    setBusy(true)
    try {
      await api.deleteCollection(id)
      if (selected?.id === id) setSelected(null)
      await load()
      notify?.('Collection deleted.')
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const memberIds = new Set((selected?.documents || []).map((doc) => doc.id))
  const available = documents.filter((doc) => !memberIds.has(doc.id))

  return (
    <Card as="section" id="collections">
      <CardHeader
        title="Collections"
        subtitle="Named workspaces over the same corpus. A question scoped to a collection can only see its documents."
        icon="layers"
        actions={busy ? <Spinner size={14} /> : null}
      />
      <div className="card-body stack" style={{ gap: 14 }}>
        {error ? (
          <ErrorState title="Collections unavailable" message={error.message} code={error.code} onRetry={load} />
        ) : null}

        <form className="row" onSubmit={create} style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            className="input"
            placeholder="New collection name"
            value={name}
            maxLength={120}
            onChange={(event) => setName(event.target.value)}
            aria-label="New collection name"
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy || name.trim().length < 2}>
            Create
          </button>
        </form>

        {items.length === 0 ? (
          <EmptyState icon="layers" title="No collections yet">
            Create one to group documents into a workspace you can scope questions to.
          </EmptyState>
        ) : (
          <div className="stack" style={{ gap: 6 }}>
            {items.map((collection) => (
              <div className="health-row" key={collection.id}>
                <button
                  type="button"
                  className="label truncate"
                  style={{ flex: 1, textAlign: 'left', color: 'var(--text)', background: 'none', border: 0 }}
                  onClick={() => open(collection.id)}
                >
                  {collection.name}
                </button>
                <span className="value"><Badge tone="info">{collection.document_count} document{collection.document_count === 1 ? '' : 's'}</Badge></span>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => destroy(collection.id)} disabled={busy}>
                  <Icon name="trash" size={12} /> Delete
                </button>
              </div>
            ))}
          </div>
        )}

        {selected ? (
          <div className="stack" style={{ gap: 10, borderTop: '1px solid var(--line)', paddingTop: 12 }}>
            <div className="row" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <strong>{selected.name}</strong>
              <Badge tone="mint">{selected.document_count} document{selected.document_count === 1 ? '' : 's'}</Badge>
            </div>
            <div className="row" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <select className="input" value={pick} onChange={(event) => setPick(event.target.value)} aria-label="Document to add">
                <option value="">Choose a document…</option>
                {available.slice(0, 200).map((doc) => (
                  <option key={doc.id} value={doc.id}>{doc.title}</option>
                ))}
              </select>
              <button type="button" className="btn btn-sm" onClick={add} disabled={!pick || busy}>Add</button>
            </div>
            {(selected.documents || []).length === 0 ? (
              <p className="muted">
                Nothing in this collection yet. A question scoped here returns no evidence rather than the whole corpus.
              </p>
            ) : (
              <div className="stack" style={{ gap: 4 }}>
                {selected.documents.map((doc) => (
                  <div className="health-row" key={doc.id}>
                    <Badge mono tone="accent">{doc.id}</Badge>
                    <span className="label truncate" style={{ flex: 1 }}>{doc.title}</span>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => remove(doc.id)} disabled={busy}>
                      Remove
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : null}
      </div>
    </Card>
  )
}
