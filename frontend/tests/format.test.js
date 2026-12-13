import { describe, expect, it } from 'vitest'
import { compactNumber, dateTime, ms, relativeTime, sourceLabel, truncate } from '../src/lib/format.js'

describe('format helpers', () => {
  it('compacts large counts and keeps small ones exact', () => {
    expect(compactNumber(0)).toBe('0')
    expect(compactNumber(999)).toBe('999')
    expect(compactNumber(1200)).toBe('1.2k')
    expect(compactNumber(2_400_000)).toBe('2.4M')
    expect(compactNumber(null)).toBe('–')
  })

  it('formats latency without inventing precision', () => {
    expect(ms(0)).toBe('–')
    expect(ms(850)).toBe('850 ms')
    expect(ms(2500)).toBe('2.5 s')
    expect(ms(undefined)).toBe('–')
  })

  it('labels source types the way the UI shows them', () => {
    expect(sourceLabel('support_ticket')).toBe('Support Ticket')
    expect(sourceLabel('')).toBe('Document')
  })

  it('truncates with an ellipsis and leaves short text alone', () => {
    expect(truncate('short', 20)).toBe('short')
    expect(truncate('x'.repeat(30), 10)).toBe('xxxxxxxxxx…')
  })

  it('returns a dash for missing dates instead of Invalid Date', () => {
    expect(dateTime(null)).toBe('–')
    expect(relativeTime(undefined)).toBe('–')
  })

  it('describes recent timestamps in words', () => {
    expect(relativeTime(new Date().toISOString())).toBe('just now')
    const twoHoursAgo = new Date(Date.now() - 2 * 3600 * 1000).toISOString()
    expect(relativeTime(twoHoursAgo)).toBe('2 h ago')
  })
})
