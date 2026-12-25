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
  function BoundPanel() {
    const workspace = useSyncExternalStore(subscribe, current)
    return <Panel key={workspace} workspace={workspace} />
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
