import { expect, test } from 'claude-code/testing'

import { entry, newer } from './update'

const LOG = '# Changelog\n\n## 0.1.6 - Update notices.\n## 0.1.5 - Voice stops when the terminal closes.\n## 0.1.0 - First release.\n'

test('versions compare by number, not by text', () => {
  expect(newer('0.1.10', '0.1.9')).toBe(true)
  expect(newer('0.2.0', '0.1.9')).toBe(true)
  expect(newer('0.1.5', '0.1.5')).toBe(false)
  expect(newer('0.1.4', '0.1.5')).toBe(false)
  expect(newer('1.0', '0.9.9')).toBe(true)
})

test('the changelog gives the newest line, or the line for one version', () => {
  expect(entry(LOG)).toEqual({ version: '0.1.6', note: 'Update notices.' })
  expect(entry(LOG, '0.1.5')?.note).toBe('Voice stops when the terminal closes.')
  expect(entry(LOG, '9.9.9')).toBeNull()
  expect(entry('nothing here')).toBeNull()
})
