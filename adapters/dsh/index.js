import { registerCapture } from './capture.js'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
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
      content: (await readFile(locator, 'utf8')).replace(
        /^---[\s\S]*?---\s*/,
        '',
      ),
    }),
  }))
}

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

export const inject = ['webServer', 'skills']
export function apply(ctx) {
  registerSkill(ctx.skills)
  registerCapture(ctx)
  ctx.effect(() =>
    ctx.webServer.register({
      kind: 'exact',
      path: '/lazyexper/tree.json',
      async resource(request) {
        const params = new URL(request.url).searchParams
        const experiment = params.get('experiment')
        const fleet = params.get('fleet') ?? '0'
        if (
          !/^\d+$/.test(fleet) ||
          (experiment !== null && !/^local\/E[1-9]\d*$/.test(experiment))
        )
          return new Response(null, { status: 400 })
        const query = params.has('projects')
          ? { projects: '1' }
          : experiment
            ? { fleet, experiment }
            : { fleet }
        try {
          const body = await localServer(
            process.env.LAZYEXPER_SERVER || 'http://127.0.0.1:7380',
            query,
          )
          return new Response(body, {
            headers: {
              'Content-Type': 'application/json',
              'Cache-Control': 'no-store',
            },
          })
        } catch {
          return new Response(null, { status: 503 })
        }
      },
    }),
  )
}
