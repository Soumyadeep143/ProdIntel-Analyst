// Builds an evidence-backed report from one answer, so a reader who was not in the room can
// check every claim against the passage it came from. Pure function: no DOM, no network.

const quote = (value) => String(value ?? '').replace(/\s+/g, ' ').trim()

export function answerReport({ question, message, scope = '', pinned = [], generatedAt = new Date() }) {
  const citations = message?.citations || []
  const lines = []
  const stamp = generatedAt instanceof Date ? generatedAt.toISOString() : String(generatedAt)

  lines.push('# ProdIntel report')
  lines.push('')
  lines.push(`Generated ${stamp}`)
  if (scope) lines.push(`Scope: ${scope}`)
  lines.push('')
  lines.push('## Question')
  lines.push('')
  lines.push(quote(question) || '(no question recorded)')
  lines.push('')
  lines.push('## Answer')
  lines.push('')
  lines.push('The answer below is model-generated interpretation of the passages in the evidence section.')
  lines.push('Treat it as a reading of those passages, not as a source in its own right.')
  lines.push('')
  if (message?.status === 'no_evidence') {
    lines.push('_No evidence in the knowledge base matched this question, so no answer was written._')
  } else if (message?.status === 'error') {
    lines.push(`_The model could not answer (${message?.error?.code || 'unknown'}). Evidence was retrieved and is listed below._`)
  } else {
    lines.push(quote(message?.text) || '(empty answer)')
  }
  lines.push('')
  if (message?.model) {
    lines.push(`Model: \`${message.model}\``)
    lines.push('')
  }

  lines.push(`## Evidence (${citations.length} passage${citations.length === 1 ? '' : 's'})`)
  lines.push('')
  if (!citations.length) {
    lines.push('_No passages were retrieved._')
  } else {
    citations.forEach((citation, index) => {
      lines.push(`### ${index + 1}. ${citation.id} — ${quote(citation.title) || 'untitled'}`)
      lines.push('')
      const facts = []
      if (citation.source_type) facts.push(`source: ${citation.source_type}`)
      if (citation.chunk_index !== undefined) facts.push(`passage ${citation.chunk_index + 1}`)
      if (citation.score !== undefined) facts.push(`score ${citation.score}`)
      if (facts.length) {
        lines.push(facts.join(' · '))
        lines.push('')
      }
      if (citation.matched_terms?.length) {
        lines.push(`Matched terms: ${citation.matched_terms.join(', ')}`)
        lines.push('')
      }
      if (citation.snippet) {
        lines.push('> ' + quote(citation.snippet))
        lines.push('')
      }
    })
  }

  const relevantPins = pinned.filter((item) => citations.some((citation) => citation.id === item.document_id))
  if (relevantPins.length) {
    lines.push('## Pinned evidence')
    lines.push('')
    relevantPins.forEach((item) => {
      lines.push(`- **${item.document_id}** ${quote(item.document_title) || ''}`.trim())
      lines.push(`  > ${quote(item.quote)}`)
      if (item.question) lines.push(`  kept for: ${quote(item.question)}`)
    })
    lines.push('')
  }

  return lines.join('\n')
}

export function reportFilename(generatedAt = new Date()) {
  const stamp = (generatedAt instanceof Date ? generatedAt : new Date(generatedAt))
    .toISOString()
    .slice(0, 16)
    .replace(/[:T]/g, '-')
  return `prodintel-report-${stamp}.md`
}
