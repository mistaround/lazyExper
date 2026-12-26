import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { openQueue, excerpt } from '../adapters/dsh/capture.js'

const message = (seq, text = 'baseline') => ({
  type: 'user/message',
  seq,
  time: Date.now(),
  data: { source: { kind: 'user' }, content: [{ type: 'text', text }] },
})
const session = { id: 'test', header: { cwd: '/work' } }
function settings(t) {
  const directory = mkdtempSync(join(tmpdir(), 'lazy-capture-'))
  t.after(() => rmSync(directory, { recursive: true, force: true }))
  return {
    directory,
    bindings: { '/work': 'PDM' },
    base: 'http://127.0.0.1:7380',
  }
}
test('only direct user and visible assistant text, selected tool identifiers', () => {
  const e = message(
    1,
    'result https://example.org/private api_key=private token=hidden',
  )
  e.data.content.push(
    { type: 'image', text: 'image' },
    { type: 'reasoning', text: 'reasoning' },
  )
  assert.equal(excerpt(e).text, 'result [link] [redacted] [redacted]')
  e.data.source.kind = 'injection'
  assert.equal(excerpt(e), null)
  assert.equal(excerpt({ type: 'system/message', data: e.data }), null)
  const tool = {
    type: 'tool/result',
    data: {
      message: {
        content: [
          {
            type: 'text',
            text: 'secret log\nSubmitted batch job 324\nother output',
          },
        ],
      },
    },
  }
  assert.equal(excerpt(tool).text, 'Submitted batch job 324')
  const long = excerpt(message(2, '字'.repeat(5000)))
  assert.equal(long.text.length, 2000)
  assert.ok(long.truncated)
})
test('offline restart, repeated event, missed acknowledgement and scope isolation', async (t) => {
  const cfg = settings(t)
  let q = openQueue({
    ...cfg,
    send: async () => {
      throw Error('offline')
    },
  })
  q.capture(session, { type: 'turn/start', data: { turn: 7 } })
  q.capture(session, message(1))
  q.capture(session, message(1))
  q.capture({ ...session, header: { cwd: '/other' } }, message(2))
  q.capture(
    { ...session, header: { cwd: '/work', origin: 'subagent' } },
    message(3),
  )
  q.capture(session, {
    type: 'workspace-root/change',
    data: { cwd: '/work', host: { id: 'gpu', cwd: '/work' } },
  })
  q.capture(session, message(4))
  await assert.rejects(q.flush())
  q.close()
  let requests = 0
  const send = async (url, opt) => {
    const { events, project } = JSON.parse(opt.body)
    assert.equal(events.length, 1)
    assert.equal(project, 'PDM')
    assert.equal(events[0].seq, 1)
    assert.equal(events[0].turn, 7)
    return Response.json({ accepted: requests++ ? 1 : 0 })
  }
  q = openQueue({ ...cfg, base: 'http://localhost:8088', send })
  await q.flush()
  q.close()
  assert.equal(requests, 0)
  q = openQueue({ ...cfg, send })
  await assert.rejects(q.flush())
  await q.flush()
  await q.flush()
  q.close()
  assert.equal(requests, 2)
  assert.throws(() => openQueue({ ...cfg, base: 'https://example.org' }))
})
test('queue never evicts unacknowledged entries to admit more', async (t) => {
  const cfg = settings(t)
  const q = openQueue({
    ...cfg,
    maxBytes: 200,
    send: async (url, opts) => {
      assert.equal(JSON.parse(opts.body).events[0].seq, 1)
      return Response.json({ accepted: 1 })
    },
  })
  q.capture(session, message(1))
  assert.throws(() => q.capture(session, message(2)), /full/)
  await q.flush()
  q.close()
})
