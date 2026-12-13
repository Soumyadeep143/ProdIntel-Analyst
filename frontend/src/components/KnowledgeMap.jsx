import { useMemo, useState } from 'react'
import { PALETTE } from '../lib/palette.js'
import { sourceLabel } from '../lib/format.js'

// A real map of the corpus: one dot per indexed document, grouped by source type,
// sized by chunk count. Positions are computed deterministically from the data, so
// the picture is stable between renders and means something: bigger dot, more text.
export default function KnowledgeMap({ documents = [], onSelect }) {
  const [hover, setHover] = useState(null)

  const { clusters, nodes, width, height } = useMemo(() => {
    const byType = new Map()
    documents.forEach((doc) => {
      const key = doc.source_type || 'document'
      if (!byType.has(key)) byType.set(key, [])
      byType.get(key).push(doc)
    })
    const groups = [...byType.entries()]
      .map(([type, docs]) => ({ type, docs }))
      .sort((a, b) => b.docs.length - a.docs.length)

    const w = 820
    const h = 460
    const cx = w / 2
    const cy = h / 2
    const ring = Math.min(w, h) * 0.3
    const placed = []
    const centres = groups.map((group, index) => {
      const angle = (index / Math.max(groups.length, 1)) * Math.PI * 2 - Math.PI / 2
      const centre = groups.length === 1
        ? { x: cx, y: cy }
        : { x: cx + Math.cos(angle) * ring, y: cy + Math.sin(angle) * ring * 0.82 }
      const spread = 16 + Math.sqrt(group.docs.length) * 15
      group.docs.forEach((doc, i) => {
        const golden = i * 2.399963
        const r = spread * Math.sqrt((i + 0.6) / group.docs.length)
        placed.push({
          doc,
          type: group.type,
          x: centre.x + Math.cos(golden) * r,
          y: centre.y + Math.sin(golden) * r * 0.86,
          r: 3.4 + Math.min(6, Math.sqrt(doc.chunk_count || 1) * 1.5),
        })
      })
      return { ...centre, ...group, color: PALETTE[index % PALETTE.length] }
    })
    return { clusters: centres, nodes: placed, width: w, height: h }
  }, [documents])

  if (!documents.length) {
    return <div className="chart-empty">No documents to map yet. Upload a file or re-seed the sample corpus.</div>
  }

  const open = (doc) => onSelect?.(doc.id)

  return (
    <div className="map-wrap">
      <svg
        className="map-svg"
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        aria-label={`Corpus map: ${documents.length} documents in ${clusters.length} source types`}
      >
        <defs>
          <radialGradient id="map-halo">
            <stop offset="0%" stopColor="rgba(109,141,255,0.16)" />
            <stop offset="100%" stopColor="rgba(109,141,255,0)" />
          </radialGradient>
        </defs>
        <circle cx={width / 2} cy={height / 2} r={Math.min(width, height) * 0.46} fill="url(#map-halo)" />
        {clusters.map((cluster) => (
          <g key={`c-${cluster.type}`}>
            <circle
              cx={cluster.x}
              cy={cluster.y}
              r={Math.max(34, 22 + Math.sqrt(cluster.docs.length) * 15)}
              fill="none"
              stroke={cluster.color}
              strokeOpacity="0.16"
              strokeDasharray="3 5"
            />
            <text
              className="map-cluster-label"
              x={cluster.x}
              y={cluster.y - Math.max(34, 22 + Math.sqrt(cluster.docs.length) * 15) - 8}
              textAnchor="middle"
            >
              {sourceLabel(cluster.type)}
            </text>
          </g>
        ))}
        {nodes.map((node) => {
          const dim = hover && hover.type !== node.type
          return (
            <g
              key={node.doc.id}
              className="map-node"
              data-dim={dim ? 'true' : 'false'}
              role="button"
              tabIndex={0}
              aria-label={`${node.doc.id}: ${node.doc.title}. ${node.doc.chunk_count} chunks.`}
              onClick={() => open(node.doc)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  open(node.doc)
                }
              }}
              onMouseEnter={() => setHover(node)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(node)}
              onBlur={() => setHover(null)}
            >
              <circle cx={node.x} cy={node.y} r={node.r} fill={PALETTE[clusters.findIndex((c) => c.type === node.type) % PALETTE.length]} fillOpacity={node.doc.dataset === 'sample' ? 0.55 : 0.92} />
              <circle cx={node.x} cy={node.y} r={node.r + 3} fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="0.8" />
            </g>
          )
        })}
      </svg>
      {hover ? (
        <div
          className="map-tip"
          style={{
            left: `clamp(8px, ${(hover.x / width) * 100}%, calc(100% - 200px))`,
            top: `clamp(8px, ${(hover.y / height) * 100}%, calc(100% - 60px))`,
          }}
        >
          <strong>{hover.doc.id}</strong> · {hover.doc.chunk_count} chunk{hover.doc.chunk_count === 1 ? '' : 's'}
          <div className="truncate" style={{ maxWidth: 240 }}>{hover.doc.title}</div>
        </div>
      ) : null}
      <div className="chart-legend" style={{ marginTop: 8 }}>
        {clusters.map((cluster) => (
          <span className="legend-item" key={`l-${cluster.type}`}>
            <span className="legend-swatch" style={{ background: cluster.color }} />
            {sourceLabel(cluster.type)}
            <span className="faint num">{cluster.docs.length}</span>
          </span>
        ))}
      </div>
      <p className="tiny faint" style={{ marginTop: 6 }}>
        One dot per indexed document, grouped by source type, sized by chunk count. Select a dot to open the document.
      </p>
    </div>
  )
}
