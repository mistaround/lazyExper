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
    const { url, key } = JSON.parse(readFileSync(path, 'utf8'))
    return target(url, key)
  } catch (error) {
    if (error.code !== 'ENOENT') throw error
    return target('http://127.0.0.1:7380')
  }
}
