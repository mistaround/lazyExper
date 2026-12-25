import React from 'react'
import { Research, status } from './Research.jsx'
import { Details, score } from './Details.jsx'
import { ancestry } from './model.mjs'

export function Tree({
  tree,
  selected,
  onSelect,
  weights,
  update,
  workspace,
  demo,
  refreshKey,
}) {
  const canvas = React.useRef(null)
  React.useEffect(() => {
    const active = canvas.current?.querySelector('[aria-pressed=true]')
    active?.scrollIntoView({ block: 'nearest', inline: 'center' })
  }, [selected])
  const { index, relations } = tree
  const path = ancestry(index, selected)
  const current = index.get(selected)

  const focused = index.size > 150
  const visible = focused
    ? path.slice(-40).map((id) => index.get(id))
    : [...index.values()]
  const levels = []
  for (const node of visible) {
    const depth = focused
      ? visible.indexOf(node)
      : ancestry(index, node.id).length - 1
    ;(levels[depth] ??= []).push(node)
  }
  const width = Math.max(...levels.map((row) => row.length)) * 240
  const height = levels.length * 128
  const coords = new Map()
  levels.forEach((row, level) =>
    row.forEach(({ id }, i) =>
      coords.set(id, [((i + 0.5) * width) / row.length, level * 128 + 64]),
    ),
  )

  const sources = relations.filter(
    (r) => r.type === 'weights' && r.target_id === selected,
  )
  function edge(from, to, reference = false) {
    const [x, y] = coords.get(from)
    const [a, b] = coords.get(to)
    const mid = (y + b) / 2
    return (
      <path
        key={JSON.stringify([from, to, reference])}
        d={`M${x} ${y + 39} C${x} ${mid} ${a} ${mid} ${a} ${b - 39}`}
        fill="none"
        strokeWidth="2"
        strokeDasharray={reference ? '6 5' : undefined}
        stroke={
          reference ? '#c17220' : path.includes(to) ? '#0d9488' : '#b9c6ce'
        }
      />
    )
  }
  return (
    <>
      {focused && (
        <small>
          大项目仅绘制选中实验最近 {visible.length}{' '}
          层主路径，使用搜索定位其他实验。
        </small>
      )}
      <div className="lx-body">
        <div className="lx-scroll" ref={canvas}>
          <div style={{ width, height, position: 'relative', margin: 'auto' }}>
            <svg width={width} height={height} aria-hidden="true">
              {visible
                .filter((n) => coords.has(n.parent_id))
                .map((n) => edge(n.parent_id, n.id))}
              {weights &&
                sources
                  .filter((r) => coords.has(r.source_id))
                  .map((r) => edge(r.source_id, selected, true))}
            </svg>
            {visible.map((node) => {
              const [x, y] = coords.get(node.id)
              return (
                <button
                  key={node.id}
                  className="lx-node"
                  style={{ left: x, top: y }}
                  data-active={path.includes(node.id)}
                  aria-pressed={node.id === selected}
                  onClick={() => onSelect(node.id)}
                >
                  <small>
                    {node.id} ·{' '}
                    {tree.hosts ? '' : (node.parent_id ?? 'ROOT') + ' · '}
                    {demo ? score(node) : status(node)}
                  </small>
                  <strong>{node.name}</strong>
                  {!demo && node.change && (
                    <small title={node.change}>{node.change}</small>
                  )}
                </button>
              )
            })}
          </div>
        </div>
        {demo ? (
          <Details
            key={selected}
            node={current}
            {...{ tree, path, sources, weights, update }}
          />
        ) : (
          <Research
            key={[
              current.uuid,
              current.revision,
              refreshKey,
              tree.hosts[current.host]?.state,
            ].join('/')}
            node={current}
            online={['online', 'uncached'].includes(
              tree.hosts[current.host ?? 'local']?.state,
            )}
            {...{ path, workspace, sources, weights }}
          />
        )}
      </div>
    </>
  )
}
