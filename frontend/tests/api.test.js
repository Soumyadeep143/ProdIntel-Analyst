import { describe, expect, it } from 'vitest'
import { API_BASE, ApiError, api } from '../src/api.js'

describe('api client', () => {
  it('never falls back to localhost in a deployed build', () => {
    expect(API_BASE).toBe('https://prodintel-analyst.onrender.com')
    expect(API_BASE.endsWith('/')).toBe(false)
  })

  it('exposes every endpoint the dashboard uses', () => {
    const expected = [
      'health', 'systemInfo', 'models', 'stats', 'documents', 'document', 'deleteDocument',
      'ingestJobs', 'reseedSample', 'query', 'history', 'clearHistory', 'deleteHistoryItem',
      'startResearch', 'researchJob', 'researchList', 'runEvals', 'upload',
    ]
    expected.forEach((name) => expect(typeof api[name]).toBe('function'))
  })

  it('carries the status and code on an error so the UI can explain it', () => {
    const error = new ApiError('nope', { status: 422, code: 'invalid_file', payload: { detail: 'nope' } })
    expect(error).toBeInstanceOf(Error)
    expect(error.status).toBe(422)
    expect(error.code).toBe('invalid_file')
    expect(error.payload).toEqual({ detail: 'nope' })
  })
})
