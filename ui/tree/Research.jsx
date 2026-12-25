import React, { useEffect, useState } from 'react'

const states = {
  planned: '待运行',
  running: '运行中',
  paused: '已暂停',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消',
}
const outcomes = {
  positive: '正向',
  negative: '负向',
  neutral: '无明显变化',
  unclear: '待确认',
}
export function status(n) {
  return [
    n.archived ? '已归档' : states[n.status] || '未记录',
    outcomes[n.verdict],
  ]
    .filter(Boolean)
    .join(' · ')
}
const labels = {
  motivation: '研究动机',
  hypothesis: '假设',
  config_path: '配置路径',
  training_command: '训练命令',
  checkpoint: '权重',
  output_dir: '输出目录',
  branch: '分支',
  commit: '提交',
  workspace: '工作目录',
  host: '主机',
}
const actions = {
  created: '登记',
  log: '观察',
  conclude: '结论',
  attach: '附加引用',
  update: '更新',
  report: '报告',
  archive: '归档状态',
  run: '模拟运行',
  import: '历史导入',
}

function swanLink(value) {
  try {
    const url = new URL(value)
    return (url.protocol === 'https:' || (url.protocol === 'http:' && ['127.0.0.1', 'localhost', '::1', '10.50.155.78'].includes(url.hostname))) &&
      !url.username && !url.password
      ? url
      : null
  } catch {
    return null
  }
}

export function Research({ node, path, workspace, online, sources, weights }) {
  const [tab, choose] = useState('概览')
  const [item, show] = useState(null)
  const [copied, mark] = useState('')
  useEffect(() => {
    if (!online) return
    const abort = new AbortController()
    const params = new URLSearchParams({ workspace, experiment: node.id })
    fetch('/lazyexper/tree.json?' + params, {
      cache: 'no-store',
      signal: abort.signal,
    })
      .then((r) => r.json())
      .then((r) => {
        if (!r.ok || !node.uuid || r.data.uuid !== node.uuid)
          throw Error('绑定变化')
        if (!abort.signal.aborted) show(r.data)
      })
      .catch(() => {
        if (!abort.signal.aborted) show(false)
      })
    return () => abort.abort()
  }, [node.id, node.uuid, node.revision, workspace, online])
  const url = swanLink(item?.swanlab_url)
  const summary = [
    path.join(' → '),
    node.name,
    status(node),
    item?.motivation,
    ...(item?.changes ?? []),
    item?.conclusion,
    url?.href,
  ]
    .filter(Boolean)
    .join('\n')
  return (
    <aside aria-live="polite">
      <small>{path.join(' → ')}</small>
      <h2>{node.name}</h2>
      <strong>{status(node)}</strong>
      {node.missing_parent && <p>来源暂不可用 · {node.origin?.uuid}</p>}
      {weights && (
        <p>权重来源 · {sources.map((r) => r.source_id).join(', ') || '无'}</p>
      )}
      {!online ? (
        <p>离线摘要 · {node.change}。完整内容需重新连接。</p>
      ) : item === false ? (
        <p role="alert">详情不可用，请确认远端 CLI 已更新并刷新。</p>
      ) : !item ? (
        <p>正在读取实验记录…</p>
      ) : (
        <>
          <nav>
            {['概览', '时间线', '报告'].map((t) => (
              <button
                key={t}
                aria-pressed={t === tab}
                onClick={() => choose(t)}
              >
                {t}
              </button>
            ))}
          </nav>
          {tab === '概览' && (
            <>
              <div className="lx-score">
                <small>研究结论</small>
                <p>{item.conclusion || '待评价'}</p>
              </div>
              {url && (
                <a href={url.href} target="_blank" rel="noopener noreferrer">
                  查看 SwanLab ↗ · {url.hostname}
                </a>
              )}
              {item.changes?.length > 0 && (
                <>
                  <h3>关键改动</h3>
                  {item.changes.map((s, i) => (
                    <p key={i}>{s}</p>
                  ))}
                </>
              )}
              {item.tags?.length > 0 && (
                <p>{item.tags.map((t) => '#' + t).join(' ')}</p>
              )}
              {Object.entries(labels).map(
                ([key, label]) =>
                  item[key] && (
                    <div key={key}>
                      <small>{label}</small>
                      <p>{item[key]}</p>
                    </div>
                  ),
              )}
              {item.artifacts?.map((s, i) => (
                <p key={i}>产物 · {s}</p>
              ))}
            </>
          )}
          {tab === '时间线' &&
            item.events
              .slice()
              .reverse()
              .map((e, i) => (
                <div className="lx-run" key={i}>
                  <small>{new Date(e.time).toLocaleString()}</small>
                  <br />
                  <b>{actions[e.kind] || e.kind}</b> {e.text || e.status}
                  {e.fields && <pre>{JSON.stringify(e.fields, null, 2)}</pre>}
                  {e.kind === 'archive' && (e.archived ? '已归档' : '已恢复')}
                </div>
              ))}
          {tab === '报告' &&
            (!item.reports.length ? (
              <p>尚无报告</p>
            ) : (
              item.reports
                .slice()
                .reverse()
                .map((md, i) => (
                  <details key={item.reports.length - i} open={i === 0}>
                    <summary>报告 v{item.reports.length - i}</summary>
                    <pre>{md}</pre>
                    <a
                      download={node.id.replace('/', '-') + '.md'}
                      href={
                        'data:text/markdown;charset=utf-8,' +
                        encodeURIComponent(md)
                      }
                    >
                      下载 Markdown
                    </a>
                  </details>
                ))
            ))}
          <button
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(summary)
                mark('已复制')
              } catch {
                mark('手动复制')
              }
            }}
          >
            复制研究上下文
          </button>
          {copied === '手动复制' ? <pre>{summary}</pre> : copied}
        </>
      )}
    </aside>
  )
}
