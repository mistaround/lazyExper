import { test } from 'node:test'
import assert from 'node:assert/strict'
import { apply } from '../adapters/dsh/index.js'

test('DSH reads only the local memory API', async (t) => {
  let handler, provider
  apply({
    skills: {
      registerProvider(fn) {
        provider = fn()
      },
    },
    effect: (fn) => fn(),
    webServer: {
      register(r) {
        handler = r.resource
      },
    },
  })
  const skill = await provider.get()
  assert.match(skill.content, /lazyexper create/)
  assert.doesNotMatch(skill.content, /lazyexper connect/)
  const prev = process.env.LAZYEXPER_SERVER
  t.after(() => {
    if (prev === undefined) delete process.env.LAZYEXPER_SERVER
    else process.env.LAZYEXPER_SERVER = prev
  })
  process.env.LAZYEXPER_SERVER = 'http://127.0.0.1:8321'
  const mock = t.mock.method(global, 'fetch', async (url) => {
    assert.equal(
      url.href,
      'http://127.0.0.1:8321/lazyexper/tree.json?fleet=0&experiment=local%2FE1',
    )
    return Response.json({ ok: true })
  })
  const read = (q) =>
    handler(new Request('http://localhost/lazyexper/tree.json?' + q))
  assert.equal((await read('experiment=local/E1')).status, 200)
  assert.equal((await read('experiment=gpu/E1')).status, 400)
  process.env.LAZYEXPER_SERVER = 'https://example.org'
  assert.equal((await read('projects=1')).status, 503)
  assert.equal(mock.mock.callCount(), 1)
})
