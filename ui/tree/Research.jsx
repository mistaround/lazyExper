import React, { useEffect, useState } from 'react'

const memoryKinds = {
  observation: '观察记录',
  evaluation: '主观评价',
  hypothesis: '待验证假设',
  next_step: '下一步',
}
const states = {
  planned: '待运行',
  queued: '排队中',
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
  job_id: '任务 ID',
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
  register: '调整归属',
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

function trackingLink(value) {
  if (!value || /[\s\\]/.test(value)) return null
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? url
      : null
  } catch {
    return null
  }
}

export function Research({
  node,
  path,
  workspace,
  fleet,
  online,
  sources,
  weights,
}) {
  const [tab, choose] = useState('概览')
  const [item, show] = useState(null)
  const [copied, mark] = useState('')
  useEffect(() => {
    if (!online) return
    const abort = new AbortController()
    const params = new URLSearchParams({
      workspace,
      fleet,
      experiment: node.id,
    })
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
  }, [node.id, node.uuid, node.revision, workspace, fleet, online])
  const url = trackingLink(item?.tracking_url ?? item?.swanlab_url)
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
      <span className="lx-state" data-status={node.status}>
        {status(node)}
      </span>
      {node.missing_parent && <p>来源暂不可用 · {node.origin?.uuid}</p>}
      {weights && (
        <p>权重来源 · {sources.map((r) => r.source_id).join(', ') || '无'}</p>
      )}
      {!online ? (
        <p>离线摘要 · {node.change}。完整内容需重新连接。</p>
      ) : item === false ? (
        <p role="alert">详情不可用，请检查本地服务并刷新。</p>
      ) : !item ? (
        <p>正在读取实验记录…</p>
      ) : (
        <>
          <nav>
            {['概览', '时间线', ...(item.memories ? ['记忆'] : []), '报告'].map(
              (t) => (
                <button
                  key={t}
                  aria-pressed={t === tab}
                  onClick={() => choose(t)}
                >
                  {t}
                </button>
              ),
            )}
          </nav>
          {tab === '概览' && (
            <>
              <div className="lx-score">
                <small>研究结论</small>
                <p>{item.conclusion || '待评价'}</p>
              </div>
              {url && (
                <a
                  className="lx-link"
                  title={url.href}
                  href={url.href}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <span>实验监控</span>
                  <b>
                    {url.protocol === 'http:' ? 'http://' : ''}
                    {url.host}
                  </b>
                  <svg
                    aria-hidden="true"
                    width="16"
                    height="16"
                    viewBox="0 0 20 20"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.5"
                  >
                    <path d="M9 4H4v12h12v-5M8 12l9-9m-6 0h6v6" />
                  </svg>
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
                    <div className="lx-field" key={key}>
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
          {tab === '记忆' && (
            <>
              {!!item.research?.length && (
                <>
                  <h3>跨会话草稿 · 待核实</h3>
                  {item.research.map((d) => (
                    <div className="lx-run" key={d.id}>
                      <small>
                        {new Date(d.time).toLocaleString()} · {d.session}
                      </small>
                      <p>{d.summary}</p>
                      <details>
                        <summary>原文证据</summary>
                        {d.evidence.map((q, i) => (
                          <p key={i}>
                            {q.quote} · #{q.id}
                          </p>
                        ))}
                      </details>
                    </div>
                  ))}
                </>
              )}
              <h3>本地研究笔记 · {item.memories.length}</h3>
              {!item.memories.length && (
                <p>尚无笔记。可让 Agent 使用 remember 记录观察或假设。</p>
              )}
              {item.memories.map((m) => (
                <div className="lx-run" key={m.id}>
                  <b>{memoryKinds[m.kind]}</b>
                  <p>{m.text}</p>
                  <small>
                    {m.author} · {new Date(m.created * 1000).toLocaleString()}
                  </small>
                </div>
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
                  {e.fields &&
                    Object.entries(e.fields).map(([key, value]) => (
                      <p key={key}>
                        {{
                          ...labels,
                          status: '状态',
                          name: '名称',
                          tracking_url: '监控网址',
                          swanlab_url: '监控网址',
                          changes: '改动',
                          tags: '标签',
                          parent_id: '父实验',
                          previous: '原父实验',
                        }[key] || key}{' '}
                        ·{' '}
                        {key === 'status'
                          ? states[value] || value
                          : Array.isArray(value)
                            ? value.join('、')
                            : typeof value === 'object'
                              ? JSON.stringify(value)
                              : String(value)}
                      </p>
                    ))}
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
