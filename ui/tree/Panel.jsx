import css from './tree.css'
import React, { useState, useEffect } from 'react'
import { Tree } from './Tree.jsx'
import { parseTree } from './model.mjs'

export function Panel({ workspace = '', demo = false }) {
  const [snapshot, setTree] = useState(null)
  const [selected, select] = useState(demo ? 'E4' : null)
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
    const queryString = workspace
      ? '?workspace=' + encodeURIComponent(workspace)
      : ''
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
  }, [revision, workspace, auto, demo])
  return (
    <section className="lx" aria-label="Experiments">
      <style>{css}</style>
      <header>
        <b>
          lazyExper ·{' '}
          {tree?.hosts ? tree.project_id : tree ? '模拟实验室' : 'Experiments'}
        </b>
        <small>
          {tree?.index.size ?? 0} 个实验 ·{' '}
          {!demo
            ? '只读 · 30 秒刷新'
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
          {loading ? '读取中…' : failed ? '重试' : '刷新'}
        </button>
      </header>
      {tree?.hosts && (
        <div className="lx-fleet">
          {tree.activeHost && <b>dsh-remote · {tree.activeHost}</b>}
          {Object.entries(tree.hosts).map(([host, h]) => (
            <span key={host} data-state={h.state}>
              {host} ·{' '}
              {
                {
                  online: '在线',
                  uncached: '在线 · 缓存不可写',
                  cached: '离线缓存',
                  uninitialized: '待初始化',
                  offline: '离线',
                  error: '读取失败',
                }[h.state]
              }
              {h.state === 'cached' &&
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
                placeholder="搜索服务器、实验或 ID"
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
          {...{ tree, selected: focus, weights, update, workspace, demo }}
          refreshKey={revision}
          onSelect={select}
        />
      ) : failed ? (
        <p role="alert">无法读取实验树，请检查数据源或远端配置后重试。</p>
      ) : (
        '正在加载…'
      )}
    </section>
  )
}
