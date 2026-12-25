import React, { useSyncExternalStore } from 'react'
import { selectedWorkspace } from './selection.mjs'
import { Panel } from '../../ui/tree/Panel.jsx'

export const inject = ['slots', 'locale', 'sessions', 'workspaces']
export function apply(ctx) {
  const sessions = ctx.get('sessions').list
  const workspaces = ctx.get('workspaces').list
  const subscribe = (notify) => {
    const a = sessions.subscribe(notify)
    const b = workspaces.subscribe(notify)
    return () => {
      a()
      b()
    }
  }
  const current = () =>
    selectedWorkspace(sessions.getSnapshot(), workspaces.getSnapshot())
  // The main panel owns selection. The sidebar only mirrors it while open.
  let sidebar = null
  const listeners = new Set()
  function publish(value) {
    sidebar = value
    for (const fn of listeners) fn()
  }
  function watch(fn) {
    listeners.add(fn)
    return () => listeners.delete(fn)
  }
  function ProjectSidebar({ wide }) {
    const sections = useSyncExternalStore(watch, () => sidebar)
    if (!wide || !sections?.length) return null
    return (
      <nav
        aria-label="实验工程"
        style={{
          width: '100%',
          minWidth: 0,
          padding: '8px',
          maxHeight: '28vh',
          overflow: 'auto',
        }}
      >
        {sections.map((state, i) => (
          <div key={i}>
            <div style={{ fontSize: 12, opacity: 0.7, padding: '4px 8px' }}>
              {state.label}
            </div>
            {state.items.map((item) => (
              <button
                key={item.key}
                aria-pressed={state.active === item.key}
                onClick={() => state.choose(item.key)}
                title={item.title}
                style={{
                  cursor: 'pointer',
                  display: 'block',
                  textAlign: 'left',
                  width: '100%',
                  padding: '6px 8px',
                  borderRadius: 6,
                  overflow: 'hidden',
                  whiteSpace: 'nowrap',
                  textOverflow: 'ellipsis',
                  color: 'inherit',
                  border: 0,
                  background:
                    state.active === item.key ? '#0d948822' : 'transparent',
                }}
              >
                {state.active === item.key ? '● ' : '○ '}
                {item.title}
              </button>
            ))}
          </div>
        ))}
      </nav>
    )
  }
  ctx.slots.inject('sidebar.footer.action', () =>
    ctx.slots.register(
      {
        name: 'sidebar.footer.action',
        id: 'lazyexper-projects',
        locale: 'lazyexper',
      },
      ProjectSidebar,
    ),
  )
  function Navigation({ projects }) {
    const { items, active, choose } = projects
    React.useEffect(() => {
      publish(items.length > 1 ? [{ ...projects, label: '实验工程' }] : null)
      return () => publish(null)
    }, [projects])
    if (items.length < 2) return null
    return (
      <nav className="lx-tabs" aria-label="切换实验工程">
        {items.map((item) => (
          <button
            key={item.key}
            aria-pressed={active === item.key}
            onClick={() => choose(item.key)}
            title={item.title}
          >
            {item.title}
          </button>
        ))}
      </nav>
    )
  }
  function BoundPanel() {
    const workspace = useSyncExternalStore(subscribe, current)
    const list = useSyncExternalStore(subscribe, () => workspaces.getSnapshot())
    const [fixed, setFixed] = React.useState()
    const [choice, choose] = React.useState(null)
    React.useEffect(() => choose(null), [workspace])
    const views = React.useRef(new Map())
    React.useEffect(() => {
      const abort = new AbortController()
      fetch('/lazyexper/tree.json?projects=1', {
        cache: 'no-store',
        signal: abort.signal,
      })
        .then((r) => r.json())
        .then((data) => setFixed(data.projects))
        .catch(() => {
          if (!abort.signal.aborted) setFixed([])
        })
      return () => abort.abort()
    }, [])
    const items = React.useMemo(() => {
      if (fixed)
        return fixed.map((item) => ({
          ...item,
          key: 'fleet-' + (item.fleet ?? 'local'),
        }))
      const rows = (list?.items ?? []).map((w) => ({
        key: w.workspaceId,
        workspace: w.workspaceId,
        title: w.title || w.path.split('/').pop(),
      }))
      if (!rows.some((row) => row.key === workspace))
        rows.unshift({ key: workspace, workspace, title: '当前会话' })
      return rows
    }, [fixed, list, workspace])
    const pick = React.useCallback(
      (key) => choose({ key, workspace }),
      [workspace],
    )
    const active =
      (choice?.workspace === workspace &&
        items.find((i) => i.key === choice.key)) ||
      items.find((i) => i.key === workspace) ||
      items[0]
    if (fixed === undefined) return null
    if (!active) return <p>读取工程列表失败，请检查配置后重新打开。</p>
    if (!views.current.has(active.key))
      views.current.set(active.key, { viewport: {} })
    return (
      <Panel
        key={active.key}
        workspace={active.workspace}
        fleet={active.fleet}
        view={views.current.get(active.key)}
        Navigation={Navigation}
        projects={{ items, active: active.key, choose: pick }}
      />
    )
  }
  const id = 'lazyexper'
  const labels = { title: 'Experiments' }
  ctx.effect(() => ctx.locale.register(id, { en: labels, zh: labels }))
  ctx.slots.inject('main', () =>
    ctx.slots.register(
      {
        name: 'main',
        key: id,
        locale: id,
      },
      BoundPanel,
    ),
  )
  ctx.slots.inject('sidebar.panellist', () =>
    ctx.slots.register(
      {
        name: 'sidebar.panellist',
        id,
        label: () => 'Experiments',
        locale: id,
      },
      () => (
        <svg
          width="18"
          height="18"
          viewBox="0 0 18 18"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
        >
          <path d="M9 6v3H4v3m5-3h5v3" />
          <circle cx="9" cy="4" r="2" />
          <circle cx="4" cy="14" r="2" />
          <circle cx="14" cy="14" r="2" />
        </svg>
      ),
    ),
  )
}
