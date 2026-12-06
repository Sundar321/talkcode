import { expect, test } from 'claude-code/testing'

import { locate, now, wordIndex } from './follow'

const TEXT = 'I fixed it and added a regression test.'
const ME = 'session-a'

test('the word moves forward as the sentence is spoken', () => {
  expect(wordIndex(TEXT, 0)).toBe(0)
  expect(wordIndex(TEXT, 0.999)).toBe(7)
  const mid = wordIndex(TEXT, 0.5)
  expect(mid).toBeGreaterThan(2)
  expect(mid).toBeLessThan(7)
})

test('reading: the word follows the clock; idle and missing show nothing', () => {
  const s = { state: 'reading' as const, session: ME, chunk: 2, total: 4, text: TEXT, t0: 1_000_000, cps: 10 }
  expect(now(s, 1_000_000, ME)?.word).toBe(0)
  const late = now(s, 1_002_500, ME) // 2.5 s at 10 chars/s = 25 of 39 characters
  expect(TEXT.split(' ')[late?.word ?? 0]).toBe('regression')
  expect(late?.chunk).toBe(2)
  expect(now({ state: 'idle' }, 1_000_000, ME)).toBeNull()
  expect(now(null, 1_000_000, ME)).toBeNull()
})

test('another terminal never sees this reply', () => {
  const s = { state: 'reading' as const, session: 'session-b', chunk: 1, total: 1, text: TEXT, t0: 1_000_000, cps: 10 }
  expect(now(s, 1_001_000, ME)).toBeNull()
  expect(now({ ...s, session: undefined }, 1_001_000, ME)).toBeNull()
  expect(now({ ...s, session: ME }, 1_001_000, ME)).not.toBeNull()
})

test('stopped: the word is held where it stopped, and the view expires', () => {
  const s = { state: 'stopped' as const, session: ME, chunk: 2, total: 4, text: TEXT, t0: 1_000_000, cps: 10, elapsed: 2.5, ts: 1_005_000 }
  expect(TEXT.split(' ')[now(s, 1_006_000, ME)?.word ?? 0]).toBe('regression')
  expect(TEXT.split(' ')[now(s, 1_090_000, ME)?.word ?? 0]).toBe('regression') // however long the pause
  expect(now(s, 1_200_000, ME)).toBeNull() // two minutes on, it goes away
})

test('locate finds the spoken word in the printed block, through markdown', () => {
  const block = 'Intro line.\n\nI found the bug: the **date filter** ignored `time zones`. I fixed it and added a regression test.'
  const words = block.split(/\s+/).filter(Boolean)
  const spoken = 'I fixed it and added a regression test.'
  expect(words[locate(block, spoken, 0)]).toBe('I')
  expect(words[locate(block, spoken, 6)]).toBe('regression')
  expect(words[locate(block, 'the date filter ignored time zones.', 2)]).toBe('filter**')
  expect(locate(block, 'Something else entirely is spoken here.', 1)).toBe(-1)
})

test('locate ignores symbol-only words and tolerates a link', () => {
  const block = '- see [the docs](https://example.com) for details'
  const words = block.split(/\s+/).filter(Boolean)
  expect(words[locate(block, 'see the docs for details', 2)]).toContain('docs')
})
