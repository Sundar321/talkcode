import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Now } from '../types'
import { locate, now } from './follow'
import { entry, newer } from './update'

const CHANGELOG = 'https://raw.githubusercontent.com/Sundar321/talkcode/main/CHANGELOG.md'

// One-line notices. After an update: what changed (read from the bundled CHANGELOG.md, no network). Only when the user
// sets TALKCODE_UPDATE_CHECK=1: whether a newer version is published. Never blocks startup and never throws.
async function notices($: any) {
  const root = $.plugin.root
  const { version } = JSON.parse(await $.fs.read(`${root}/.claude-plugin/plugin.json`))
  const seen = await $.store.get('seen')
  await $.store.set('seen', version)
  if (typeof seen === 'string' && newer(version, seen)) {
    const here = entry(await $.fs.read(`${root}/CHANGELOG.md`), version)
    $.ui.toast(`TalkCode updated to ${version}${here ? `: ${here.note}` : ''}`)
    return
  }
  if ((await $.env.get('TALKCODE_UPDATE_CHECK')) !== '1') return
  const r = await $.http.fetch(CHANGELOG, { timeoutMs: 5000 })
  const top = r.ok ? entry(r.text) : null
  if (top && newer(top.version, version)) $.ui.toast(`TalkCode ${top.version} is available: ${top.note} Type /talkcode:update`)
}

const shown = atom({ plugin: 'talkcode', key: 'now' } as const, null)

