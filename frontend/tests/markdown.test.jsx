import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import React from 'react'
import Markdown from '../src/lib/markdown.jsx'

const render = (text) => renderToStaticMarkup(<Markdown text={text} />)

describe('markdown renderer', () => {
  it('turns document ids into citation chips', () => {
    const html = render('Churn is driven by billing errors [SUP-1042] and export limits [GH-340].')
    expect(html).toContain('class="md-cite"')
    expect(html).toContain('SUP-1042')
    expect(html).toContain('GH-340')
  })

  it('keeps bracketed text without a digit as plain text', () => {
    const html = render('This is [not a citation] at all.')
    expect(html).not.toContain('md-cite')
    expect(html).toContain('[not a citation]')
  })

  it('renders lists, tables and headings', () => {
    const html = render('# Heading\n\n- one\n- two\n\n| a | b |\n| --- | --- |\n| 1 | 2 |')
    expect(html).toContain('md-h1')
    expect(html).toContain('<ul class="md-list">')
    expect(html).toContain('<table class="md-table">')
  })

  it('keeps a numbered list together when items are separated by blank lines', () => {
    const html = render('1. first\n\n2. second\n\n3. third')
    expect((html.match(/<li>/g) || []).length).toBe(3)
  })

  it('never emits raw html from model output', () => {
    const html = render('Careful <script>alert(1)</script> and <img src=x onerror=alert(1)>')
    expect(html).not.toContain('<script>')
    expect(html).not.toContain('<img')
    expect(html).toContain('&lt;script&gt;')
  })
})
