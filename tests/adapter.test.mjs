import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, copyFile, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { parseTree } from '../ui/tree/model.mjs'

test('DSH resource reads its own file on each request and releases registration', async (t) => {
  delete process.env.LAZYEXPER_FLEET
  delete process.env.LAZYEXPER_WORKSPACES
  const dir = await mkdtemp(join(tmpdir(), 'lazyexper-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const script = join(dir, 'index.mjs')
  const data = join(dir, 'tree.json')
  await copyFile(new URL('../adapters/dsh/index.js', import.meta.url), script)
  const { apply } = await import(pathToFileURL(script))
  let route, dispose
  apply({
    effect(register) {
      dispose = register()
    },
    webServer: {
      register(value) {
        route = value
        return () => {
          route = undefined
        }
      },
    },
  })
  assert.equal(route.path, '/lazyexper/tree.json')
  assert.equal((await route.resource()).status, 404)
  await copyFile(new URL('../examples/tree.json', import.meta.url), data)
  const response = await (await route.resource()).json()
  assert.equal(parseTree(response).index.size, 4)
  response.data.nodes[1].name = 'changed'
  await writeFile(data, JSON.stringify(response))
  assert.equal(
    parseTree(await (await route.resource()).json()).index.get('E2').name,
    'changed',
  )
  dispose()
  assert.equal(route, undefined)
})
