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

// Two sentences. The engine says the first starts at 5_000 and lasts 4 s, the second starts at 9_100 and lasts 2 s.
const TWO = 'First sentence is here. Second one now.'
const TIMED = { state: 'reading' as const, session: ME, gen: 7, chunk: 1, total: 1, text: TWO, t0: 1_000, cps: 10 }
const TIMING = { gen: 7, chunk: 1, text: TWO, sent: [[0, 23, 5_000, 4_000], [24, 39, 9_100, 2_000]] }
const word = (ms: number, timing: typeof TIMING | null = TIMING, extra = {}) => {
  const n = now({ ...TIMED, ...extra }, ms, ME, timing)
  return TWO.split(' ')[n?.word ?? -1]
}

test('with the voice engine timing the word follows real playback, not the estimate', () => {
  expect(word(2_000)).toBe('First') // nothing has played yet: hold on the first word, whatever the estimate says
  expect(word(5_100)).toBe('First')
  expect(word(8_900)).toBe('here.') // end of the first sentence
  expect(word(9_150)).toBe('Second') // the second sentence has just started
  expect(word(10_900)).toBe('now.')
})

test('between sentences the word waits at the end of the last one', () => {
  expect(word(9_050)).toBe('here.')
})

test('stopped: the word is held where playback was when it stopped', () => {
  expect(word(99_000, TIMING, { state: 'stopped', ts: 10_000 })).toBe('one') // stopped partway through the second sentence
})

test('timing for another reading is ignored and the estimate is used', () => {
  const stale = { ...TIMING, gen: 6 }
  expect(now({ ...TIMED, t0: 1_000 }, 1_000, ME, stale)?.word).toBe(0)
  const est = now({ ...TIMED, t0: 1_000 }, 3_000, ME, stale)?.word ?? 0 // 2 s at 10 chars/s: into the first sentence
  const real = now({ ...TIMED, t0: 1_000 }, 3_000, ME, TIMING)?.word ?? -1 // the real clock says nothing has played yet
  expect(est).toBeGreaterThan(0)
  expect(real).toBe(0)
})

// A voice that reports the character it is saying (the Windows speech engine does): the word is simply the one at that character.
const MARKED = (mark: number[], extra = {}) =>
  TWO.split(' ')[now({ ...TIMED, ...extra }, 50_000, ME, { gen: 7, chunk: 1, text: TWO, mark })?.word ?? -1]

test('a character mark names the word being said', () => {
  expect(MARKED([0, 1])).toBe('First')
  expect(MARKED([6, 1])).toBe('sentence')
  expect(MARKED([24, 1])).toBe('Second') // the first character of the second sentence
  expect(MARKED([36, 1])).toBe('now.')
  expect(MARKED([999, 1])).toBe('now.') // never past the last word
})

test('a character mark holds when stopped, and a mark from another reading is ignored', () => {
  expect(MARKED([13, 1], { state: 'stopped', ts: 99_000 })).toBe('is')
  const other = now({ ...TIMED, t0: 1_000 }, 1_000, ME, { gen: 8, chunk: 1, text: TWO, mark: [24, 1] })
  expect(other?.word).toBe(0) // falls back to the estimate, which is at the start
})
