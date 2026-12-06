import { expect, test } from 'claude-code/testing'

const NOW = { state: 'reading', chunk: 1, total: 1, text: 'Bold words and code here.', word: 1, hint: 'Ctrl+Alt+S' }
const MSG = (text: string) => ({
  plugin: 'talkcode',
  surface: 'terminal',
  component: 'AssistantMessage',
  props: { text, isFirstOfReply: true, isSummary: false },
}) as const

const REPLY = 'First **bold** paragraph here.\n\n| Part | Status |\n|---|---|\n| Table | Not read |\n\n- Second `code` item.\n  - Nested item.'
const NOW2 = { ...NOW, text: 'First bold paragraph here.\n\n Second code item. Nested item.' }

test('a reply with a table: the word is highlighted in its own block and the table is left to Claude Code', async ($, on) => {
  on('state.get', () => ({ value: { value: { ...NOW2, word: 1 }, version: 1 }, }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>{'engine:' + (e.props as { text: string }).text.split('\n')[0]}</Text>
  })
  const ui = await $.ui.mount(MSG(REPLY) as never)
  expect(await ui.find({ type: 'Text', text: /engine:\| Part/ })).toBeDefined() // table: Claude Code's own drawing
  expect(await ui.find({ type: 'Text', text: /engine:- Second/ })).toBeDefined() // other blocks too
  expect(await ui.find({ type: 'Text', text: /^bold$/ })).toBeDefined() // the spoken word, highlighted
  await ui.unmount()
})

test('the word in a later block is highlighted there', async ($, on) => {
  on('state.get', () => ({ value: { value: { ...NOW2, word: 5 }, version: 1 } }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>{'engine:' + (e.props as { text: string }).text.split('\n')[0]}</Text>
  })
  const ui = await $.ui.mount(MSG(REPLY) as never)
  expect(await ui.find({ type: 'Text', text: /engine:First/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^code$/ })).toBeDefined()
  await ui.unmount()
})

test('a reply that is only a table is left to Claude Code', async ($, on) => {
  on('state.get', () => ({ value: { value: NOW, version: 1 } }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  const ui = await $.ui.mount(MSG('| Bold | words |\n|---|---|') as never)
  expect(await ui.find({ type: 'Text', text: /engine/ })).toBeDefined()
  await ui.unmount()
})
