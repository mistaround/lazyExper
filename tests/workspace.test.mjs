import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { selectedWorkspace } from '../adapters/dsh/selection.mjs'
import { workspaceSnapshot } from '../adapters/dsh/legacy.js'
import { parseTree } from '../ui/tree/model.mjs'

test('only follow a unique main session and its root workspace', () => {
  const a = { id: 'a', retainedBy: {} },
    b = { id: 'b', retainedBy: { mainView: 1 } }
  const sessions = { byId: { a, b } }
  const workspaces = {
    items: [
      { workspaceId: 'one', sessionIds: ['a'] },
      { workspaceId: 'two', sessionIds: ['b'] },
    ],
  }
  assert.equal(selectedWorkspace(sessions, workspaces), 'two')
  b.origin = 'subagent'
  b.parentId = 'a'
  assert.equal(selectedWorkspace(sessions, workspaces), 'one')
  a.retainedBy.mainView = 1
  assert.equal(selectedWorkspace(sessions, workspaces), '')
  a.retainedBy.mainView = 0
  b.parentId = 'b'
  assert.equal(selectedWorkspace(sessions, workspaces), '')
})

test('active DSH mirror chooses only a matching fleet, no fallback for ambiguous or local paths', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'lazyexper-bind-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const files = []
  for (const key of ['one', 'two']) {
    const file = join(dir, key + '.json')
    await writeFile(
      file,
      JSON.stringify({ hosts: { gpu: { repo: '/repo/' + key } } }),
    )
    files.push(file)
  }
  const services = {
    workspaceRegistry: { get: (id) => ({ path: '/local/' + id }) },
    dshRemote: {
      apiVersion: 1,
      listRemoteProjects: async () =>
        ['one', 'two'].map((id) => ({
          dir: '/local/' + id,
          alias: 'gpu',
          remotePath: '/repo/' + id,
        })),
    },
  }
  const ctx = { get: (key) => services[key] }
  const calls = []
  const load = async (file) => {
    calls.push(file)
    return JSON.stringify({
      ok: true,
      schema_version: 1,
      data: { hosts: { gpu: {} }, nodes: [], relations: [] },
    })
  }
  const read = async (id, paths = files) =>
    parseTree(JSON.parse(await workspaceSnapshot(ctx, id, paths, load)))
  assert.equal((await read('one')).activeHost, 'gpu')
  assert.equal((await read('two')).activeHost, 'gpu')
  for (const key of ['', 'local', 'one/child', '../two'])
    assert.ok((await read(key)).notice)
  assert.ok((await read('one', [files[0], files[0]])).notice)
  services.dshRemote.apiVersion = 2
  assert.ok((await read('one')).notice)
  delete services.dshRemote
  assert.ok((await read('two')).notice)
  assert.deepEqual(calls, files)
})
