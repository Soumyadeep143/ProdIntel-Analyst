import React, { useCallback, useEffect, useId, useRef, useState } from 'react'
import Icon from './icons.jsx'
import { useCountUp, useScrollLock } from '../lib/motion.js'

export function Card({ children, className = '', as: Tag = 'section', ...rest }) {
  return <Tag className={`card ${className}`.trim()} {...rest}>{children}</Tag>
}

export function CardHeader({ title, subtitle, actions, icon, id }) {
  return (
    <header className="card-header">
      <div className="stack" style={{ gap: 2, minWidth: 0 }}>
        <h2 className="card-title" id={id}>
          {icon ? <Icon name={icon} size={15} /> : null}
          {title}
        </h2>
        {subtitle ? <p className="card-subtitle">{subtitle}</p> : null}
      </div>
      {actions ? <div className="card-actions">{actions}</div> : null}
    </header>
  )
}

// A metric tile. The number counts up from its previous value once, and only
// when the value is a real number the API returned.
export function Kpi({ label, value, icon, foot, spark, format }) {
  const numeric = typeof value === 'number' && Number.isFinite(value)
  const counted = useCountUp(numeric ? value : 0)
  const shown = numeric ? (format ? format(counted) : counted) : value
  return (
    <div className="kpi">
      <span className="kpi-head">{icon ? <Icon name={icon} size={13} /> : null}{label}</span>
      <span className="kpi-value">{shown ?? '–'}</span>
      {foot ? <span className="kpi-foot">{foot}</span> : null}
      {spark ? <span className="kpi-spark">{spark}</span> : null}
    </div>
  )
}

export function Badge({ children, tone = 'default', mono = false, title, dot = false }) {
  const cls = ['badge']
  if (tone !== 'default') cls.push(`badge-${tone}`)
  if (mono) cls.push('badge-mono')
  return (
    <span className={cls.join(' ')} title={title}>
      {dot ? <span className="badge-dot" /> : null}
      {children}
    </span>
  )
}

export function Pill({ tone = '', children, title, live = false }) {
  return (
    <span className={`pill ${tone ? `pill-${tone}` : ''}`.trim()} title={title}>
      {live ? <span className={`dot dot-${tone || 'ok'} dot-pulse`} style={{ position: 'relative' }} /> : null}
      {children}
    </span>
  )
}

export function Skeleton({ width, height = 12, radius, style }) {
  return <div className="skeleton" style={{ width, height, borderRadius: radius, ...style }} aria-hidden="true" />
}

export function SkeletonRows({ rows = 4, height = 12 }) {
  return (
    <div className="stack" style={{ gap: 10 }} aria-hidden="true">
      {Array.from({ length: rows }).map((_, index) => (
        <Skeleton key={index} height={height} width={index === rows - 1 ? '62%' : '100%'} />
      ))}
    </div>
  )
}

export function EmptyState({ icon = 'layers', title, children, action }) {
  return (
    <div className="empty">
      <div className="empty-icon"><Icon name={icon} size={18} /></div>
      <h4>{title}</h4>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  )
}

export function ErrorState({ title = 'Something went wrong', message, onRetry, code }) {
  return (
    <div className="error-state" role="alert">
      <div className="error-icon"><Icon name="alert" size={18} /></div>
      <h4>{title}</h4>
      {message ? <p>{message}</p> : null}
      {code ? <span className="badge badge-danger badge-mono">{code}</span> : null}
      {onRetry ? (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          <Icon name="refresh" size={13} /> Try again
        </button>
      ) : null}
    </div>
  )
}

export function Banner({ tone = 'info', icon = 'info', children }) {
  return (
    <div className={`banner banner-${tone}`} role={tone === 'danger' ? 'alert' : undefined}>
      <Icon name={icon} size={15} />
      <div>{children}</div>
    </div>
  )
}

// A sleeping free-tier instance answers the first request in 20-40 seconds. A page
// that shows bare skeletons that long looks broken, so after a couple of seconds of
// waiting it says why it is waiting and roughly how long it can take.
export function SlowNotice({ after = 2500, children }) {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setVisible(true), after)
    return () => clearTimeout(timer)
  }, [after])
  if (!visible) return null
  // Fixed, not in flow: a notice inserted above the content and removed when the data
  // lands moves everything below it, which is a layout shift the visitor sees.
  return (
    <div className="slow-notice" role="status" aria-live="polite">
      <Banner tone="info" icon="clock">
        {children || 'Waking the API. This is a free instance that sleeps when idle, so the first request can take up to 40 seconds. The page fills in as soon as it answers.'}
      </Banner>
    </div>
  )
}

export function Toasts({ items, onDismiss }) {
  if (!items.length) return null
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {items.map((toast) => (
        <div key={toast.id} className="toast" data-tone={toast.tone}>
          <Icon name={toast.tone === 'error' ? 'alert' : 'check'} size={15} />
          <div>{toast.message}</div>
          <button type="button" className="toast-close" onClick={() => onDismiss(toast.id)} aria-label="Dismiss notification">
            <Icon name="x" size={14} />
          </button>
        </div>
      ))}
    </div>
  )
}

