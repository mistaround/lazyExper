import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { basename, delimiter, isAbsolute } from 'node:path'

const exec = promisify(execFile)
const pending = new Map()
async function snapshot(config, experiment) {
  const key = JSON.stringify([config, experiment])
  if (!pending.has(key)) {
    const script = fileURLToPath(new URL('./fleet.py', import.meta.url))
    const args = experiment ? ['detail', experiment] : ['tree']
    pending.set(
      key,
      exec('python3', ['-I', script, '--config', config, ...args], {
        timeout: 60000,
        maxBuffer: 16 * 1024 * 1024,
      })
        .then(({ stdout }) => stdout)
        .finally(() => pending.delete(key)),
    )
  }
  return pending.get(key)
}

const cli = fileURLToPath(new URL('./lazyexper.py', import.meta.url))
async function localSnapshot(ctx, id, experiment) {
  const root =
    process.env.LAZYEXPER_LOCAL ||
    (id && ctx.get('workspaceRegistry')?.get(id)?.path)
  if (!root || !isAbsolute(root))
    return empty('打开 Git 工作区，或设置 LAZYEXPER_FLEET 连接远端。')
  if (!process.env.LAZYEXPER_LOCAL) {
    const remote = ctx.get('dshRemote')
    if (
      remote?.listRemoteProjects &&
      (await remote.listRemoteProjects()).some((p) => p.dir === root)
    )
      return empty(
        '远端工作区，请设置 LAZYEXPER_WORKSPACES。不要在本地镜像初始化。',
      )
  }
  const args = experiment ? ['detail', experiment] : ['summary']
  let result
  try {
    result = JSON.parse(
      (
        await exec('python3', ['-I', cli, ...args], {
          cwd: root,
          timeout: 15000,
          maxBuffer: 16 * 1024 * 1024,
        })
      ).stdout,
    )
  } catch (err) {
    if (!experiment && err.stdout?.includes('not a git repository'))
      return empty('请先打开 Git 工程。')
    throw err
  }
  if (experiment) return JSON.stringify(result)
  const data = result.data
  if (data.initialized === false)
    return empty(
      '尚未初始化。请让 Agent 在当前 Git 工程执行 lazyExper init 并登记基线。',
    )
  data.project_id = basename(root)
  data.hosts = { local: { state: 'online' } }
  data.relations = data.nodes
    .filter((n) => n.weights)
    .map((n) => ({ type: 'weights', source_id: n.weights, target_id: n.id }))
  return JSON.stringify(result)
}

export function registerSkill(skills) {
  const locator = new URL('./skills/lazyexper/SKILL.md', import.meta.url)
  const base = {
    name: 'lazyexper',
    provider: 'lazyexper',
    source: 'bundled',
    description:
      '回溯研究记忆、起实验、提交训练、消融、续训、检查进度或分析结果时主动使用。启动前登记，提交后记录任务 ID、监控网址、阶段进展、产物和结论。',
    invocation: { modelInvocable: true, userInvocable: true },
    resourceBase: {
      kind: 'directory',
      path: fileURLToPath(new URL('./', locator)),
    },
  }
  skills.registerProvider(() => ({
    name: 'lazyexper',
    list: async () => [{ ...base, rank: 600, locator }],
    get: async () => ({
      ...base,
      content:
        (await readFile(locator, 'utf8')).replace(/^---[\s\S]*?---\s*/, '') +
        '\n仅供本机工程使用的已安装脚本路径为 ' +
        JSON.stringify(cli),
    }),
  }))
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

// Opt-in WSL service. Browser input never chooses the URL or a filesystem path.
async function localServer(base, params) {
  const url = new URL('/lazyexper/tree.json', base)
  if (
    url.protocol !== 'http:' ||
    !['127.0.0.1', 'localhost'].includes(url.hostname) ||
    url.username ||
    url.password
  )
    throw Error('Expected loopback server')
  url.search = new URLSearchParams(params)
  const response = await fetch(url, {
    redirect: 'error',
    signal: AbortSignal.timeout(5000),
  })
  if (!response.ok) throw Error('Server unavailable')
  return response.text()
}

async function serverSnapshot(base, fleet, experiment, file) {
  if (file) {
    const digest = createHash('sha256')
      .update(await readFile(file))
      .digest('hex')
    const { projects } = JSON.parse(await localServer(base, { projects: '1' }))
    const matches = projects.filter((p) => p.binding === digest)
    if (matches.length !== 1)
      return empty('本地服务没有匹配的工程配置，请检查配置并重启服务。')
    fleet = matches[0].fleet
  }
  return localServer(base, experiment ? { fleet, experiment } : { fleet })
}

export const inject = ['webServer', 'skills']

export function apply(ctx) {
  registerSkill(ctx.skills)
  ctx.effect(() =>
    ctx.webServer.register({
      kind: 'exact',
      path: '/lazyexper/tree.json',
      async resource(request) {
        const files = process.env.LAZYEXPER_WORKSPACES
        try {
          const params = new URL(request.url).searchParams
          const workspace = params.get('workspace')
          const experiment = params.get('experiment')
          const server = process.env.LAZYEXPER_SERVER
          const config = server ? undefined : process.env.LAZYEXPER_FLEET
          const fleets = config?.split(delimiter) ?? []
          if (params.has('projects')) {
            let projects = null
            if (server && !files) {
              projects = JSON.parse(
                await localServer(server, { projects: '1' }),
              ).projects
            } else if (!files && config) {
              projects = await Promise.all(
                fleets.map(async (file, i) => {
                  if (!isAbsolute(file))
                    throw Error('Expected absolute fleet path')
                  const settings = JSON.parse(await readFile(file, 'utf8'))
                  return {
                    fleet: String(i),
                    title: settings.project || basename(file),
                  }
                }),
              )
            } else if (!server && !files && process.env.LAZYEXPER_LOCAL) {
              projects = [{ title: basename(process.env.LAZYEXPER_LOCAL) }]
            }
            return Response.json(
              { projects },
              { headers: { 'Cache-Control': 'no-store' } },
            )
          }
          const fleet = params.get('fleet') ?? '0'
          if (
            !/^([0-9]|[1-9][0-9]+)$/.test(fleet) ||
            (config && !files && !fleets[fleet])
          )
            return new Response(null, { status: 400 })
          const pattern =
            files || config || server
              ? /^[a-zA-Z0-9][a-zA-Z0-9_.-]*\/E[1-9]\d*$/
              : /^E[1-9]\d*$/
          if (experiment !== null && !pattern.test(experiment))
            return new Response(null, { status: 400 })
          const body = files
            ? await workspaceSnapshot(
                ctx,
                workspace,
                files.split(delimiter),
                (file) =>
                  server
                    ? serverSnapshot(server, fleet, experiment, file)
                    : snapshot(file, experiment),
              )
            : server
              ? await serverSnapshot(server, fleet, experiment)
              : config
                ? await snapshot(fleets[fleet], experiment)
                : await localSnapshot(ctx, workspace, experiment)
          return new Response(body, {
            headers: {
              'Content-Type': 'application/json',
              'Cache-Control': 'no-store',
            },
          })
        } catch {
          return new Response(null, {
            status: 502,
          })
        }
      },
    }),
  )
}
