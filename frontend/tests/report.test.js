import { describe, expect, it } from 'vitest'
import { answerReport, reportFilename } from '../src/lib/report.js'

const message = {
  role: 'assistant',
  status: 'ok',
  text: 'Billing and usage disagree on the invoice preview.',
  model: 'openai/gpt-oss-120b',
  citations: [
    {
      id: 'GH-344',
      title: 'Add invoice line-item breakdown to the billing service',
      source_type: 'github_issue',
      chunk_index: 0,
      score: 0.91,
      matched_terms: ['billing', 'usage'],
      snippet: 'Invoice PDFs show a single usage total.',
    },
    {
      id: 'INT-03',
      title: 'Interview with Kestrel Media operations lead',
      source_type: 'interview',
      chunk_index: 1,
      matched_terms: ['billing'],
      snippet: 'Finance asks for per-metric lines.',
    },
  ],
}

describe('answer report', () => {
  it('carries the question, the answer and every citation with its passage', () => {
    const md = answerReport({ question: 'Where do billing and usage disagree?', message })
    expect(md).toContain('# ProdIntel report')
    expect(md).toContain('Where do billing and usage disagree?')
    expect(md).toContain('Billing and usage disagree on the invoice preview.')
    expect(md).toContain('## Evidence (2 passages)')
    expect(md).toContain('### 1. GH-344')
    expect(md).toContain('### 2. INT-03')
    expect(md).toContain('> Invoice PDFs show a single usage total.')
    expect(md).toContain('Matched terms: billing, usage')
    expect(md).toContain('`openai/gpt-oss-120b`')
  })

  it('says plainly that the answer is interpretation and the passages are the evidence', () => {
    const md = answerReport({ question: 'q', message })
    expect(md).toMatch(/model-generated interpretation/i)
    expect(md).toMatch(/not as a source in its own right/i)
  })

  it('records a scope when the question was scoped to a collection', () => {
    const md = answerReport({ question: 'q', message, scope: 'Timeout evidence' })
    expect(md).toContain('Scope: Timeout evidence')
  })

  it('does not invent evidence for a no-evidence answer', () => {
    const md = answerReport({
      question: 'unmatched',
      message: { status: 'no_evidence', text: null, citations: [] },
    })
    expect(md).toContain('_No evidence in the knowledge base matched this question')
    expect(md).toContain('_No passages were retrieved._')
    expect(md).not.toContain('### 1.')
  })

  it('includes only pinned passages that belong to this answer', () => {
    const md = answerReport({
      question: 'q',
      message,
      pinned: [
        { id: 'ev-1', document_id: 'GH-344', document_title: 'Invoice issue', quote: 'A pinned line.', question: 'q' },
        { id: 'ev-2', document_id: 'SUP-1042', document_title: 'Unrelated', quote: 'Not in this answer.' },
      ],
    })
    expect(md).toContain('## Pinned evidence')
    expect(md).toContain('A pinned line.')
    expect(md).not.toContain('Not in this answer.')
  })

  it('names the file from the generation time', () => {
    expect(reportFilename(new Date('2026-12-14T02:20:00Z'))).toBe('prodintel-report-2026-12-14-02-20.md')
  })
})
