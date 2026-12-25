import { readFile } from 'node:fs/promises'
import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { delimiter, isAbsolute } from 'node:path'

const exec = promisify(execFile)
const pending = new Map()
async function snapshot(config) {
  if (!config) return readFile(new URL('./tree.json', import.meta.url))
  if (!pending.has(config)) {
    const script = fileURLToPath(new URL('./fleet.py', import.meta.url))
    pending.set(
      config,
      exec('python3', ['-I', script, '--config', config, 'tree'], {
        timeout: 60000,
        maxBuffer: 16 * 1024 * 1024,
      })
        .then(({ stdout }) => stdout)
        .finally(() => pending.delete(config)),
    )
  }
  return pending.get(config)
}

function empty(notice) {
  return JSON.stringify({
    schema_version: 1,
    ok: true,
    error: null,
    data: {
      project_id: '工作区未绑定',
      nodes: [],
      relations: [],
      hosts: {},
      notice,
    },
  })
}

// Only a trusted local fleet file can supply SSH targets and executable paths.
// The browser supplies an opaque DSH ID. The last active machine is not a binding.
export async function workspaceSnapshot(ctx, id, files, load = snapshot) {
  const remote = ctx.get('dshRemote')
  if (
    remote?.apiVersion !== 1 ||
    typeof remote.listRemoteProjects !== 'function'
  )
    return empty('需要 dsh-remote API v1。独立模式请仅设置 LAZYEXPER_FLEET。')
  const workspace = id && ctx.get('workspaceRegistry')?.get(id)
  if (!workspace?.path) return empty('请先打开一个 dsh-remote 工作区会话。')
  const projects = await remote.listRemoteProjects()
  const matches = projects.filter((p) => p.dir === workspace.path)
  if (matches.length !== 1 || !matches[0].alias || !matches[0].remotePath)
    return empty('当前工作区缺少唯一的 SSH 别名或远端目录。')
  const { alias, remotePath } = matches[0]
  const candidates = []
  for (const file of files) {
    if (!isAbsolute(file)) throw Error('Expected absolute fleet path')
    const settings = JSON.parse(await readFile(file, 'utf8'))
    if (
      Object.hasOwn(settings.hosts, alias) &&
      settings.hosts[alias].repo === remotePath
    )
      candidates.push(file)
  }
  if (candidates.length !== 1)
    return empty('SSH 别名和远端目录未匹配到唯一的项目配置。')
  const response = JSON.parse(await load(candidates[0]))
  response.data.activeHost = alias
  return JSON.stringify(response)
}

export const inject = ['webServer']

export function apply(ctx) {
  ctx.effect(() =>
    ctx.webServer.register({
      kind: 'exact',
      path: '/lazyexper/tree.json',
      async resource(request) {
        const files = process.env.LAZYEXPER_WORKSPACES
        try {
          const body = files
            ? await workspaceSnapshot(
                ctx,
                new URL(request.url).searchParams.get('workspace'),
                files.split(delimiter),
              )
            : await snapshot(process.env.LAZYEXPER_FLEET)
          return new Response(body, {
            headers: {
              'Content-Type': 'application/json',
              'Cache-Control': 'no-store',
            },
          })
        } catch {
          return new Response(null, {
            status: files || process.env.LAZYEXPER_FLEET ? 502 : 404,
          })
        }
      },
    }),
  )
}
