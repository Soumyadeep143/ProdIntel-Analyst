// Turns the coverage block the API returns into words a reader can act on.
// It never upgrades coverage into a claim that the answer is right: the caveat travels with
// the numbers wherever they are shown.

const BAND_LABEL = {
  broad: 'Broad coverage',
  partial: 'Partial coverage',
  thin: 'Thin coverage',
  none: 'No coverage',
}

const BAND_TONE = {
  broad: 'mint',
  partial: 'info',
  thin: 'warn',
  none: 'warn',
}

export function formatCoverage(coverage) {
  if (!coverage) return null
  const retrieved = Number(coverage.retrieved || 0)
  const cited = Number(coverage.cited || 0)
  const measures = Array.isArray(coverage.measures) ? coverage.measures : []
  const termsMeasure = measures.find((item) => item.key === 'question_terms')
  const parts = []

  if (retrieved === 0) {
    parts.push('No passages were retrieved for this question')
  } else if (coverage.cited === null || coverage.cited === undefined) {
    // No answer was written, so there is no citation behaviour to report. Saying "0 of 6"
    // would read as a bad answer rather than a missing one.
    parts.push(`${retrieved} passage${retrieved === 1 ? '' : 's'} retrieved, no answer written`)
  } else {
    parts.push(`${cited} of ${retrieved} passage${retrieved === 1 ? '' : 's'} cited`)
  }
  if (termsMeasure) parts.push(`question terms ${termsMeasure.value}`)
  if (retrieved > 0 && coverage.top_score !== undefined) {
    parts.push(`strongest match ${Number(coverage.top_score).toFixed(2)}`)
  }
  if (coverage.uncited_ids?.length) {
    parts.push(`uncited: ${coverage.uncited_ids.join(', ')}`)
  }

  return {
    band: coverage.band || 'none',
    label: BAND_LABEL[coverage.band] || 'Coverage unknown',
    tone: BAND_TONE[coverage.band] || 'info',
    summary: parts.join(' · '),
    caveat: coverage.statement
      || 'Coverage describes the retrieval, not whether the answer is correct.',
  }
}
