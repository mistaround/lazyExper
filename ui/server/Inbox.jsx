import { Research } from './Research.jsx'
import React, { useEffect, useState } from 'react'

const roles = { user: '用户', assistant: 'Agent', tool: '工具' }
function ArchivedText({ row }) {
  const [full, setFull] = useState(null)
  const [busy, setBusy] = useState(false)
  const [failed, fail] = useState(false)
  async function expand() {
    if (full !== null) {
      setFull(null)
      return
    }
    fail(false)
    setBusy(true)
    try {
      const res = await fetch('/api/archive/' + row.id)
      if (!res.ok) throw Error()
      setFull((await res.json()).text)
    } catch {
      fail(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <p>{full ?? row.text}</p>
      {Array.from(row.text).length === 240 && (
        <button disabled={busy} onClick={expand}>
          {busy
            ? '正在读取…'
            : full !== null
              ? '收起全文'
              : failed
                ? '重新读取'
                : '查看全文'}
        </button>
      )}
    </>
  )
}
export function Inbox({ mode }) {
  const archive = mode === 'archive'
  const [data, setData] = useState(null)
  const [failed, fail] = useState(false)
  const [filter, scope] = useState(null)
  const [pages, page] = useState([])
  const before = pages.at(-1)
  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams(filter || {})
    if (before) query.set('before', before)
    async function load() {
      try {
        const res = await fetch('/api/' + mode + '?' + query, {
          signal: controller.signal,
        })
        if (!res.ok) throw Error()
        const result = await res.json()
        if (!controller.signal.aborted) {
          setData(result)
          fail(false)
        }
      } catch {
        if (!controller.signal.aborted) fail(true)
      }
    }
    setData(null)
    load()
    const timer = setInterval(load, 5000)
    return () => {
      clearInterval(timer)
      controller.abort()
    }
  }, [filter, before, mode])
  return (
    <section className="inbox">
      <header>
        <div>
          <h2>{archive ? '会话归档' : '会话收件箱'}</h2>
          <p>
            {archive
              ? '长期保存 · 按接收时间倒序 · 点击会话编号查看研究草稿'
              : '最近 7 天 · 按接收时间倒序 · 片段尚未提炼为长期记忆'}
          </p>
        </div>
        {data && (
          <span>
            {(data.bytes / 1048576).toFixed(2)} MiB{' '}
            {archive
              ? data.limit
                ? ' / ' + data.limit / 1048576 + ' MiB'
                : ' · 无配额上限'
              : ' / 32 MiB'}
          </span>
        )}
      </header>
      {archive && data && !data.enabled && (
        <p>当前仅可读。服务启动时加 --archive 可允许写入。</p>
      )}
      {filter && (
        <button
          onClick={() => {
            page([])
            scope(null)
          }}
        >
          ← 全部会话
        </button>
      )}
      {archive && filter && (
        <Research key={JSON.stringify(filter)} filter={filter} />
      )}
      {failed && <p role="alert">暂时无法读取会话，正在重试。</p>}
      {data?.evicted > 0 && <p>因容量限制已清理 {data.evicted} 条最早片段。</p>}
      {data && !data.events.length && (
        <div className="empty">
          <h3>暂无会话片段</h3>
          <p>
            在启动 DSH 前用 LAZYEXPER_CAPTURE 绑定工作目录与工程，
            {archive && '并设置 LAZYEXPER_ARCHIVE=1，'}
            发送一轮消息后在这里查看。
          </p>
          <p>
            在本机运行 <code>lazyexper capture</code> 检查待投递数量。
          </p>
        </div>
      )}
      {data?.events.map((row) => (
        <article key={row.id}>
          <div>
            <strong data-role={row.role}>{roles[row.role]}</strong>
            <b>{row.project}</b>
            <time>{new Date(row.time).toLocaleString()}</time>
          </div>
          {archive ? (
            <ArchivedText row={row} />
          ) : (
            <p>
              {row.text}
              {Boolean(row.truncated) && <small> … 已截断</small>}
            </p>
          )}
          <button
            title="只看这个会话"
            onClick={() => {
              scope({ project: row.project, session: row.session })
              page([])
            }}
          >
            会话 {row.session}
          </button>{' '}
          · 第 {row.turn ?? '—'} 轮 · #{row.seq}
        </article>
      ))}
      <div className="pager">
        {pages.length > 0 && (
          <button onClick={() => page(pages.slice(0, -1))}>上一页</button>
        )}
        {data?.before && (
          <button onClick={() => page([...pages, data.before])}>
            更早的片段 →
          </button>
        )}
      </div>
    </section>
  )
}
