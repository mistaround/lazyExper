import { connection, target, serverRequest } from './connection.js'
import { createHash } from 'node:crypto'
import { mkdirSync, closeSync, openSync } from 'node:fs'
import { createRequire } from 'node:module'
import { homedir } from 'node:os'
import { isAbsolute, join } from 'node:path'

const MAX_BYTES = 16 * 1024 * 1024
const limit = 2000
const require = createRequire(import.meta.url)

function workspace(data) {
  return data.host ? data.host.id + ':' + data.host.cwd : data.cwd
}

function visible(message, archive) {
  let text = ''
  const max = archive ? 2097152 : 8192
  for (const block of message?.content ?? []) {
    if (block.type !== 'text' || typeof block.text !== 'string') continue
    if (archive && block.text.length > max - text.length)
      throw Error('Message too large')
    text += block.text.slice(0, max - text.length)
    if (!archive && text.length >= max) break
  }
  if (archive && text.length > 1048576 && Array.from(text).length > 1048576)
    throw Error('Message too large')
  if (/-----BEGIN [^-]*PRIVATE KEY-----/i.test(text))
    return '[private key omitted]'
  return text
    .toWellFormed()
    .replace(/https?:\/\/[^\s]+/gi, '[link]')
    .replace(
      /(?:bearer\s+|sk-|(?<![\w-])[\w-]*(?:password|secret|token|api[_-]?key)["']?\s*[:=]\s*["']?)[^\s,;]+/gi,
      '[redacted]',
    )
    .replace(/[a-zA-Z0-9+/=_-]{100,}/g, '[blob]')
    .trim()
}

export function excerpt(event, archive = false) {
  const { type, data } = event
  let role, text
  if (type === 'user/message' && data.source?.kind === 'user') {
    role = 'user'
    text = visible(data, archive)
  } else if (type === 'assistant/message') {
    role = 'assistant'
    text = visible(data.message, archive)
  } else if (type === 'tool/result') {
    role = 'tool'
    const ids = [
      ...visible(data.message).matchAll(
        /\b(?:job[_ -]?id|task[_ -]?id|submitted batch job)\b["']?\s*[:=]?\s*["']?([a-z0-9_.-]{1,80})\b/gi,
      ),
    ]
    if (!ids.length) return null
    text =
      (data.message.isError ? 'error ' : '') +
      ids
        .slice(0, 4)
        .map((m) => m[0])
        .join(', ')
  }
  if (!text) return null
  if (archive) {
    if (text.length > 1048576 && Array.from(text).length > 1048576)
      throw Error('Message too large')
    return { role, text, truncated: false }
  }
  return {
    role,
    text: Array.from(text).slice(0, limit).join(''),
    truncated: text.length > limit,
  }
}

// One durable outbox per OS account. A changed endpoint or workspace mapping
// must never reroute queued text to a different memory server.
export function openQueue({
  directory,
  base,
  bindings,
  credentials = () => target(base),
  send = serverRequest,
  archive = false,
  maxBytes = MAX_BYTES,
}) {
  const { url } = credentials()
  const scopes = new Map()
  for (const [path, name] of Object.entries(bindings)) {
    if (
      (!isAbsolute(path) && !/^[-a-zA-Z0-9_.]+:\//.test(path)) ||
      typeof name !== 'string' ||
      !name.trim() ||
      name.length > 128
    )
      throw Error('Invalid project mapping')
    const id = createHash('sha256')
      .update(
        JSON.stringify([
          url.origin,
          path,
          name,
          ...(archive ? ['archive'] : []),
        ]),
      )
      .digest('hex')
    scopes.set(path, { id, project: name.trim() })
  }
  if (!scopes.size) throw Error('Empty project mapping')
  const { DatabaseSync } = require('node:sqlite')
  mkdirSync(directory, { recursive: true, mode: 0o700 })
  const path = join(directory, 'outbox.sqlite')
  closeSync(openSync(path, 'a', 0o600))
  const db = new DatabaseSync(path)
  db.exec(`PRAGMA busy_timeout=50;
    CREATE TABLE IF NOT EXISTS pending(id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT,session TEXT,seq INTEGER,payload TEXT,size INTEGER,UNIQUE(scope,session,seq));
    CREATE TABLE IF NOT EXISTS counters(id INTEGER PRIMARY KEY,bytes INTEGER,dropped INTEGER);
    INSERT OR IGNORE INTO counters VALUES(1,0,0);
    CREATE TRIGGER IF NOT EXISTS queued AFTER INSERT ON pending BEGIN UPDATE counters SET bytes=bytes+new.size; END;
    CREATE TRIGGER IF NOT EXISTS acked AFTER DELETE ON pending BEGIN UPDATE counters SET bytes=bytes-old.size; END;`)
  const put = db.prepare(
    'INSERT OR IGNORE INTO pending(scope,session,seq,payload,size) VALUES(?,?,?,?,?)',
  )
  const size = db.prepare('SELECT bytes FROM counters')
  const head = db.prepare(
    'SELECT id,payload FROM pending WHERE scope=? ORDER BY id LIMIT 32',
  )
  const remove = db.prepare('DELETE FROM pending WHERE id=?')
  const sessions = new WeakMap()
  let flushing = null,
    closed = false
  function capture(session, event) {
    if (
      closed ||
      session.header.origin === 'side' ||
      session.header.origin === 'subagent' ||
      session.header.delegationDepth > 0
    )
      return
    let state = sessions.get(session)
    if (!state) {
      state = { cwd: session.header.cwd, turn: null }
      // Only reconstruct routing, never submit pre-activation messages.
      if (session.firstLiveSeq && session.snapshotEvents) {
        for (const past of session.snapshotEvents(0, session.firstLiveSeq)) {
          if (past.type === 'workspace-root/change')
            state.cwd = workspace(past.data)
          if (past.type === 'turn/start') state.turn = past.data.turn
        }
      }
      sessions.set(session, state)
    }
    if (event.type === 'workspace-root/change')
      state.cwd = workspace(event.data)
    if (event.type === 'turn/start') state.turn = event.data.turn
    const scope = scopes.get(state.cwd)
    if (!scope) return
    let entry
    try {
      entry = excerpt(event, archive)
    } catch (error) {
      db.exec('UPDATE counters SET dropped=dropped+1')
      throw error
    }
    if (!entry) return
    if (
      typeof session.id !== 'string' ||
      !session.id ||
      session.id.length > 256 ||
      !Number.isSafeInteger(event.seq) ||
      event.seq < 0 ||
      !Number.isSafeInteger(event.time) ||
      event.time < 0 ||
      event.time > 253402300799999
    )
      throw Error('Invalid event')
    const payload = JSON.stringify({
      ...entry,
      session: session.id,
      seq: event.seq,
      time: event.time,
      turn: event.data.turn ?? state.turn,
    })
    const bytes = Buffer.byteLength(payload)
    db.exec('BEGIN IMMEDIATE')
    let full
    try {
      full = size.get().bytes + bytes > maxBytes
      if (full) db.exec('UPDATE counters SET dropped=dropped+1')
      else put.run(scope.id, session.id, event.seq, payload, bytes)
      db.exec('COMMIT')
    } catch (error) {
      db.exec('ROLLBACK')
      throw error
    }
    if (full) throw Error('Outbox full')
  }
  async function pump() {
    let failure
    for (const { id, project } of scopes.values()) {
      if (closed) return
      try {
        const pending = head.all(id)
        if (!pending.length) continue
        for (const rows of archive ? pending.map((row) => [row]) : [pending]) {
          if (closed) return
          const events = rows.map((r) => JSON.parse(r.payload))
          const current = credentials()
          if (current.url.origin !== url.origin)
            throw Error('Restart DSH after changing servers')
          const res = await send(
            new URL(archive ? '/api/archive' : '/api/capture', url),
            {
              method: 'POST',
              redirect: 'error',
              signal: AbortSignal.timeout(5000),
              headers: {
                ...current.headers,
                'Content-Type': 'application/json',
                'X-LazyExper': '1',
              },
              body: JSON.stringify({ project, events }),
            },
            current.cert,
          )
          if (!res.ok) throw Error('Capture unavailable')
          const ack = await res.json()
          if (closed) return
          if (ack.accepted !== rows.length)
            throw Error('Incomplete acknowledgment')
          db.exec('BEGIN IMMEDIATE')
          try {
            for (const row of rows) remove.run(row.id)
            db.exec('COMMIT')
          } catch (error) {
            db.exec('ROLLBACK')
            throw error
          }
        }
      } catch (error) {
        // A conflict in one project must not block unrelated workspaces.
        failure ??= error
      }
    }
    if (failure) throw failure
  }
  return {
    capture,
    flush() {
      if (closed) return Promise.resolve()
      if (!flushing)
        flushing = pump().finally(() => {
          flushing = null
        })
      return flushing
    },
    close() {
      closed = true
      db.close()
    },
  }
}

export function registerCapture(ctx) {
  const config = process.env.LAZYEXPER_CAPTURE
  if (!config) return
  let queue
  try {
    queue = openQueue({
      directory: join(homedir(), '.local/share/lazyexper'),
      credentials: connection,
      bindings: JSON.parse(config),
      archive: process.env.LAZYEXPER_ARCHIVE === '1',
    })
  } catch {
    console.warn(
      '[lazyExper] Automatic capture disabled. Check LAZYEXPER_CAPTURE, login, Node 24 and disk access.',
    )
    return
  }
  let lastWarning = 0
  function warn() {
    if (Date.now() - lastWarning > 60000) {
      lastWarning = Date.now()
      console.warn(
        '[lazyExper] Check capture queue and local service with lazyexper capture. Pending events retry automatically.',
      )
    }
  }
  const flush = () => queue.flush().catch(warn)
  ctx.on('session/event', (session, event) => {
    try {
      queue.capture(session, event)
    } catch {
      warn()
    }
    if (event.type === 'turn/end') queueMicrotask(flush)
  })
  ctx.effect(() => {
    const timer = setInterval(flush, 5000)
    timer.unref()
    void flush()
    return () => {
      clearInterval(timer)
      queue.close()
    }
  })
}
