import css from './tree.css'
import React, { useState, useEffect } from 'react'
import { Tree } from './Tree.jsx'
import { parseTree } from './model.mjs'

export function Panel({
  signal = 0,
  target,
  workspace = '',
  fleet = '0',
  demo = false,
  view,
  Navigation,
  projects,
}) {
  const [snapshot, setTree] = useState(null)
  const [selected, select] = useState(demo ? 'E4' : view?.selected)
  useEffect(() => {
    if (view) view.selected = selected
  }, [view, selected])
  useEffect(() => {
    if (target) {
      include(true)
      select(target.id)
      search('')
    }
  }, [target])
  const [weights, toggle] = useState(false)
  const [revision, refresh] = useState(0)
  const [failed, fail] = useState(false)
  const [query, search] = useState('')
  const [loading, busy] = useState(true)
  const [auto, poll] = useState(0)
  const [includeArchived, include] = useState(false)
  useEffect(() => {
    if (demo) return
    const timer = setInterval(() => {
      if (!document.hidden && !loading) poll((n) => n + 1)
    }, 30000)
    return () => clearInterval(timer)
  }, [demo, loading])
  const [dirty, mark] = useState(false)
  const tree = React.useMemo(() => {
    if (!snapshot || includeArchived || demo) return snapshot
    const ids = new Set()
    for (const row of snapshot.index.values()) {
      if (row.archived) continue
      let id = row.id
      while (id && !ids.has(id)) {
        ids.add(id)
        id = snapshot.index.get(id).parent_id
      }
    }
    return {
      ...snapshot,
      index: new Map([...snapshot.index].filter(([id]) => ids.has(id))),
    }
  }, [snapshot, includeArchived, demo])
  const focus = tree?.index.has(selected)
    ? selected
    : tree?.index.keys().next().value
  function update(nodes, id) {
    const index = new Map(tree.index)
    for (const n of nodes) index.set(n.id, n)
    setTree({ ...tree, index })
    mark(true)
    select(id)
  }
  useEffect(() => {
    const controller = new AbortController()
    fail(false)
    busy(true)
    const queryString = demo
      ? ''
      : '?' + new URLSearchParams({ workspace, fleet })
    fetch('/lazyexper/tree.json' + queryString, {
      cache: 'no-store',
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) throw Error('加载失败')
        return response.json()
      })
      .then((data) => {
        if (!demo && !data.data?.hosts) throw Error('Expected live ledger')
        return parseTree(data)
      })
      .then((data) => {
        if (controller.signal.aborted) return
        const preferred =
          data.activeHost &&
          [...data.index.values()].find((n) => n.host === data.activeHost)
        select((id) =>
          data.index.has(id)
            ? id
            : (preferred?.id ?? data.index.keys().next().value),
        )
        setTree(data)
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          fail(true)
          setTree(null)
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) busy(false)
      })
    return () => controller.abort()
  }, [revision, workspace, fleet, auto, demo, signal])
  return (
    <section className={demo ? 'lx' : 'lx lx-live'} aria-label="Experiments">
      <style>{css}</style>
      {Navigation && <Navigation projects={projects} />}
      <header>
        <b>
          {!demo && (
            <svg
              width="26"
              height="26"
              viewBox="0 0 26 26"
              fill="none"
              stroke="white"
              strokeWidth="1.6"
            >
              <rect
                width="26"
                height="26"
                rx="7"
                fill="#09786f"
                stroke="none"
              />
              <path d="M13 8v5H7v4m6-4h6v4" />
              <circle cx="13" cy="7" r="2" />
              <circle cx="7" cy="18" r="2" />
              <circle cx="19" cy="18" r="2" />
            </svg>
          )}
          {demo ? 'lazyExper · ' : '实验树 / '}
          {tree?.hosts ? tree.project_id : tree ? '模拟实验室' : 'Experiments'}
        </b>
        <small>
          {tree?.index.size ?? 0} 个实验 ·{' '}
          {!demo
            ? '每 30 秒刷新'
            : dirty
              ? '临时修改，重开即清空'
              : '页面操作仅供模拟'}
        </small>
        <label>
          <input
            type="checkbox"
            checked={weights}
            onChange={(e) => toggle(e.target.checked)}
          />{' '}
          权重来源
        </label>
        <button
          disabled={loading}
          onClick={() => {
            if (dirty && !window.confirm('清空页面模拟并重新加载？')) return
            mark(false)
            refresh((n) => n + 1)
          }}
        >
          {!demo && (
            <svg
              width="15"
              height="15"
              viewBox="0 0 20 20"
              stroke="currentColor"
              strokeWidth="1.7"
              fill="none"
            >
              <path d="M17 9a7 7 0 1 0-1 5M17 3v6h-6" />
            </svg>
          )}
          {loading ? '读取中…' : failed ? '重试' : '刷新'}
        </button>
      </header>
      {tree?.hosts && (
        <div className="lx-fleet">
          {tree.activeHost && <b>dsh-remote · {tree.activeHost}</b>}
          {Object.entries(tree.hosts).map(([host, h]) => (
            <span key={host} data-state={h.state}>
              {host === 'local' ? '本地记忆' : host} ·{' '}
              {
                {
                  online: '在线',
                  syncing: '同步中',
                  mismatch: '来源已变化',
                  saved:
                    {
                      error: '同步出错',
                      mismatch: '来源已变化',
                      offline: '离线',
                      uninitialized: '未初始化',
                      syncing: '同步中',
                    }[h.sync] + ' · 本地副本',
                  uncached: '在线 · 缓存不可写',
                  cached: '离线缓存',
                  uninitialized: '待初始化',
                  offline: '离线',
                  error: '读取失败',
                }[h.state]
              }
              {['cached', 'saved'].includes(h.state) &&
                ' ' + new Date(h.fetched * 1000).toLocaleString()}
            </span>
          ))}
          <label>
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => include(e.target.checked)}
            />{' '}
            包括归档
          </label>
          {tree.index.size > 0 && (
            <>
              <input
                type="search"
                placeholder="搜索实验或 ID"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
              <select
                aria-label="定位实验"
                value={query ? '' : (focus ?? '')}
                onChange={(e) => {
                  select(e.target.value)
                  search('')
                }}
              >
                <option disabled value="">
                  选择实验
                </option>
                {[...tree.index.values()]
                  .filter((n) =>
                    (
                      n.id +
                      ' ' +
                      n.name +
                      ' ' +
                      (n.tags || []).join(' ') +
                      ' ' +
                      (n.change || '')
                    )
                      .toLowerCase()
                      .includes(query.toLowerCase()),
                  )
                  .slice(0, 200)
                  .map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.id} · {n.name}
                    </option>
                  ))}
              </select>
            </>
          )}
        </div>
      )}
      {tree?.hosts &&
        Object.values(tree.hosts).some((h) => h.state === 'uninitialized') && (
          <p>
            请让 Agent 在待初始化的远端 Git 工程执行 lazyExper
            init，再登记基线。
          </p>
        )}
      {tree && !tree.index.size ? (
        <p>
          {tree.notice ||
            (snapshot.index.size
              ? '所有实验都已归档。'
              : '暂无可用实验。请检查连接，或让 Agent 用 create 登记基线。')}
        </p>
      ) : tree ? (
        <Tree
          key={revision}
          {...{
            tree,
            selected: focus,
            weights,
            update,
            workspace,
            fleet,
            demo,
          }}
          viewport={view?.viewport}
          refreshKey={revision}
          onSelect={select}
        />
      ) : failed ? (
        <p role="alert">无法读取实验树，请检查本地服务后重试。</p>
      ) : (
        '正在加载…'
      )}
    </section>
  )
}
