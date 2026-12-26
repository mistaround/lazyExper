import { Proposal } from './Proposal.jsx'
import React, { useState, useEffect } from 'react'
export const kinds = {
  plan: '计划',
  experiment: '实验',
  result: '结果',
  evaluation: '评价',
  decision: '决策',
  hypothesis: '假设',
}
export function Research({ filter }) {
  const [data, set] = useState(null)
  const [error, fail] = useState(false)
  useEffect(() => {
    const ctl = new AbortController()
    async function load() {
      try {
        const res = await fetch(
          '/api/research?' + new URLSearchParams(filter),
          { signal: ctl.signal },
        )
        if (!res.ok) throw Error()
        const body = await res.json()
        if (!ctl.signal.aborted) {
          set(body)
          fail(false)
        }
      } catch {
        if (!ctl.signal.aborted) fail(true)
      }
    }
    load()
    const timer = setInterval(load, 10000)
    return () => {
      ctl.abort()
      clearInterval(timer)
    }
  }, [filter])
  if (error) return <p role="alert">研究草稿读取失败，正在重试。</p>
  if (!data || (!data.enabled && !data.drafts.length && !data.pending))
    return null
  return (
    <section className="research">
      <h3>研究草稿 · 待核实</h3>
      <small>
        {data.enabled ? data.model : '已停用'} · {data.pending} 条待处理 ·{' '}
        {data.retrying} 条重试中 · {data.paused} 条已暂停
      </small>
      {data.paused > 0 && (
        <p>
          检查模型配置后用 lazyexper research --project 工程名 --retry
          恢复处理。
        </p>
      )}
      {data.drafts.map((d) => (
        <details key={d.id}>
          <summary>
            <b>{kinds[d.kind]}</b> {d.summary}
          </summary>
          <p>
            {[
              d.experiment && '实验 ' + d.experiment,
              d.job_id && '任务 ' + d.job_id,
              d.derived_from && '派生自 ' + d.derived_from,
              d.motivated_by && '动机来自 ' + d.motivated_by,
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
          <Proposal draft={d} />
          {d.evidence.map((q, i) => (
            <blockquote key={i}>
              {q.quote}{' '}
              <a href={'/api/archive/' + q.id} target="_blank" rel="noreferrer">
                原文 #{q.id}
              </a>
            </blockquote>
          ))}
          <small>
            {d.model} · Prompt {d.prompt.slice(0, 8)}
          </small>
        </details>
      ))}
      {data.before && <p>仅展示最近 50 条，使用 CLI 翻页查看更早的草稿。</p>}
    </section>
  )
}
