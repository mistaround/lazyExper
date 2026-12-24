import { readFile } from 'node:fs/promises'

import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

const exec = promisify(execFile)
let pending
async function snapshot() {
  if (!process.env.LAZYEXPER_FLEET)
    return readFile(new URL('./tree.json', import.meta.url))
  // Never accept a hostname, file path or command from HTTP input.
  if (!pending) {
    const script = fileURLToPath(new URL('./fleet.py', import.meta.url))
    pending = exec('python3', ['-I', script, 'tree'], {
      timeout: 60000,
      maxBuffer: 16 * 1024 * 1024,
    })
      .then(({ stdout }) => stdout)
      .finally(() => {
        pending = undefined
      })
  }
  return pending
}

export const inject = ['webServer']

export function apply(ctx) {
  ctx.effect(() =>
    ctx.webServer.register({
      kind: 'exact',
      path: '/lazyexper/tree.json',
      async resource() {
        try {
          const body = await snapshot()
          return new Response(body, {
            headers: {
              'Content-Type': 'application/json',
              'Cache-Control': 'no-store',
            },
          })
        } catch {
          return new Response(null, {
            status: process.env.LAZYEXPER_FLEET ? 502 : 404,
          })
        }
      },
    }),
  )
}
