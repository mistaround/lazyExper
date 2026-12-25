import css from './tree.css'
import React, { useState, useEffect } from 'react'
import { Tree } from './Tree.jsx'
import { parseTree } from './model.mjs'

export function Panel({ workspace = '' }) {
  const [tree, setTree] = useState(null)
  const [selected, select] = useState('E4')
  const [weights, toggle] = useState(false)
  const [revision, refresh] = useState(0)
  const [failed, fail] = useState(false)
  const [query, search] = useState('')
  const [loading, busy] = useState(true)
  const [dirty, mark] = useState(false)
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
      .then(parseTree)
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
  }, [revision, workspace])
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
          {tree?.hosts
            ? '远端只读'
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
                  offline: '离线',
                  error: '读取失败',
                }[h.state]
              }
              {h.state === 'cached' &&
                ' ' + new Date(h.fetched * 1000).toLocaleString()}
            </span>
          ))}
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
                value={selected ?? ''}
                onChange={(e) => select(e.target.value)}
              >
                <option disabled value="">
                  选择实验
                </option>
                {[...tree.index.values()]
                  .filter(
                    (n) =>
                      n.id === selected ||
                      (n.id + ' ' + n.name)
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
      {tree && !tree.index.size ? (
        <p>{tree.notice || '暂无可用实验，请检查服务器状态或初始化项目。'}</p>
      ) : tree ? (
        <Tree
          key={revision}
          {...{ tree, selected, weights, update }}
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
