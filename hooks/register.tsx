import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Now } from '../types'
import { now } from './follow'

const shown = atom({ plugin: 'talkcode', key: 'now' } as const, null)

const ORANGE = '#D97757' // Claude's brand orange
const INK = '#1f1a17'

// While TalkCode speaks, the sentence being read is shown above the prompt with the current word highlighted in
// Claude orange. Nothing is drawn for other terminals, other replies, or when idle.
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

  // Claude's reply is left exactly as Claude Code draws it (tables, indents, code, links). The sentence being read, with
  // the current word highlighted, is shown in a one-line band above the prompt instead.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const v = await read($, shown)
    if (!v || e.props.hasSurvey) return next(e)

    const { Box, Text } = $.ui.resolve(e)
    const parts = v.text.split(/(\s+)/).map((part, i, all) => {
      if (!part || /^\s+$/.test(part)) return part
      const word = all.slice(0, i).filter(p => p && !/^\s+$/.test(p)).length
      return word === v.word ? <Text backgroundColor={ORANGE} color={INK} bold>{part}</Text> : part
    })
    return (
      <Box flexDirection="column">
        <Text>
          <Text color={ORANGE}>{v.state === 'stopped' ? '■ ' : '▶ '}</Text>
          {parts}
        </Text>
        {v.state === 'stopped' ? <Text color={ORANGE}>{`Stopped. ${v.hint} to resume`}</Text> : null}
      </Box>
    )
  })
}
