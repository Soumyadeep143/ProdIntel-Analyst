import { useId, useMemo } from 'react'
import { dayLabel } from '../lib/format.js'

export function Sparkline({ values = [], width = 92, height = 30, color = 'var(--cobalt)' }) {
  const points = values.length ? values : [0]
  const max = Math.max(...points, 1)
  const step = points.length > 1 ? width / (points.length - 1) : width
  const coords = points.map((value, index) => {
    const x = index * step
    const y = height - (value / max) * (height - 5) - 2.5
    return [x, y]
  })
  if (points.length === 1) {
    return (
      <svg width={width} height={height} aria-hidden="true">
        <circle cx={width / 2} cy={height / 2} r="2.6" fill={color} />
      </svg>
    )
  }
  const line = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const area = `${line} ${width},${height} 0,${height}`
  return (
    <svg width={width} height={height} aria-hidden="true" style={{ overflow: 'visible' }}>
      <polygon points={area} fill="url(#spark-fill)" opacity="0.5" />
      <defs>
        <linearGradient id="spark-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.55" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polyline points={line} fill="none" stroke={color} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

// Questions per day: an area chart that draws itself in once. Values are real
// counts from /api/stats; empty days are plotted as zero, not skipped.
export function VolumeChart({ data = [], height = 200, accent = '#6d8dff' }) {
  const gradientId = useId()
  const width = 720
  const padding = { top: 14, right: 10, bottom: 24, left: 34 }
  const innerW = width - padding.left - padding.right
  const innerH = height - padding.top - padding.bottom

  const { max, ticks } = useMemo(() => {
    const peak = Math.max(...data.map((item) => item.count), 1)
    const step = peak <= 4 ? 1 : Math.ceil(peak / 4)
    const top = Math.max(step * 4, peak)
    return { max: top, ticks: [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(top * f)) }
  }, [data])

  if (!data.length) {
    return <div className="chart-empty">No questions asked in this window yet. Ask one and the trend starts here.</div>
  }

  const stepX = data.length > 1 ? innerW / (data.length - 1) : 0
  const coords = data.map((item, index) => [
    padding.left + index * stepX,
    padding.top + innerH - (item.count / max) * innerH,
  ])
  const line = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const area = `${padding.left},${padding.top + innerH} ${line} ${padding.left + innerW},${padding.top + innerH}`

  return (
    <svg
      className="chart"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={`Questions per day over the last ${data.length} days`}
      style={{ height }}
    >
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={accent} stopOpacity="0.34" />
          <stop offset="100%" stopColor={accent} stopOpacity="0" />
        </linearGradient>
      </defs>
      <g className="chart-grid">
        {ticks.map((tick) => {
          const y = padding.top + innerH - (tick / max) * innerH
          return (
            <g key={tick}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} />
              <text x={padding.left - 8} y={y + 3.5} textAnchor="end">{tick}</text>
            </g>
          )
        })}
      </g>
      <polygon points={area} fill={`url(#${gradientId})`} />
      <polyline
        points={line}
        fill="none"
        stroke={accent}
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        style={{ strokeDasharray: 2400, strokeDashoffset: 0, animation: 'chart-draw 1100ms cubic-bezier(0.16,1,0.3,1) both' }}
      />
      {coords.map(([x, y], index) => (
        <g key={data[index].day}>
          <circle cx={x} cy={y} r="9" fill="transparent">
            <title>{`${data[index].day}: ${data[index].count} question${data[index].count === 1 ? '' : 's'}`}</title>
          </circle>
          <circle cx={x} cy={y} r={data[index].count ? 2.6 : 1.6} fill={data[index].count ? '#c9d6ff' : 'rgba(151,168,194,0.5)'} />
        </g>
      ))}
      <g className="chart-axis">
        {data.map((item, index) => {
          const dense = data.length > 10
          const show = !dense || index % Math.ceil(data.length / 6) === 0 || index === data.length - 1
          if (!show) return null
          return (
            <text key={`l-${item.day}`} x={padding.left + index * stepX} y={height - 6} textAnchor="middle">
              {dayLabel(item.day)}
            </text>
          )
        })}
      </g>
      <style>{'@keyframes chart-draw{from{stroke-dashoffset:2400}to{stroke-dashoffset:0}}'}</style>
    </svg>
  )
}

export function Donut({ slices = [], size = 168, thickness = 15, centerLabel = 'documents' }) {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0)
  const radius = (size - thickness) / 2
  const circumference = 2 * Math.PI * radius
  let offset = 0
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`Knowledge base composition: ${slices.map((s) => `${s.label} ${s.value}`).join(', ')}`}>
      <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="rgba(151,168,194,0.1)" strokeWidth={thickness} />
      {total > 0 && slices.map((slice) => {
        const length = (slice.value / total) * circumference
        const dash = `${Math.max(length - 2.5, 0)} ${circumference - Math.max(length - 2.5, 0)}`
        const element = (
          <circle
            key={slice.label}
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={slice.color}
            strokeWidth={thickness}
            strokeDasharray={dash}
            strokeDashoffset={-offset}
            strokeLinecap="butt"
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
            style={{ transition: 'stroke-dasharray 600ms cubic-bezier(0.16,1,0.3,1)' }}
          >
            <title>{`${slice.label}: ${slice.value}`}</title>
          </circle>
        )
        offset += length
        return element
      })}
      <text x="50%" y="46%" textAnchor="middle" fill="var(--text)" fontSize="24" fontWeight="640" letterSpacing="-0.03em">{total}</text>
      <text x="50%" y="60%" textAnchor="middle" fill="var(--text-3)" fontSize="10" letterSpacing="0.08em">{centerLabel.toUpperCase()}</text>
    </svg>
  )
}

