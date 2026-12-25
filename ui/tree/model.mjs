export function ancestry(nodes, id) {
  const seen = new Set()
  while (id !== null) {
    if (seen.has(id)) throw Error('派生关系存在环')
    if (!nodes.has(id)) throw Error('缺失节点 ' + id)
    seen.add(id)
    id = nodes.get(id).parent_id
  }
  return [...seen].reverse()
}

export function parseTree(response) {
  if (response?.schema_version !== 1 || response.ok !== true)
    throw Error('无法读取实验数据')
  const { nodes, relations, project_id, hosts } = response.data
  const index = new Map()
  for (const node of nodes) {
    if (
      !node.id ||
      typeof node.id !== 'string' ||
      index.has(node.id) ||
      typeof node.name !== 'string' ||
      !node.config ||
      typeof node.config !== 'object'
    )
      throw Error('实验数据无效或 ID 重复')
    index.set(node.id, node)
  }
  if (!index.size && !hosts) throw Error('没有实验')
  const verified = new Set()
  for (const id of index.keys()) {
    let cursor = id
    const chain = new Set()
    while (cursor !== null && !verified.has(cursor)) {
      if (chain.has(cursor)) throw Error('派生关系存在环')
      if (!index.has(cursor)) throw Error('缺失节点 ' + cursor)
      chain.add(cursor)
      cursor = index.get(cursor).parent_id
    }
    for (const key of chain) verified.add(key)
  }
  for (const r of relations)
    if (!index.has(r.source_id) || !index.has(r.target_id))
      throw Error('引用节点缺失')
  return {
    index,
    relations,
    project_id,
    hosts,
    activeHost: response.data.activeHost,
    notice: response.data.notice,
  }
}

// M0 configurations are flat JSON objects with scalar values.
export function diff(before, after) {
  return [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter((key) => before[key] !== after[key])
    .map((key) => [key, before[key], after[key]])
}

// Reserve one column per leaf so independent baselines never interleave.
export function layoutForest(nodes) {
  const children = new Map(nodes.map((n) => [n.id, []]))
  const roots = []
  for (const n of nodes) (children.get(n.parent_id) ?? roots).push(n.id)
  const coords = new Map()
  let columns = 0,
    levels = 0
  function place(id, depth) {
    const branch = children.get(id)
    const left = columns
    if (!branch.length) columns++
    for (const child of branch) place(child, depth + 1)
    levels = Math.max(levels, depth + 1)
    coords.set(id, [(left + columns) * 134, depth * 164 + 82])
  }
  roots.forEach((id) => place(id, 0))
  return { coords, width: columns * 268, height: levels * 164 }
}