const ORANGE = '#D97757' // Claude's brand orange
const INK = '#1f1a17'
const CODE = '#B1B9F9' // inline code colour, as Claude Code draws it
const INLINE = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`)/

const words = (t: string) => t.split(/\s+/).filter(Boolean).length

// The reply split into blocks at blank lines, keeping a fenced code block (which may hold blank lines) in one piece.
function blocks(text: string): string[] {
  const out: string[] = []
  let cur: string[] = []
  let fenced = false
  for (const line of text.split('\n')) {
    if (/^\s*(```|~~~)/.test(line)) fenced = !fenced
    if (!fenced && line.trim() === '' && !/^\s*(```|~~~)/.test(line)) {
      if (cur.length) out.push(cur.join('\n'))
      cur = []
    } else cur.push(line)
  }
  if (cur.length) out.push(cur.join('\n'))
  return out
}

// The same words without markdown marks, which is how the voice receives them.
const plain = (t: string) => t.replace(/\*\*|__|`/g, '').replace(/^#{1,6}\s+/gm, '')

// While TalkCode speaks, the part of Claude's reply being read is drawn with the current word highlighted in
// Claude orange, right where it is printed. Nothing is drawn for other terminals, other replies, or when idle.
// It only reads ~/.talkcode/speech.json; the Python script is what speaks.
export const register: Register = on => {
  let last = ''
  let beat = ''

  // A normal exit says goodbye at once; a closed window is caught by the heartbeat going quiet.
  on('session.end', async ($, e, next) => {
    if (beat) await $.fs.write(beat, 'bye').catch(() => {})
    return next(e)
  })

  // Alt+S stops or resumes, Alt+R rereads, for THIS terminal's own reply. Only the terminal being typed in hears the key,
  // so it works on that terminal's reply even while another terminal is reading in the background.
  let me = ''
  let seen = ''
  on('ui.key', { component: 'Prompt' }, async ($, e, next) => {
    const act = e.meta && !e.ctrl && !e.shift ? ({ s: 'toggle', r: 'restart' } as Record<string, string>)[e.key] : undefined
    if (!act || !me) return next(e)
    void $.process.run(['bash', `${$.plugin.root}/hooks/run.sh`, act, '--session', me]).catch(() => {})
    return {}
  })

  on('session.start', async ($, e, next) => {
    const own = await $.env.get('TALKCODE_HOME')
    const home = (await $.env.get('USERPROFILE')) ?? (await $.env.get('HOME')) ?? ''
    const dir = own || `${home}/.talkcode`
    me = await $.session.id()
    notices($).catch(() => {})
    beat = `${dir}/ui-${me.replace(/[^A-Za-z0-9-]/g, '')}.beat`
    let ticks = 0
    $.clock.every(150, async () => {
      // A heartbeat about once a second: the voice stops itself when it ends, because the terminal has been closed.
      if (ticks++ % 7 === 0) await $.fs.write(beat, String(await $.clock.now())).catch(() => {})
      // While this terminal has the focus, say so: the system-wide shortcuts act on the terminal you are in.
      if (ticks % 3 === 0) {
        const f = (await $.state.get({ plugin: 'engine', key: 'focus' }).catch(() => null))?.value
        const id = me.replace(/[^A-Za-z0-9-]/g, '')
        if (f === 'focused') await $.fs.write(`${dir}/ui-${id}.focus`, '1').catch(() => {})
        if (String(f) !== seen) await $.fs.write(`${dir}/ui-${id}.focusstate`, (seen = String(f))).catch(() => {}) // diagnostic
      }
      let v: Now | null = null
      try {
        const timing = await $.fs.read(`${dir}/timing.json`).then(JSON.parse, () => null) // only some voices write one
        v = now(JSON.parse(await $.fs.read(`${dir}/speech.json`)), await $.clock.now(), me, timing)
      } catch {
        v = null // no file yet, or half written: show nothing this tick
      }
      const key = JSON.stringify(v)
      if (key === last) return
      last = key
      await update($, shown, () => v)
    })
    return next(e)
  })

  // Claude Code draws every block of the reply itself (tables, code, lists, links), exactly as usual. Only the one block
  // holding the word being spoken is redrawn, with that word highlighted. Bold, inline code, headings, bullets and
  // indents are kept in it. Tables and code are not read, so they never take the highlight.
  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    const v = await read($, shown)
    if (!v || e.props.isSummary) return next(e)
    const text: string = e.props.text
    const bs = blocks(text)
    const readable = bs.map(b => !/^\s*\|/m.test(b) && !/^\s*(```|~~~)/m.test(b))
    const at = locate(plain(bs.filter((_, i) => readable[i]).join('\n\n')), v.text, v.word)
    if (at < 0) return next(e) // this reply is not the one being read

    // Which block holds word number `at`, and which word that is inside it.
    let target = -1
    let local = at
    for (let i = 0; i < bs.length && target < 0; i++) {
      if (!readable[i]) continue
      const count = words(plain(bs[i] ?? ''))
      if (local < count) target = i
      else local -= count
    }
    if (target < 0) return next(e)

    const { Box, Text } = $.ui.resolve(e)
    const first = (i: number) => !!e.props.isFirstOfReply && i === 0
    const out = []
    for (let i = 0; i < bs.length; i++) {
      const block = bs[i] ?? ''
      let body
      if (i !== target) {
        body = await next({ ...e, props: { ...e.props, text: block, isFirstOfReply: first(i) } })
      } else {
        let n = -1
        const lines = block.split('\n').map(raw => {
          const head = /^#{1,6}\s+(.*)$/.exec(raw)
          return (head ? head[1] ?? '' : raw).split(INLINE).map(seg => {
            const bold = !!head || /^(\*\*|__)[\s\S]+\1$/.test(seg)
            const code = /^`[\s\S]+`$/.test(seg)
            const inner = code ? seg.slice(1, -1) : /^(\*\*|__)[\s\S]+\1$/.test(seg) ? seg.slice(2, -2) : seg
            const parts = inner.split(/(\s+)/).map(part => {
              if (!part || /^\s+$/.test(part)) return part
              n++
              return n === local ? <Text backgroundColor={ORANGE} color={INK} bold>{part}</Text> : part
            })
            return <Text bold={bold} color={code ? CODE : undefined}>{parts}</Text>
          })
        })
        body = (
          <Box>
            <Text>{first(i) ? '● ' : '  '}</Text>
            <Box flexDirection="column" flexGrow={1}>
              {lines.map(parts => <Text>{parts.length ? parts : ' '}</Text>)}
            </Box>
          </Box>
        )
      }
      out.push(<Box marginTop={i > 0 ? 1 : 0}>{body}</Box>)
    }
    return (
      <Box flexDirection="column">
        {out}
        {v.state === 'stopped' ? <Text color={ORANGE}>{`  Stopped. ${v.hint} to resume`}</Text> : null}
      </Box>
    )
  })
}
