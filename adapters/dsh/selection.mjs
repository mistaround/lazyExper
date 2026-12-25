// Mirror DSH Web's main-view selection. Never guess from the last SSH login.
export function selectedWorkspace(sessions, workspaces) {
  const rows = sessions?.byId ?? {}
  const active = Object.values(rows).filter(
    (row) => row.retainedBy?.mainView > 0,
  )
  if (active.length !== 1) return ''
  let row = active[0]
  const seen = new Set()
  while (row.origin === 'subagent' || row.origin === 'side') {
    if (seen.has(row.id) || !rows[row.parentId]) return ''
    seen.add(row.id)
    row = rows[row.parentId]
  }
  const matches = (workspaces?.items ?? []).filter((w) =>
    w.sessionIds.includes(row.id),
  )
  return matches.length === 1 ? matches[0].workspaceId : ''
}
