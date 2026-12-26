import React from 'react'
import { Research, status } from './Research.jsx'
import { Details, score } from './Details.jsx'
import { ancestry, layoutForest } from './model.mjs'

export function Tree({
  tree,
  selected,
  onSelect,
  weights,
  update,
  workspace,
  fleet,
  demo,
  refreshKey,
  viewport,
}) {
  const [zoom, setZoom] = React.useState(viewport?.zoom ?? 1)
  const canvas = React.useRef(null)
  const drag = React.useRef(null)
  const moved = React.useRef(false)
  const center = React.useCallback((overview = false) => {
    const el = canvas.current
    const node = el?.querySelector('[aria-pressed=true]')
    if (!node) return
    const a = el.getBoundingClientRect()
    const b = node.getBoundingClientRect()
    const graph = node.parentElement.getBoundingClientRect()
    // Keep the entire forest visible when its padded bounds fit the canvas.
    const horizontal = overview && graph.width <= el.clientWidth + 8 ? graph : b
    const vertical = overview && graph.height <= el.clientHeight ? graph : b
    el.scrollBy(
      horizontal.left + horizontal.width / 2 - a.left - el.clientWidth / 2,
      vertical.top + vertical.height / 2 - a.top - el.clientHeight / 2,
    )
  }, [])
  React.useLayoutEffect(() => {
    const el = canvas.current
    if (viewport?.id === selected && viewport.zoom === zoom)
      el.scrollTo(viewport.x, viewport.y)
    else center(!demo)
    return () => {
      if (viewport)
        Object.assign(viewport, {
          id: selected,
          zoom,
          x: el.scrollLeft,
          y: el.scrollTop,
        })
    }
  }, [selected, viewport, center, zoom, demo])
  function start(e) {
    if (!e.isPrimary || e.button !== 0) return
    moved.current = false
    const el = e.currentTarget
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      left: el.scrollLeft,
      top: el.scrollTop,
    }
  }
  function move(e) {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y
    const el = e.currentTarget
    if (!moved.current) {
      if (Math.hypot(dx, dy) < 5) return
      moved.current = true
      el.setPointerCapture(d.id)
      el.dataset.dragging = 'true'
    }
    el.scrollTo(d.left - dx, d.top - dy)
  }
  function end(e) {
    if (drag.current?.id !== e.pointerId) return
    drag.current = null
    delete e.currentTarget.dataset.dragging
  }
  const { index, relations } = tree
  const path = ancestry(index, selected)
  const current = index.get(selected)

  const focused = index.size > 150
  const visible = focused
    ? path.slice(-40).map((id) => index.get(id))
    : [...index.values()]
  const { coords, width, height } = layoutForest(visible)
  const half = demo ? 39 : 51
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
        d={`M${x} ${y + half} C${x} ${mid} ${a} ${mid} ${a} ${b - half}`}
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
        <div className="lx-map">
          <div
            className="lx-scroll"
            ref={canvas}
            onPointerDown={start}
            onPointerMove={move}
            onPointerUp={end}
            onPointerCancel={end}
            onLostPointerCapture={(e) => {
              if (e.target === e.currentTarget) end(e)
            }}
            onPointerLeave={(e) => {
              if (!e.currentTarget.hasPointerCapture(e.pointerId)) end(e)
            }}
            onClickCapture={(e) => {
              if (moved.current && e.detail) e.stopPropagation()
            }}
          >
            <div className="lx-stage">
              <div style={{ width, height, position: 'relative', zoom }}>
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
                      {demo ? (
                        <small>
                          {node.id} · {node.parent_id ?? 'ROOT'} · {score(node)}
                        </small>
                      ) : (
                        <span className="lx-node-top">
                          <code title={node.id}>{node.id}</code>
                          <span className="lx-state" data-status={node.status}>
                            {status(node)}
                          </span>
                        </span>
                      )}
                      <strong title={node.name}>{node.name}</strong>
                      {!demo && (
                        <small title={node.change}>
                          {node.change ||
                            (node.parent_id
                              ? '源自 ' + node.parent_id
                              : node.origin
                                ? '跨机派生'
                                : '基线实验')}
                        </small>
                      )}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>
          <div className="lx-tools">
            <button
              aria-label="缩小"
              disabled={zoom <= 0.4}
              onClick={() => setZoom((z) => Math.round((z - 0.2) * 10) / 10)}
            >
              −
            </button>
            <button aria-label="重置缩放" onClick={() => setZoom(1)}>
              {Math.round(zoom * 100)}%
            </button>
            <button
              aria-label="放大"
              disabled={zoom >= 1.6}
              onClick={() => setZoom((z) => Math.round((z + 0.2) * 10) / 10)}
            >
              +
            </button>
            <button
              className="lx-center"
              onClick={() => center(false)}
              title="拖动画布，点击回到选中实验"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 20 20"
                stroke="currentColor"
                strokeWidth="1.6"
                fill="none"
              >
                <circle cx="10" cy="10" r="6" />
                <path d="M10 1v5m0 8v5M1 10h5m8 0h5" />
              </svg>{' '}
              定位当前实验
            </button>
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
            online={['online', 'uncached', 'saved'].includes(
              tree.hosts[current.host ?? 'local']?.state,
            )}
            {...{ path, workspace, fleet, sources, weights }}
          />
        )}
      </div>
    </>
  )
}
