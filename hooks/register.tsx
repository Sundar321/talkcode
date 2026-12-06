import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Now } from '../types'
import { locate, now } from './follow'

const shown = atom({ plugin: 'talkcode', key: 'now' } as const, null)

const ORANGE = '#D97757' // Claude's brand orange
const INK = '#1f1a17'
const CODE = '#B1B9F9' // inline code colour, as Claude Code draws it
const INLINE = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`)/

// The same words without markdown marks, which is how the voice receives them.
const plain = (t: string) => t.replace(/\*\*|__|`/g, '').replace(/^#{1,6}\s+/gm, '')

// While TalkCode speaks, the part of Claude's reply being read is drawn with the current word highlighted in
// Claude orange, right where it is printed. Nothing is drawn for other terminals, other replies, or when idle.
// It only reads ~/.talkcode/speech.json; the Python script is what speaks.
export const register: Register = on => {
  let last = ''

  on('session.start', async ($, e, next) => {
    const own = await $.env.get('TALKCODE_HOME')
    const home = (await $.env.get('USERPROFILE')) ?? (await $.env.get('HOME')) ?? ''
    const dir = own || `${home}/.talkcode`
    const me = await $.session.id()
    $.clock.every(250, async () => {
      let v: Now | null = null
      try {
        v = now(JSON.parse(await $.fs.read(`${dir}/speech.json`)), await $.clock.now(), me)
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

  // The block being read is redrawn in place with the current word highlighted. Bold, inline code, headings, list
  // markers and indents are kept. Tables and code blocks are not read, so they are left to Claude Code untouched.
  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    const v = await read($, shown)
    if (!v || e.props.isSummary) return next(e)
    const text: string = e.props.text
    if (/^\s*\|/m.test(text) || /^\s*(```|~~~)/m.test(text)) return next(e)
    const at = locate(plain(text), v.text, v.word)
    if (at < 0) return next(e) // this block is not the one being read

    const { Box, Text } = $.ui.resolve(e)
    let n = -1
    const lines = text.split('\n').map(raw => {
      const head = /^#{1,6}\s+(.*)$/.exec(raw)
      return (head ? head[1] ?? "" : raw).split(INLINE).map(seg => {
        const bold = !!head || /^(\*\*|__)[\s\S]+\1$/.test(seg)
        const code = /^`[\s\S]+`$/.test(seg)
        const inner = code ? seg.slice(1, -1) : /^(\*\*|__)[\s\S]+\1$/.test(seg) ? seg.slice(2, -2) : seg
        const parts = inner.split(/(\s+)/).map(part => {
          if (!part || /^\s+$/.test(part)) return part
          n++
          return n === at ? <Text backgroundColor={ORANGE} color={INK} bold>{part}</Text> : part
        })
        return <Text bold={bold} color={code ? CODE : undefined}>{parts}</Text>
      })
    })
    return (
      <Box>
        <Text>{e.props.isFirstOfReply ? '● ' : '  '}</Text>
        <Box flexDirection="column" flexGrow={1}>
          {lines.map(parts => <Text>{parts.length ? parts : ' '}</Text>)}
          {v.state === 'stopped' ? <Text color={ORANGE}>{`Stopped. ${v.hint} to resume`}</Text> : null}
        </Box>
      </Box>
    )
  })
}
