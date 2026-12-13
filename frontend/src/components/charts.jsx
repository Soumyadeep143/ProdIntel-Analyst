import React, { useId } from 'react'
import { dayLabel } from '../lib/format.js'

export function Sparkline({ values = [], width = 88, height = 30, color = 'var(--accent)' }) {
  const points = values.length ? values : [0]
  const max = Math.max(...points, 1)
  const step = points.length > 1 ? width / (points.length - 1) : width
  const coords = points.map((value, index) => {
    const x = index * step
    const y = height - (value / max) * (height - 4) - 2
    return `${x.toFixed(1)},${y.toFixed(1)}`
  })
  if (points.length === 1) {
    return (
      <svg width={width} height={height} className="chart" aria-hidden="true">
        <circle cx={width / 2} cy={height / 2} r="2.6" fill={color} />
      </svg>
    )
  }
  return (
    <svg width={width} height={height} className="chart" aria-hidden="true">
      <polyline points={coords.join(' ')} fill="none" stroke={color} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" opacity="0.9" />
    </svg>
  )
}

export function QueryVolumeChart({ data = [], height = 190 }) {
  const gradientId = useId()
  if (!data.length) {
    return <div className="chart-empty">No questions asked in this window yet. Ask something to start the trend.</div>
  }
  const width = 640
  const padding = { top: 12, right: 8, bottom: 22, left: 30 }
  const innerWidth = width - padding.left - padding.right
  const innerHeight = height - padding.top - padding.bottom
  const max = Math.max(...data.map((item) => item.count), 1)
  const barWidth = Math.min(46, Math.max(4, (innerWidth / data.length) * 0.58))
  const gap = innerWidth / data.length
  const ticks = [0, 0.5, 1].map((fraction) => Math.round(max * fraction))

  return (
    <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Questions per day">
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#5ee0b4" stopOpacity="0.95" />
          <stop offset="100%" stopColor="#3a9bd6" stopOpacity="0.65" />
        </linearGradient>
      </defs>
      <g className="chart-grid">
        {ticks.map((tick) => {
          const y = padding.top + innerHeight - (tick / max) * innerHeight
          return (
            <g key={tick}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} />
              <text x={padding.left - 8} y={y + 3} textAnchor="end">{tick}</text>
            </g>
          )
        })}
      </g>
      {data.map((item, index) => {
        const barHeight = (item.count / max) * innerHeight
        const x = padding.left + index * gap + (gap - barWidth) / 2
        const y = padding.top + innerHeight - barHeight
        return (
          <g key={item.day}>
            <rect
              x={x}
              y={y}
              width={barWidth}
              height={Math.max(barHeight, item.count ? 2 : 0)}
              rx="3"
              fill={`url(#${gradientId})`}
            >
              <title>{`${item.day}: ${item.count} question${item.count === 1 ? '' : 's'}`}</title>
            </rect>
          </g>
        )
      })}
      <g className="chart-axis">
        {data.map((item, index) => {
          const show = data.length <= 8 || index % Math.ceil(data.length / 6) === 0 || index === data.length - 1
          if (!show) return null
          const x = padding.left + index * gap + gap / 2
          return <text key={`l-${item.day}`} x={x} y={height - 6} textAnchor="middle">{dayLabel(item.day)}</text>
        })}
      </g>
    </svg>
  )
}

export function Donut({ slices = [], size = 148, thickness = 16 }) {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0)
  const radius = (size - thickness) / 2
  const circumference = 2 * Math.PI * radius
  let offset = 0
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Knowledge base composition">
      <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth={thickness} />
      {total > 0 && slices.map((slice) => {
        const length = (slice.value / total) * circumference
        const dash = `${Math.max(length - 2, 0)} ${circumference - Math.max(length - 2, 0)}`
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
          >
            <title>{`${slice.label}: ${slice.value}`}</title>
          </circle>
        )
        offset += length
        return element
      })}
      <text x="50%" y="47%" textAnchor="middle" fill="var(--text)" fontSize="20" fontWeight="620">{total}</text>
      <text x="50%" y="60%" textAnchor="middle" fill="var(--text-faint)" fontSize="10.5">documents</text>
    </svg>
  )
}

export function BarList({ items = [], emptyLabel = 'Nothing to show yet.' }) {
  if (!items.length) return <div className="chart-empty">{emptyLabel}</div>
  const max = Math.max(...items.map((item) => item.value), 1)
  return (
    <div className="bar-list">
      {items.map((item) => (
        <div className="bar-row" key={item.label}>
          <span className="muted" title={item.label} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.label}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${Math.max((item.value / max) * 100, 3)}%` }} /></span>
          <span className="bar-value">{item.value}</span>
        </div>
      ))}
    </div>
  )
}

export const PALETTE = ['#4fd1a5', '#6aa8ff', '#a78bfa', '#f0b429', '#f4685f', '#38bdf8', '#94a3b8', '#c084fc']
