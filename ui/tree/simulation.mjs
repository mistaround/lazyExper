export function planSweep(tree, base, input) {
  const values = input.split(/[,，]/).map(Number)
  if (
    values.length > 8 ||
    new Set(values).size !== values.length ||
    values.some((lr) => !(lr > 0 && lr <= 1) || lr === base.config.lr)
  )
    throw Error('请输入 1–8 个不同的学习率，范围 (0, 1]，排除当前值。')
  let i = tree.index.size
  return values.map((lr) => {
    do {
      i++
    } while (tree.index.has('E' + i))
    return {
      id: 'E' + i,
      name: 'LR ' + lr,
      parent_id: base.id,
      commit: base.commit,
      config: { ...base.config, lr },
      events: [{ kind: 'created' }],
      runs: [],
      reports: [],
    }
  })
}

export function simulate(node, fail) {
  const runs = node.runs ?? []
  const id = node.id + '-R' + (runs.length + 1)
  const status = fail ? 'failed' : 'success'
  const run = {
    id,
    status,
    simulated: true,
    config: node.config,
    exit_code: fail ? 1 : 0,
  }
  if (fail) run.error = '模拟数据加载失败'
  else {
    const score =
      0.9 - 0.03 * Math.abs(Math.log2((node.config.lr ?? 0.001) / 0.0005))
    run.accuracy = Number(
      Math.max(0, score + (node.config.augment ? 0.015 : 0)).toFixed(4),
    )
    run.artifact = id + '.json'
  }
  return {
    ...node,
    runs: [...runs, run],
    events: [...(node.events ?? []), { kind: 'run', run: id, status }],
  }
}

export function report(node, path) {
  return [
    '# ' + node.name + ' · 模拟报告',
    path.join(' → '),
    JSON.stringify(node.config),
    ...(node.runs ?? []).map(
      (r) => '- ' + r.id + ' · ' + (r.error ?? 'accuracy = ' + r.accuracy),
    ),
    node.conclusion || '待评价',
    ...(node.artifacts ?? []),
  ].join('\n\n')
}
