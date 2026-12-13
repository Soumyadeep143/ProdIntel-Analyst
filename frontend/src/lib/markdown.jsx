import React from 'react'

// Small markdown renderer: headings, bold, italics, inline code, lists, tables,
// blockquotes, paragraphs and [DOC-ID] citation chips. It builds React elements
// only, never raw HTML, so model output cannot inject markup.
function renderInline(text, keyPrefix) {
  const nodes = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|\[[A-Za-z][\w .:#/-]*\]|\d+(?:\.\d+)?%)/g
  let lastIndex = 0
  let match
  let index = 0
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) nodes.push(text.slice(lastIndex, match.index))
    const token = match[0]
    const key = `${keyPrefix}-${index++}`
    if (token.startsWith('**')) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>)
    } else if (token.startsWith('`')) {
      nodes.push(<code key={key} className="md-code">{token.slice(1, -1)}</code>)
    } else if (token.startsWith('[')) {
      const inner = token.slice(1, -1)
      if (/\d/.test(inner)) {
        nodes.push(<span key={key} className="md-cite">{inner}</span>)
      } else {
        nodes.push(token)
      }
    } else if (token.startsWith('*')) {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>)
    } else {
      nodes.push(<span key={key} className="md-num">{token}</span>)
    }
    lastIndex = match.index + token.length
  }
  if (lastIndex < text.length) nodes.push(text.slice(lastIndex))
  return nodes
}

export default function Markdown({ text }) {
  if (!text) return null
  const lines = String(text).replace(/\r\n/g, '\n').split('\n')
  const blocks = []
  let index = 0
  let key = 0

  while (index < lines.length) {
    const line = lines[index]

    if (!line.trim()) {
      index += 1
      continue
    }

    if (/^\s*\|.*\|\s*$/.test(line)) {
      const rows = []
      while (index < lines.length && /^\s*\|.*\|\s*$/.test(lines[index])) {
        rows.push(lines[index].trim())
        index += 1
      }
      const cells = rows.map((row) => row.replace(/^\||\|$/g, '').split('|').map((cell) => cell.trim()))
      const body = cells.filter((row) => !row.every((cell) => /^:?-{2,}:?$/.test(cell)))
      if (body.length) {
        const [head, ...rest] = body
        blocks.push(
          <div className="md-table-wrap" key={`t-${key++}`}>
            <table className="md-table">
              <thead>
                <tr>{head.map((cell, i) => <th key={i}>{renderInline(cell, `h${i}`)}</th>)}</tr>
              </thead>
              <tbody>
                {rest.map((row, r) => (
                  <tr key={r}>{row.map((cell, c) => <td key={c}>{renderInline(cell, `c${r}-${c}`)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>,
        )
      }
      continue
    }

    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    if (heading) {
      const level = heading[1].length
      const Tag = level === 1 ? 'h3' : level === 2 ? 'h4' : 'h5'
      blocks.push(<Tag className={`md-h md-h${level}`} key={`h-${key++}`}>{renderInline(heading[2], `hd${key}`)}</Tag>)
      index += 1
      continue
    }

    if (/^\s*[-*+]\s+/.test(line)) {
      const items = []
      while (index < lines.length) {
        if (/^\s*[-*+]\s+/.test(lines[index])) {
          items.push(lines[index].replace(/^\s*[-*+]\s+/, ''))
          index += 1
        } else if (!lines[index].trim() && /^\s*[-*+]\s+/.test(lines[index + 1] || '')) {
          index += 1  // models often put a blank line between list items
        } else {
          break
        }
      }
      blocks.push(
        <ul className="md-list" key={`u-${key++}`}>
          {items.map((item, i) => <li key={i}>{renderInline(item, `li${key}-${i}`)}</li>)}
        </ul>,
      )
      continue
    }

    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items = []
      while (index < lines.length) {
        if (/^\s*\d+[.)]\s+/.test(lines[index])) {
          items.push(lines[index].replace(/^\s*\d+[.)]\s+/, ''))
          index += 1
        } else if (!lines[index].trim() && /^\s*\d+[.)]\s+/.test(lines[index + 1] || '')) {
          index += 1
        } else {
          break
        }
      }
      blocks.push(
        <ol className="md-list" key={`o-${key++}`}>
          {items.map((item, i) => <li key={i}>{renderInline(item, `oli${key}-${i}`)}</li>)}
        </ol>,
      )
      continue
    }

    if (/^\s*>\s?/.test(line)) {
      const quote = []
      while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
        quote.push(lines[index].replace(/^\s*>\s?/, ''))
        index += 1
      }
      blocks.push(<blockquote className="md-quote" key={`q-${key++}`}>{renderInline(quote.join(' '), `q${key}`)}</blockquote>)
      continue
    }

    const paragraph = []
    while (
      index < lines.length &&
      lines[index].trim() &&
      !/^(#{1,4})\s+/.test(lines[index]) &&
      !/^\s*[-*+]\s+/.test(lines[index]) &&
      !/^\s*\d+[.)]\s+/.test(lines[index]) &&
      !/^\s*\|.*\|\s*$/.test(lines[index])
    ) {
      paragraph.push(lines[index])
      index += 1
    }
    blocks.push(<p className="md-p" key={`p-${key++}`}>{renderInline(paragraph.join(' '), `p${key}`)}</p>)
  }

  return <div className="markdown">{blocks}</div>
}
