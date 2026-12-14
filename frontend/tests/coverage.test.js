import { describe, expect, it } from 'vitest'
import { formatCoverage } from '../src/lib/coverage.js'

const coverage = {
  retrieved: 6,
  cited: 4,
  uncited_ids: ['SUP-1055', 'NPS-Q4'],
  citation_rate: 0.667,
  question_terms: ['billing', 'usage', 'disagree'],
  matched_terms: ['usage', 'disagree'],
  term_rate: 0.667,
  top_score: 0.9142,
  band: 'broad',
  measures: [
    { key: 'passages', label: 'Passages retrieved', value: 6 },
    { key: 'cited', label: 'Passages the answer cites', value: 4 },
    { key: 'question_terms', label: 'Question terms present in the passages', value: '2 of 3' },
    { key: 'top_score', label: 'Strongest match score', value: 0.9142 },
  ],
  statement: 'Coverage describes the retrieval. It is not a correctness score.',
}

describe('coverage formatting', () => {
  it('summarises the retrieval in numbers a reader can check', () => {
    const view = formatCoverage(coverage)
    expect(view.label).toBe('Broad coverage')
    expect(view.summary).toContain('4 of 6 passages cited')
    expect(view.summary).toContain('question terms 2 of 3')
    expect(view.summary).toContain('strongest match 0.91')
    expect(view.summary).toContain('uncited: SUP-1055, NPS-Q4')
  })

  it('carries the caveat with the numbers rather than leaving it to the reader', () => {
    const view = formatCoverage(coverage)
    expect(view.caveat).toContain('not a correctness score')
  })

  it('says no coverage plainly instead of showing a zero score', () => {
    const view = formatCoverage({ retrieved: 0, cited: 0, band: 'none', measures: [], top_score: 0 })
    expect(view.label).toBe('No coverage')
    expect(view.summary).toBe('No passages were retrieved for this question')
  })

  it('returns nothing when the API sent no coverage block', () => {
    expect(formatCoverage(null)).toBeNull()
    expect(formatCoverage(undefined)).toBeNull()
  })
})

describe('coverage without an answer', () => {
  it('says no answer was written instead of reporting zero citations', () => {
    const view = formatCoverage({
      retrieved: 6,
      cited: null,
      answer_available: false,
      band: 'thin',
      measures: [{ key: 'question_terms', label: 'Question terms present in the passages', value: '1 of 3' }],
      top_score: 0.62,
    })
    expect(view.summary).toContain('6 passages retrieved, no answer written')
    expect(view.summary).not.toContain('0 of 6')
  })
})
