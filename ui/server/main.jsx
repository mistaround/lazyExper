import { Threads } from './Threads.jsx'
import { Settings } from './Settings.jsx'
import React, { useEffect, useState, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import { Panel } from '../tree/Panel.jsx'
import { Inbox } from './Inbox.jsx'
import styles from './server.css'

async function read(url, signal) {
  const response = await fetch(url, { signal })
  if (!response.ok) throw Error('服务不可用')
  return response.json()
}

function Studio() {
  const [inbox, setInbox] = useState(false)
  const editing = useRef(false)
  function openInbox(next) {
    if (
      next !== inbox &&
      editing.current &&
      !window.confirm('放弃未保存的研究设置？')
    )
      return false
    setInbox(next)
    return true
  }
  const [projects, catalog] = useState([])
  const [fleet, choose] = useState('0')
  const [versions, update] = useState([])
  const [connected, connect] = useState(false)
  const [stats, measure] = useState(null)
  const [query, search] = useState('')
  const [results, show] = useState(null)
  const [target, focus] = useState(null)
  const views = useRef(new Map())
  const version = versions[fleet]
  useEffect(() => {
    const events = new EventSource('/api/events')
    events.onopen = () => {
      connect(true)
      read('/lazyexper/tree.json?projects=1')
        .then((data) => catalog(data.projects))
        .catch(() => connect(false))
    }
    events.onmessage = (e) => {
      update(JSON.parse(e.data))
      read('/lazyexper/tree.json?projects=1')
        .then((data) => catalog(data.projects))
        .catch(() => connect(false))
      read('/api/storage')
        .then(measure)
        .catch(() => measure(null))
    }
    events.onerror = () => connect(false)
    return () => events.close()
  }, [])
  useEffect(() => {
    show(null)
    if (!query.trim()) return
    const abort = new AbortController()
    const timer = setTimeout(
      () =>
        read(
          '/api/search?' + new URLSearchParams({ fleet, q: query.trim() }),
          abort.signal,
        )
          .then(show)
          .catch(() => {
            if (!abort.signal.aborted) show(false)
          }),
      200,
    )
    return () => {
      clearTimeout(timer)
      abort.abort()
    }
  }, [query, fleet, version])
  if (!views.current.has(fleet)) views.current.set(fleet, { viewport: {} })
  return (
    <div className="studio">
      <style>{styles}</style>
      <nav>
        <h1>
          <span>λ</span> lazyExper
        </h1>
        <button aria-pressed={!inbox} onClick={() => openInbox(false)}>
          实验工作台
        </button>
        <button
          aria-pressed={inbox === 'threads'}
          onClick={() => openInbox('threads')}
        >
          实验脉络
        </button>
        <button
          aria-pressed={inbox === 'inbox'}
          onClick={() => openInbox('inbox')}
        >
          会话收件箱
        </button>
        <button
          aria-pressed={inbox === 'archive'}
          onClick={() => openInbox('archive')}
        >
          会话归档
        </button>
        <button
          aria-pressed={inbox === 'settings'}
          onClick={() => openInbox('settings')}
        >
          研究设置
        </button>
        <h2>研究工程</h2>
        <div className="projects">
          {projects.map((p) => (
            <button
              key={p.fleet}
              aria-pressed={!inbox && fleet === p.fleet}
              onClick={() => {
                if (!openInbox(false)) return
                focus(null)
                search('')
                choose(p.fleet)
              }}
            >
              {p.title}
            </button>
          ))}
        </div>
        {!inbox && (
          <>
            {' '}
            <h2>检索当前工程</h2>
            <input
              type="search"
              aria-label="全文检索"
              maxLength={200}
              placeholder="搜索记忆、报告、任务号"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            <div className="hits">
              {results === false
                ? '查询失败'
                : results?.length === 0
                  ? '没有匹配的记录'
                  : results?.map?.((row) => (
                      <button key={row.id} onClick={() => focus({ ...row })}>
                        <small>{row.id}</small>
                        {row.name}
                      </button>
                    ))}
            </div>
          </>
        )}
        <footer>
          <b data-live={connected}>
            {connected ? '本地服务已连接' : '正在连接本地服务…'}
          </b>
          {stats && (
            <div>
              {stats.records} 个实验 · {stats.memories} 条记忆 ·{' '}
              {(stats.bytes / 1048576).toFixed(1)} MB
            </div>
          )}
        </footer>
      </nav>
      <main>
        {inbox === 'threads' ? (
          <Threads />
        ) : inbox === 'settings' ? (
          <Settings editing={editing} projects={projects} />
        ) : (
          inbox && <Inbox key={inbox} mode={inbox} />
        )}
        {!inbox && connected && !projects.length && (
          <section className="welcome">
            <h2>记录第一个实验</h2>
            <p>让 Agent 登记基线，或在本机终端运行</p>
            <code>lazyexper create --project PDM --name Baseline</code>
            <p>提交后，这里会自动展示实验树。</p>
          </section>
        )}
        {!inbox && projects.length > 0 && (
          <Panel
            key={fleet}
            fleet={fleet}
            target={target}
            view={views.current.get(fleet)}
            signal={version}
          />
        )}
      </main>
    </div>
  )
}
createRoot(document.getElementById('root')).render(<Studio />)
