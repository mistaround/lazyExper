import React from 'react'
import { Panel } from '../../ui/tree/Panel.jsx'

export const inject = ['slots', 'locale']
export function apply(ctx) {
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
      Panel,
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
