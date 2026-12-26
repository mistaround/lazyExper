import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, cp, copyFile, rm, access, writeFile } from 'node:fs/promises'
import { execFileSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { parseTree } from '../ui/tree/model.mjs'

test('DSH exposes a skill and reads a real local ledger without initializing it', async (t) => {
  for (const key of ['FLEET', 'WORKSPACES', 'LOCAL', 'SERVER'])
    delete process.env['LAZYEXPER_' + key]
  const dir = await mkdtemp(join(tmpdir(), 'lazyexper-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const script = join(dir, 'index.mjs')
  await copyFile(new URL('../adapters/dsh/legacy.js', import.meta.url), script)
  await cp(
    new URL('../adapters/dsh/skills', import.meta.url),
    join(dir, 'skills'),
    { recursive: true },
  )
  await copyFile(
    new URL('../lazyexper.py', import.meta.url),
    join(dir, 'lazyexper.py'),
  )
  const { apply } = await import(pathToFileURL(script))
  let route, dispose, provider
  apply({
    get: () => undefined,
    skills: {
      registerProvider(fn) {
        provider = fn()
      },
    },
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
  assert.equal((await provider.list())[0].name, 'lazyexper')
  const skill = (await provider.list())[0]
  assert.equal(skill.invocation.modelInvocable, true)
  assert.match(skill.description, /提交训练/)
  assert.match((await provider.get()).content, /remember/)
  assert.match((await provider.get()).content, /recall/)
  assert.match((await provider.get()).content, /--tracking-url/)
  assert.ok((await provider.get()).content.includes(join(dir, 'lazyexper.py')))
  assert.equal(route.path, '/lazyexper/tree.json')
  const read = (params = '') =>
    route.resource(new Request('http://localhost' + route.path + params))
  const tree = async () => parseTree(await (await read()).json())
  assert.equal((await tree()).index.size, 0)
  process.env.LAZYEXPER_LOCAL = dir
  execFileSync('git', ['init', '-q'], { cwd: dir })
  execFileSync(
    'git',
    [
      '-c',
      'user.name=Test',
      '-c',
      'user.email=test@example.org',
      'commit',
      '-qm',
      'init',
      '--allow-empty',
    ],
    { cwd: dir },
  )
  assert.equal((await tree()).index.size, 0)
  await assert.rejects(access(join(dir, '.git/lazyexper')))
  const cli = (...args) =>
    execFileSync('python3', ['lazyexper.py', ...args], { cwd: dir })
  cli('init')
  cli('create', '--name', 'baseline')
  const node = (await tree()).index.get('E1')
  assert.equal(node.name, 'baseline')
  cli('log', 'E1', 'observation')
  const result = await (await read('?experiment=E1')).json()
  assert.equal(result.data.uuid, node.uuid)
  assert.equal(result.data.events.at(-1).text, 'observation')
  assert.equal((await read('?experiment=../other')).status, 400)
  const files = []
  for (const project of ['PDM', 'Color']) {
    const path = join(dir, project + '.json')
    await writeFile(path, JSON.stringify({ project, hosts: {} }))
    files.push(path)
  }
  process.env.LAZYEXPER_FLEET = files.join(':')
  const catalog = await (await read('?projects=1')).json()
  assert.deepEqual(catalog.projects, [
    { fleet: '0', title: 'PDM' },
    { fleet: '1', title: 'Color' },
  ])
  assert.equal((await read('?fleet=../../bad')).status, 400)
  assert.equal((await read('?fleet=2')).status, 400)
  delete process.env.LAZYEXPER_FLEET
  delete process.env.LAZYEXPER_LOCAL
  const originalFetch = globalThis.fetch
  t.after(() => {
    globalThis.fetch = originalFetch
    delete process.env.LAZYEXPER_SERVER
  })
  process.env.LAZYEXPER_SERVER = 'http://127.0.0.1:7380'
  let requested
  globalThis.fetch = async (url) => {
    requested = url
    return Response.json({ ok: true, data: {} })
  }
  assert.equal((await read('?fleet=1&experiment=gpu/E2')).status, 200)
  assert.equal(
    requested.href,
    'http://127.0.0.1:7380/lazyexper/tree.json?fleet=1&experiment=gpu%2FE2',
  )
  process.env.LAZYEXPER_SERVER = 'http://other.invalid'
  assert.equal((await read()).status, 502)
  dispose()
  assert.equal(route, undefined)
})
