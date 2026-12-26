import { Proposal } from './Proposal.jsx'
import React, { useState, useEffect } from 'react'
import { kinds } from './Research.jsx'
import styles from './threads.css'

function label(group) {
  if (group.id === 'pending') return '待核实'
  if (group.id.startsWith('job:')) return '任务 ' + group.id.slice(4)
  return group.id + ' · ' + (group.name || '未登记实验')
}

async function load(params, signal) {
  const res = await fetch('/api/threads?' + new URLSearchParams(params), {
    signal,
  })
  if (!res.ok) throw Error()
  return res.json()
}

export function Threads() {
  const [names, list] = useState([])
  const [project, select] = useState('')
  const [thread, open] = useState('')
  const [pages, page] = useState([])
  const before = pages.at(-1)
  const [data, render] = useState(null)
  const [error, fail] = useState(false)
  const [tick, refresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function update() {
      try {
        const { projects } = await load({}, signal)
        if (signal.aborted) return
        list(projects)
        if (!projects.length) {
          render({ groups: [], entries: [] })
          fail(false)
          return
        }
        if (!project || !projects.includes(project)) {
          select(projects[0])
          return
        }
        const result = await load(
          {
            project,
            ...(thread ? { thread } : {}),
            ...(before ? { before } : {}),
          },
          signal,
        )
        if (signal.aborted) return
        if (
          result.groups.length &&
          !result.groups.some((g) => g.id === thread)
        ) {
          open(result.groups[0].id)
          page([])
          return
        }
        render(result)
        fail(false)
      } catch {
        if (!signal.aborted) fail(true)
      }
    }
    update()
    const timer = setInterval(update, 30000)
    return () => {
      controller.abort()
      clearInterval(timer)
    }
  }, [project, thread, before, tick])
  const current = data?.groups.find((g) => g.id === thread)
  function switchTo(id) {
    open(id)
    page([])
    render(null)
  }
  return (
    <section className="threads">
      <style>{styles}</style>
      <header>
        <div>
          <h2>实验脉络</h2>
          <p>按原始消息时间回溯各次会话中的研究草稿</p>
        </div>
        <div>
          {names.length > 0 && (
            <select
              value={project}
              aria-label="选择工程"
              onChange={(e) => {
                select(e.target.value)
                switchTo('')
              }}
            >
              {names.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          )}{' '}
          <button onClick={() => refresh(tick + 1)}>刷新</button>
        </div>
      </header>
      {error && <p role="alert">读取失败，请刷新重试。</p>}
      {!data && !error && <p>正在整理会话…</p>}
      {data && !data.groups.length && (
        <div className="blank">
          <h3>还没有研究草稿</h3>
          <p>
            开启会话归档后，在研究设置中添加工程和模型。新草稿会按实验编号或任务号归组。
          </p>
        </div>
      )}
      {current && (
        <div className="columns">
          <aside>
            {data.groups.map((g) => (
              <button
                key={g.id}
                aria-pressed={thread === g.id}
                onClick={() => switchTo(g.id)}
              >
                <b>{label(g)}</b>
                <small>
                  {g.sessions} 次会话 · {g.count} 条草稿
                </small>
              </button>
            ))}
          </aside>
          <section className="stream">
            <h3>{label(current)}</h3>
            <p>
              {thread === 'pending'
                ? '编号缺失或矛盾的草稿保留在这里，不写入实验。'
                : '自动关联 · 供核实，保留人工结论'}
            </p>
            {data.entries.map((d) => (
              <article key={d.id} data-kind={d.kind}>
                <div>
                  <strong>{kinds[d.kind]}</strong>
                  <time>{new Date(d.time).toLocaleString()}</time>
                </div>
                <h4>{d.summary}</h4>
                <small>
                  会话 {d.session}
                  {d.matched_job && ' · 任务 ' + d.matched_job}
                </small>
                <Proposal draft={d} />
                {d.reason && <p className="warning">{d.reason}</p>}
                {(d.derived_from || d.motivated_by) && (
                  <p>
                    {[
                      d.derived_from && '派生自 ' + d.derived_from,
                      d.motivated_by && '动机来自 ' + d.motivated_by,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                )}
                <details>
                  <summary>原文证据 · {d.evidence.length}</summary>
                  {d.evidence.map((q, i) => (
                    <blockquote key={i}>
                      {q.quote}{' '}
                      <a
                        target="_blank"
                        rel="noreferrer"
                        href={'/api/archive/' + q.id}
                      >
                        消息 #{q.id}
                      </a>
                    </blockquote>
                  ))}
                </details>
              </article>
            ))}
            {pages.length > 0 && (
              <button onClick={() => page(pages.slice(0, -1))}>上一页</button>
            )}{' '}
            {data.before && (
              <button onClick={() => page([...pages, data.before])}>
                更早记录
              </button>
            )}
          </section>
        </div>
      )}
    </section>
  )
}
