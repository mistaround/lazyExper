import { readFileSync, statSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'

export function target(base, key) {
  const url = new URL(base)
  if (
    (url.protocol !== 'https:' &&
      !(
        url.protocol === 'http:' &&
        ['127.0.0.1', 'localhost'].includes(url.hostname)
      )) ||
    url.username ||
    url.password ||
    url.pathname !== '/' ||
    url.search ||
    url.hash ||
    /[\s\\?#@]/.test(base) ||
    (url.protocol === 'https:' && !key) ||
    (key != null && !/^[a-zA-Z0-9_-]{32,128}$/.test(key))
  )
    throw Error('Invalid lazyExper endpoint or credentials')
  return { url, headers: key ? { Authorization: 'Bearer ' + key } : {} }
}

export function connection() {
  if (process.env.LAZYEXPER_SERVER)
    return target(process.env.LAZYEXPER_SERVER, process.env.LAZYEXPER_TOKEN)
  const path = join(homedir(), '.config/lazyexper/connection.json')
  try {
    if (statSync(path).mode & 0o077)
      throw Error('Check permissions on connection.json')
    const { url, key, cert } = JSON.parse(readFileSync(path, 'utf8'))
    return { ...target(url, key), cert }
  } catch (error) {
    if (error.code !== 'ENOENT') throw error
    return target('http://127.0.0.1:7380')
  }
}

// Trust the paired certificate for this request only. Never replace the
// process-wide CA store used by DSH or follow a redirect carrying the key.
export async function serverRequest(url, options, cert) {
  if (!cert) return fetch(url, options)
  if (url.protocol !== 'https:') throw Error('LAN pairing requires HTTPS')
  const { request } = await import('node:https')
  return new Promise((resolve, reject) => {
    const req = request(
      url,
      {
        method: options.method,
        headers: options.headers,
        signal: options.signal,
        ca: cert,
        rejectUnauthorized: true,
        agent: false,
      },
      (res) => {
        const chunks = []
        res.on('error', reject)
        res.on('data', (chunk) => chunks.push(chunk))
        res.on('end', () => {
          if (res.statusCode >= 300 && res.statusCode < 400)
            return reject(Error('Unexpected redirect'))
          resolve(
            new Response(Buffer.concat(chunks), { status: res.statusCode }),
          )
        })
      },
    )
    req.on('error', reject)
    req.end(options.body)
  })
}