export function BarList({ items = [], emptyLabel = 'Nothing to show yet.', formatValue }) {
  if (!items.length) return <div className="chart-empty">{emptyLabel}</div>
  const max = Math.max(...items.map((item) => item.value), 1)
  return (
    <div className="bar-list">
      {items.map((item, index) => (
        <div className="bar-row" key={item.label}>
          <span className="bar-label" title={item.label}>{item.label}</span>
          <span className="bar-value">{formatValue ? formatValue(item.value) : item.value}</span>
          <span className="bar-track">
            <span
              className="bar-fill"
              style={{ width: `${Math.max((item.value / max) * 100, 2)}%`, animationDelay: `${index * 45}ms` }}
            />
          </span>
        </div>
      ))}
    </div>
  )
}

// Radial gauge for the evaluation metrics. The arc is drawn from the real ratio.
export function Gauge({ value, label, size = 108 }) {
  const ratio = Math.max(0, Math.min(1, Number(value) || 0))
  const radius = size / 2 - 8
  const circumference = Math.PI * radius // half circle
  const dash = `${ratio * circumference} ${circumference}`
  return (
    <div className="stack" style={{ gap: 6, alignItems: 'center' }}>
      <svg width={size} height={size / 2 + 12} viewBox={`0 0 ${size} ${size / 2 + 12}`} role="img" aria-label={`${label}: ${Math.round(ratio * 100)} percent`}>
        <path
          d={`M 8 ${size / 2} A ${radius} ${radius} 0 0 1 ${size - 8} ${size / 2}`}
          fill="none"
          stroke="rgba(151,168,194,0.14)"
          strokeWidth="9"
          strokeLinecap="round"
        />
        <path
          d={`M 8 ${size / 2} A ${radius} ${radius} 0 0 1 ${size - 8} ${size / 2}`}
          fill="none"
          stroke="url(#gauge-grad)"
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray={dash}
          style={{ transition: 'stroke-dasharray 700ms cubic-bezier(0.16,1,0.3,1)' }}
        />
        <defs>
          <linearGradient id="gauge-grad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#6d8dff" />
            <stop offset="100%" stopColor="#58dcb0" />
          </linearGradient>
        </defs>
        <text x="50%" y={size / 2 - 2} textAnchor="middle" fill="var(--text)" fontSize="17" fontWeight="640">{Math.round(ratio * 100)}%</text>
      </svg>
      <span className="micro">{label}</span>
    </div>
  )
}
