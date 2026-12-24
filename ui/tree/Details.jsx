import React, { useState } from 'react'
import { diff } from './model.mjs'
import { planSweep, simulate, report } from './simulation.mjs'

export function score(node) {
  const run = node?.runs?.at(-1)
  if (!run) return '待运行'
  if (run.status === 'failed') return '失败'
  return run.accuracy == null ? '已完成' : (run.accuracy * 100).toFixed(1) + '%'
}

function Sweep({ tree, node, update }) {
  const [input, edit] = useState('0.0001, 0.00005, 0.00001')
  let batch, error
  try {
    batch = planSweep(tree, node, input)
  } catch (e) {
    error = e.message
  }
  return (
    <>
      <h3>学习率消融 · {node.id}</h3>
      <label>
        学习率（逗号分隔）
        <input
          type="text"
          value={input}
          onChange={(e) => edit(e.target.value)}
        />
      </label>
      {error ? (
        <p role="alert">{error}</p>
      ) : (
        <>
          {batch.map((n) => (
            <p key={n.id}>
              {n.id} · {node.config.lr} → <strong>{n.config.lr}</strong>
            </p>
          ))}
          <p>只派生，不启动。页面模拟不会创建磁盘目录。</p>
          <button
            className="lx-primary"
            onClick={() => update(batch, batch[0].id)}
          >
            创建 {batch.length} 个实验
          </button>
        </>
      )}
    </>
  )
}

export function Details({ tree, node, path, sources, weights, update }) {
  const [tab, setTab] = useState('概览')
  const [other, compare] = useState(node.parent_id || '')
  const [note, edit] = useState(node.conclusion || '')
  const parent = tree.index.get(other)
  const changes = parent
    ? diff(parent.config, node.config)
    : Object.entries(node.config).map(([k, v]) => [k, null, v])
  const runs = node.runs ?? []
  const reports = node.reports ?? []
  const save = (n) => update([n], node.id)
  return (
    <aside aria-live="polite">
      <small>{path.join(' → ')}</small>
      <h2>{node.name}</h2>
      {tree.hosts && (
        <>
          <p>{node.host} · 远端摘要</p>
          {node.missing_parent && <p>来源不可用 · {node.origin.uuid}</p>}
          <small>仅展示 lr 与 augment，完整配置请用 show 查看。</small>
        </>
      )}
      {!tree.hosts && (
        <nav>
          {['概览', '运行', '报告', '消融'].map((t) => (
            <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </nav>
      )}
      {tab === '概览' && (
        <>
          <div className="lx-score">
            <small>模拟准确率</small>
            <h2>{score(node)}</h2>
          </div>
          {node.conclusion && <p>{node.conclusion}</p>}
          <label>
            配置差异 · 对比
            <select value={other} onChange={(e) => compare(e.target.value)}>
              <option value="">{tree.hosts ? '摘要配置' : '全部配置'}</option>
              {[...tree.index.values()]
                .filter((n) => n.id !== node.id)
                .slice(0, 200)
                .map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id} · {n.name}
                  </option>
                ))}
            </select>
          </label>
          {parent && <p>参考准确率 · {score(parent)}</p>}
          {!changes.length && <p>{tree.hosts ? '无可见差异' : '无变化'}</p>}
          {changes.map(([key, old, value]) => (
            <p key={key} className="lx-change">
              <b>{key}</b>{' '}
              <span>
                {parent && String(old) + ' → '}
                <strong>{String(value)}</strong>
              </span>
            </p>
          ))}
          {weights && (
            <p>
              权重来源 · {sources.map((r) => r.source_id).join(', ') || '无'}
            </p>
          )}
          <small>版本 · {node.commit?.slice(0, 8) || '未知'}</small>
          {node.worktree && <p>{node.worktree}</p>}
        </>
      )}
      {tab === '运行' && (
        <>
          <div className="lx-actions">
            <button
              className="lx-primary"
              onClick={() => save(simulate(node, false))}
            >
              {runs.length ? '模拟重试' : '模拟运行'}
            </button>
            <button onClick={() => save(simulate(node, true))}>模拟失败</button>
          </div>
          <h3>运行记录 · {runs.length}</h3>
          {runs.map((r) => (
            <div className="lx-run" key={r.id}>
              <b>{r.id}</b> · {r.error || score({ runs: [r] })}
              <br />
              <small>退出码 {r.exit_code}</small>
              {r.artifact && <div>产物 · {r.artifact}</div>}
            </div>
          ))}
          <h3>时间线</h3>
          {(node.events ?? []).map((e, i) => (
            <div key={i}>
              {e.time?.slice(11, 19)} · {e.kind} {e.run} {e.text}
            </div>
          ))}
          {(node.artifacts ?? []).map((a) => (
            <p key={a}>{a}</p>
          ))}
        </>
      )}
      {tab === '报告' && (
        <>
          <label>
            实验结论
            <textarea
              placeholder="记录观察与下一步"
              value={note}
              onChange={(e) => edit(e.target.value)}
            />
          </label>
          <button
            onClick={() => {
              const next = { ...node, conclusion: note }
              save({ ...next, reports: [...reports, report(next, path)] })
            }}
          >
            生成报告
          </button>
          {reports
            .slice()
            .reverse()
            .map((md, i) => (
              <details key={reports.length - i} open={i === 0}>
                <summary>报告 v{reports.length - i}</summary>
                <pre>{md}</pre>
                <a
                  download={node.id + '.md'}
                  href={
                    'data:text/markdown;charset=utf-8,' + encodeURIComponent(md)
                  }
                >
                  下载 Markdown
                </a>
              </details>
            ))}
          <p>
            <button
              onClick={() =>
                Promise.resolve()
                  .then(() =>
                    navigator.clipboard.writeText(
                      report({ ...node, conclusion: note }, path),
                    ),
                  )
                  .then((e) => setTab('已复制'))
                  .catch(() => setTab('手动复制'))
              }
            >
              复制给 Agent
            </button>
          </p>
        </>
      )}
      {['已复制', '手动复制'].includes(tab) && (
        <>
          <p>{tab}</p>
          <pre>{report({ ...node, conclusion: note }, path)}</pre>
        </>
      )}
      {tab === '消融' && <Sweep {...{ tree, node, update }} />}
    </aside>
  )
}
