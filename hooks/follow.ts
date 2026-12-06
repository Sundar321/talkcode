import type { Now } from '../types'

// What scripts/talkcode.py writes to ~/.talkcode/speech.json while it speaks.
// What a voice engine may write to ~/.talkcode/timing.json while it speaks, so the highlight can follow real playback
// instead of an estimate: which reading it is for, and each sentence's character range, start (epoch ms) and length (ms).
export type Timing = {
  gen?: number
  chunk?: number
  text?: string
  sent?: number[][] // [first character, end character, start ms, duration ms], added as each sentence starts playing
  mark?: number[] // [character, epoch ms]: the voice reports the character it is saying now, as it says each word
}

export type Speech = {
  gen?: number // the reading this belongs to
  state: 'reading' | 'stopped' | 'idle'
  session?: string // the Claude Code session whose reply this is
  hint?: string // what to press to resume: the shortcut in use, or a slash command
  chunk?: number
  total?: number
  text?: string
  t0?: number // epoch ms when this sentence group started
  cps?: number // measured speaking speed, characters per second
  elapsed?: number // seconds spoken, when stopped
  ts?: number // epoch ms of the last update
}

const STOPPED_VISIBLE_MS = 120_000

const split = (text: string) => text.split(/\s+/).filter(Boolean)

// Which word is being spoken, given how far through the sentence group the voice is (0..1).
// Longer words, and words that end a clause, take longer to say.
export function wordIndex(text: string, progress: number): number {
  const words = split(text)
  const weights = words.map(w => w.length + (/[.,:;!?]$/.test(w) ? 5 : 0))
  const target = progress * weights.reduce((a, b) => a + b, 0)
  let seen = 0
  for (let i = 0; i < weights.length; i++) {
    seen += weights[i] ?? 0
    if (target < seen) return i
  }
  return Math.max(0, words.length - 1)
}

// The word being spoken according to the engine's own timing, or null when the engine gave none for this reading.
// Before the first sentence starts to play it holds on the first word.
function fromTiming(s: Speech, t: Timing | null | undefined, ms: number): number | null {
  if (!t || !s.text || t.text !== s.text || t.gen !== s.gen || t.chunk !== s.chunk) return null
  if (t.mark) return Math.min(split(s.text.slice(0, t.mark[0] ?? 0)).length, split(s.text).length - 1) // the word at that character
  if (!t.sent) return null
  const at = s.state === 'reading' ? ms : (s.ts ?? ms)
  let k = -1
  for (let i = 0; i < t.sent.length; i++) if ((t.sent[i]?.[2] ?? Infinity) <= at) k = i
  if (k < 0) return 0
  const [from = 0, to = 0, start = 0, length = 1] = t.sent[k] ?? []
  const progress = Math.min(0.999, Math.max(0, (at - start) / Math.max(length, 1)))
  return split(s.text.slice(0, from)).length + wordIndex(s.text.slice(from, to), progress)
}

// What this terminal should show now, or null for nothing. Only this session's own reply counts, so a reply being
// read for another terminal never lights up here.
// ponytail: the word is an estimate from elapsed time and measured speed; the sentence group is exact.
export function now(s: Speech | null, ms: number, session: string, timing?: Timing | null): Now | null {
  if (!s || s.state === 'idle' || !s.session || s.session !== session) return null
  if (!s.text || !s.cps || !s.chunk || !s.total) return null
  if (s.state === 'stopped' && ms - (s.ts ?? 0) > STOPPED_VISIBLE_MS) return null

  const seconds = s.state === 'reading' ? (ms - (s.t0 ?? ms)) / 1000 : (s.elapsed ?? 0)
  const progress = Math.min(0.999, Math.max(0, (seconds * s.cps) / s.text.length))
  if (split(s.text).length === 0) return null
  const word = fromTiming(s, timing, ms) ?? wordIndex(s.text, progress)
  return { state: s.state, chunk: s.chunk, total: s.total, text: s.text, word, hint: s.hint || '/talkcode:resume' }
}

const norm = (w: string) => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')
const same = (a: string, b: string) => a === b || (a.length > 2 && b.length > 2 && (a.startsWith(b) || b.startsWith(a)))

// Where the spoken word sits in a printed block of Claude's reply: the index of that word among the block's
// whitespace-separated words, or -1 when this block is not what is being read. The voice gets a cleaned copy of
// the reply (no markdown marks, no code), so words are compared by their letters and digits only.
export function locate(block: string, spoken: string, word: number): number {
  const printed = split(block).map((w, i) => ({ i, n: norm(w) })).filter(w => w.n)
  const said = split(spoken).map((w, i) => ({ i, n: norm(w) })).filter(w => w.n)
  if (!said.length || !printed.length) return -1

  const k = Math.max(0, said.findIndex(w => w.i >= word)) // the spoken word, among words that have letters
  const head = Math.min(3, said.length)
  let start = -1
  for (let s = 0; s + head <= printed.length && start < 0; s++) {
    if (said.slice(0, head).every((w, j) => same(w.n, printed[s + j]?.n ?? ''))) start = s
  }
  if (start < 0) return -1

  let pos = start
  for (let j = 1; j <= k; j++) {
    let next = pos + 1
    for (let ahead = 1; ahead <= 4 && pos + ahead < printed.length; ahead++) {
      if (same(said[j]?.n ?? '', printed[pos + ahead]?.n ?? '')) {
        next = pos + ahead
        break
      }
    }
    pos = Math.min(next, printed.length - 1)
  }
  return printed[pos]?.i ?? -1
}
