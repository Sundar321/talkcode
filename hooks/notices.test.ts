import { expect, test } from 'claude-code/testing'

declare const setTimeout: (f: (...a: any[]) => void, ms: number) => unknown

// The engine is stood in for by hooks: a call on `$` is answered `{ value }`.
const boot = async ($: any, on: any, seen: unknown, env: string | undefined) => {
  const toasts: string[] = []
  const set: unknown[] = []
  let fetched = 0
  on('http.fetch', () => (fetched++, { value: { status: 200, ok: true, headers: {}, text: '## 0.9.0 - Big fix.' } }))
  on('store.get', () => ({ value: seen }))
  on('store.set', (_: unknown, e: { value: unknown }) => (set.push(e.value), { value: { isSet: true, version: 1 } }))
  on('env.get', (_: unknown, e: { name: string }) => ({ value: e.name === 'TALKCODE_UPDATE_CHECK' ? env : undefined }))
  on('ui.toast', (_: unknown, e: { text: string }) => (toasts.push(e.text), { value: undefined }))
  on('fs.read', (_: unknown, e: { path: string }) => ({
    value: e.path.endsWith('plugin.json') ? '{"version":"0.1.6"}' : e.path.endsWith('CHANGELOG.md') ? '## 0.1.6 - Test note.' : (() => { throw new Error('none') })(),
  }))
  on('session.id', () => ({ value: 'abc' }))
  on('clock.every', () => ({ value: undefined }))
  on('clock.now', () => ({ value: 0 }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await new Promise(r => setTimeout(r, 300))
  return { toasts, set, fetched: () => fetched }
}

test('after an update the toast says what changed', async ($, on) => {
  const { toasts } = await boot($, on, '0.0.1', undefined)
  expect(toasts.length).toBe(1)
  expect(toasts[0]).toBe('TalkCode updated to 0.1.6: Test note.')
})

test('a first run and an unchanged version say nothing', async ($, on) => {
  expect((await boot($, on, undefined, undefined)).toasts).toEqual([])
})

test('the same version says nothing', async ($, on) => {
  expect((await boot($, on, '0.1.6', undefined)).toasts).toEqual([])
})

test('the update check is off unless asked for, and then says what is new', async ($, on) => {
  const off = await boot($, on, '0.1.6', undefined)
  expect(off.fetched()).toBe(0)
})

test('with TALKCODE_UPDATE_CHECK=1 a newer published version is announced in one line', async ($, on) => {
  const r = await boot($, on, '0.1.6', '1')
  expect(r.fetched()).toBe(1)
  expect(r.toasts).toEqual(['TalkCode 0.9.0 is available: Big fix. Type /talkcode:update'])
})
