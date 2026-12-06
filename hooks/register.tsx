import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Now } from '../types'
import { locate, now } from './follow'

const shown = atom({ plugin: 'talkcode', key: 'now' } as const, null)

const ORANGE = '#D97757' // Claude's brand orange
const INK = '#1f1a17'

// Plain text for the block being read: the same words, without markdown marks that would show up raw.
const plain = (t: string) => t.replace(/\*\*|__|`/g, '').replace(/^#{1,6}\s+/gm, '')

// While TalkCode speaks, the part of Claude's reply that is being read is drawn with the current word highlighted
// in Claude orange, right where it is printed. Nothing is drawn for other terminals, other replies, or when idle.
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

  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    const v = await read($, shown)
    if (!v || e.props.isSummary) return next(e)
    const body = plain(e.props.text)
    const at = locate(body, v.text, v.word)
    if (at < 0) return next(e) // this block is not the one being read

    const { Box, Text } = $.ui.resolve(e)
    let n = -1
    const lines = body.split('\n').map(line =>
      line.split(/(\s+)/).map(part => {
        if (!part || /^\s+$/.test(part)) return part
        n++
        return n === at ? <Text backgroundColor={ORANGE} color={INK} bold>{part}</Text> : part
      }),
    )
    return (
      <Box>
        <Text color={ORANGE}>{e.props.isFirstOfReply ? '● ' : '  '}</Text>
        <Box flexDirection="column" flexGrow={1}>
          {lines.map(parts => <Text>{parts.length ? parts : ' '}</Text>)}
          {v.state === 'stopped' ? <Text color={ORANGE}>{`Stopped. ${v.hint} to resume`}</Text> : null}
        </Box>
      </Box>
    )
  })
}
