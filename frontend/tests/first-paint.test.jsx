import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import React from 'react'
import { Kpi } from '../src/components/ui.jsx'

// A counter that animates from zero on first paint manufactures false evidence:
// a screenshot taken moments after load shows a number the page never had. The
// first render must therefore be the real value.
describe('first paint', () => {
  it('renders the real metric value, never a zero placeholder', () => {
    const html = renderToStaticMarkup(<Kpi label="Documents" value={79089} />)
    expect(html).toContain('79089')
    expect(html).not.toMatch(/kpi-value[^>]*>\s*0\s*</)
  })

  it('formats the value through the supplied formatter on first paint', () => {
    const html = renderToStaticMarkup(<Kpi label="Latency" value={2508} format={(value) => `${Math.round(value)} ms`} />)
    expect(html).toContain('2508 ms')
  })

  it('shows a dash rather than a fake zero when the value is missing', () => {
    const html = renderToStaticMarkup(<Kpi label="Chunks" value={undefined} />)
    expect(html).toContain('–')
  })
})