const FOCUSABLE = 'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])'

// A dialog that becomes a bottom sheet on phones and a side panel on desktop.
// Focus is trapped while open, Escape closes it, and focus returns to the opener.
export function Sheet({ open, title, subtitle, onClose, children, actions }) {
  const panelRef = useRef(null)
  const restoreRef = useRef(null)
  const titleId = useId()
  useScrollLock(open)

  useEffect(() => {
    if (!open) return undefined
    restoreRef.current = document.activeElement
    const panel = panelRef.current
    const first = panel?.querySelector(FOCUSABLE)
    if (first) first.focus()
    const onKey = (event) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        onClose()
        return
      }
      if (event.key !== 'Tab' || !panel) return
      const nodes = Array.from(panel.querySelectorAll(FOCUSABLE)).filter((node) => node.offsetParent !== null)
      if (!nodes.length) return
      const firstNode = nodes[0]
      const lastNode = nodes[nodes.length - 1]
      if (event.shiftKey && document.activeElement === firstNode) {
        event.preventDefault()
        lastNode.focus()
      } else if (!event.shiftKey && document.activeElement === lastNode) {
        event.preventDefault()
        firstNode.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      if (restoreRef.current instanceof HTMLElement) restoreRef.current.focus()
    }
  }, [open, onClose])

  if (!open) return null
  return (
    <>
      <div className="backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="sheet" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={panelRef}>
        <div className="sheet-grab" aria-hidden="true" />
        <header className="sheet-header">
          <div className="stack" style={{ gap: 2, minWidth: 0 }}>
            <h3 className="sheet-title" id={titleId}>{title}</h3>
            {subtitle ? <p className="sheet-sub">{subtitle}</p> : null}
          </div>
          <div className="card-actions">
            {actions}
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={onClose} aria-label="Close panel">
              <Icon name="x" size={16} />
            </button>
          </div>
        </header>
        <div className="sheet-body">{children}</div>
      </aside>
    </>
  )
}

// Segmented control with roving focus, used for the view switches that need one.
export function Segmented({ options, value, onChange, label }) {
  const ref = useRef(null)
  const onKeyDown = (event) => {
    const index = options.findIndex((option) => option.value === value)
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = event.key === 'ArrowRight'
      ? (index + 1) % options.length
      : (index - 1 + options.length) % options.length
    onChange(options[next].value)
    const buttons = ref.current?.querySelectorAll('button')
    buttons?.[next]?.focus()
  }
  return (
    <div className="row" role="tablist" aria-label={label} ref={ref} onKeyDown={onKeyDown} style={{ gap: 4, padding: 3, borderRadius: 10, border: '1px solid var(--line)', background: 'rgba(151,168,194,0.05)' }}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="tab"
          aria-selected={option.value === value}
          tabIndex={option.value === value ? 0 : -1}
          className={`btn btn-sm ${option.value === value ? '' : 'btn-ghost'}`}
          style={{ border: 'none', background: option.value === value ? 'rgba(109,141,255,0.18)' : 'transparent' }}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

export function CopyButton({ text, label = 'Copy', notify, small = true }) {
  const [copied, setCopied] = useState(false)
  const copy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(text || '')
      setCopied(true)
      notify?.(`${label === 'Copy' ? 'Copied' : label} to the clipboard.`, 'success')
      setTimeout(() => setCopied(false), 1800)
    } catch {
      notify?.('The browser blocked clipboard access.', 'error')
    }
  }, [text, label, notify])
  return (
    <button type="button" className={`btn ${small ? 'btn-ghost btn-sm' : ''}`} onClick={copy} aria-label={label}>
      <Icon name={copied ? 'check' : 'copy'} size={13} /> {small ? label : null}
    </button>
  )
}

export function Spinner({ size = 14 }) {
  return <Icon name="loader" size={size} className="spin" />
}

export function KeyValue({ rows }) {
  return (
    <dl className="kv">
      {rows.map(([label, value]) => (
        <React.Fragment key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </React.Fragment>
      ))}
    </dl>
  )
}

export function Meter({ value, max = 1, tone = 'cobalt', label }) {
  const pct = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0
  const color = tone === 'mint' ? 'var(--mint)' : tone === 'amber' ? 'var(--amber)' : 'var(--cobalt)'
  return (
    <div className="stack" style={{ gap: 5 }}>
      {label ? <div className="spread"><span className="tiny muted">{label}</span><span className="tiny num">{Math.round(pct * 100)}%</span></div> : null}
      <div className="bar-track" style={{ gridColumn: 'auto' }}>
        <div className="bar-fill" style={{ width: `${pct * 100}%`, background: color }} />
      </div>
    </div>
  )
}
