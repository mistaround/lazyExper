import React from 'react'
export function Proposal({ draft }) {
  const m = draft.match
  if (!m) return null
  const label =
    draft.review === 'accept'
      ? '已确认关联'
      : draft.review === 'reject'
        ? '已否决候选'
        : '语义候选'
  return (
    <div className="proposal">
      <b>
        {label} · {m.experiment}
        {draft.id ? ' · 草稿 #' + draft.id : ''}
      </b>
      <div>会话线索「{m.clue}」</div>
      <div>实验摘要「{m.basis}」</div>
      <div>模型判断 · {m.reason}</div>
    </div>
  )
}
