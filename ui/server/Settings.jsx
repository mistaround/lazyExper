import { Proposal } from './Proposal.jsx'
import React, { useEffect, useState } from 'react'
import css from './settings.css'

async function request(url, body) {
  const res = await fetch(
    url,
    body === undefined
      ? {}
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-LazyExper': '1' },
          body: JSON.stringify(body),
        },
  )
  const data = await res.json()
  if (!res.ok)
    throw Error(
      typeof data.detail === 'string'
        ? data.detail
        : '请检查工程名、字符数和时间范围',
    )
  return data
}
const tabs = ['模型与触发', '研究者画像', 'Prompt 编辑器', '试跑', '版本历史']
const kinds = {
  plan: '计划',
  experiment: '实验',
  result: '结果',
  evaluation: '评价',
  decision: '决策',
  hypothesis: '假设',
}
function Trial({ config, meta, model, names }) {
  const [project, setProject] = useState('')
  const [page, setPage] = useState(null)
  const [before, cursor] = useState(null)
  const [selected, pick] = useState([])
  const [result, setResult] = useState(null)
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  useEffect(() => {
    let current = true
    setPage(null)
    pick([])
    setResult(null)
    fail('')
    if (project)
      request(
        '/api/archive?' +
          new URLSearchParams({ project, ...(before ? { before } : {}) }),
      )
        .then((data) => {
          if (current) setPage(data)
        })
        .catch((e) => {
          if (current) fail(e.message)
        })
    return () => {
      current = false
    }
  }, [project, before])
  async function run() {
    wait(true)
    fail('')
    setResult(null)
    try {
      setResult(
        await request('/api/settings/trial', {
          revision: meta.revision,
          config,
          project,
          session: selected[0].session,
          ids: selected.map((r) => r.id),
        }),
      )
    } catch (e) {
      fail(e.message)
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <h3>用归档消息试跑</h3>
      <p>
        选择同一会话的消息。使用当前编辑内容与工程画像，试跑只记录模型用量，不保存草稿。
      </p>
      <select
        aria-label="试跑工程"
        disabled={busy}
        value={project}
        onChange={(e) => {
          cursor(null)
          setProject(e.target.value)
        }}
      >
        <option value="">选择工程</option>
        {names
          .filter((n) => !meta.allowed || meta.allowed.includes(n))
          .map((n) => (
            <option key={n}>{n}</option>
          ))}
      </select>
      {page && (
        <>
          <div className="samples">
            {!page.events.length && <p>该工程还没有归档消息。</p>}
            {page.events.map((r) => {
              const checked = selected.some((s) => s.id === r.id)
              return (
                <label key={r.id}>
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={
                      busy ||
                      (!checked &&
                        (selected.length >= 16 ||
                          (selected.length > 0 &&
                            r.session !== selected[0].session)))
                    }
                    onChange={() => {
                      setResult(null)
                      pick(
                        checked
                          ? selected.filter((s) => s.id !== r.id)
                          : [...selected, r],
                      )
                    }}
                  />
                  <span>
                    <small>
                      {r.session} · #{r.seq} · {r.role}
                    </small>
                    {r.text}
                  </span>
                </label>
              )
            })}
          </div>
          {before && (
            <button disabled={busy} onClick={() => cursor(null)}>
              回到最新
            </button>
          )}{' '}
          {page.before && (
            <button disabled={busy} onClick={() => cursor(page.before)}>
              更早消息
            </button>
          )}
        </>
      )}
      <p>
        将发送所选消息的过滤后全文，最多 16 条、共 12000
        字。列表仅显示预览，调用可能产生费用。
      </p>
      {config.semantic && (
        <p>已启用语义关联，本次也会发送同工程的候选实验摘要。</p>
      )}
      <small>{model?.url || '请先选择模型'}</small>
      <button
        className="primary"
        disabled={!model || !selected.length || busy}
        onClick={run}
      >
        {busy
          ? '分析中…'
          : '发送 ' +
            selected.length +
            ' 条至 ' +
            (model?.name || '模型') +
            ' 试跑'}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div className="output">
          <h3>试跑结果 · {result.drafts.length} 条</h3>
          <small>
            {result.model} · Prompt {result.prompt.slice(0, 8)}
          </small>
          {result.drafts.map((d, i) => (
            <article key={i}>
              <b>
                {kinds[d.kind]} · {d.summary}
              </b>
              <p>
                {[
                  d.experiment,
                  d.derived_from && '派生自 ' + d.derived_from,
                  d.motivated_by && '动机来自 ' + d.motivated_by,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              <Proposal draft={d} />
              {d.evidence.map((q, j) => (
                <blockquote key={j}>
                  #{q.id}　{q.quote}
                </blockquote>
              ))}
            </article>
          ))}
        </div>
      )}
    </>
  )
}

export function Settings({ projects, editing }) {
  const [meta, setMeta] = useState(null)
  const [config, setConfig] = useState(null)
  const [tab, change] = useState(0)
  const [scope, select] = useState('')
  const [name, input] = useState('')
  const [busy, wait] = useState(false)
  const [notice, tell] = useState('')
  const [error, fail] = useState('')
  const dirty = !!meta && JSON.stringify(meta.config) !== JSON.stringify(config)
  function apply(data) {
    setMeta(data)
    setConfig(data.config)
  }
  useEffect(() => {
    request('/api/settings')
      .then(apply)
      .catch((e) => fail(e.message))
  }, [])
  useEffect(() => {
    if (!dirty) return
    editing.current = true
    const prevent = (e) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', prevent)
    return () => {
      editing.current = false
      window.removeEventListener('beforeunload', prevent)
    }
  }, [dirty])
  if (!meta) return <p>{error || '正在读取设置…'}</p>
  const names = Array.from(
    new Set([
      ...meta.projects,
      ...projects.map((p) => p.title),
      ...config.projects,
      ...Object.keys(config.overrides),
      ...(meta.allowed || []),
    ]),
  )
  const model = meta.models[config.target]
  const prefs = scope ? config.overrides[scope] || {} : config
  const key = tab === 1 ? 'profile' : 'prompt'
  const patch = (fields) => {
    tell('')
    fail('')
    setConfig({ ...config, ...fields })
  }
  function edit(value) {
    if (!scope) return patch({ [key]: value })
    const overrides = {
      ...config.overrides,
      [scope]: { ...prefs, [key]: value },
    }
    if (!overrides[scope].profile && !overrides[scope].prompt)
      delete overrides[scope]
    patch({ overrides })
  }
  function add() {
    const n = name.trim()
    if (!n || config.projects.includes(n)) return
    if (meta.allowed && !meta.allowed.includes(n))
      return fail('该工程不在服务器授权范围内')
    patch({ projects: [...config.projects, n] })
    input('')
  }
  async function send(probe) {
    wait(true)
    fail('')
    tell('')
    try {
      if (probe) {
        await request('/api/settings/probe?target=' + config.target, {})
        tell('连接成功，模型已返回有效 JSON')
      } else {
        apply(
          await request('/api/settings', { revision: meta.revision, config }),
        )
        tell('设置已保存，新任务将使用当前配置')
      }
    } catch (e) {
      fail(e.message)
    } finally {
      wait(false)
    }
  }
  return (
    <section className="preferences">
      <style>{css}</style>
      <header>
        <div>
          <h2>研究设置</h2>
          <p>
            {meta.active.length
              ? '自动提炼 · ' + meta.active.length + ' 个工程'
              : '自动提炼已关闭'}
            　·　{dirty ? '有未保存更改' : '版本 ' + meta.revision}
          </p>
        </div>
        <div>
          <button
            disabled={!dirty || busy}
            onClick={() => {
              setConfig(meta.config)
              tell('')
              fail('')
              select('')
            }}
          >
            撤销更改
          </button>{' '}
          <button
            className="primary"
            disabled={!dirty || busy}
            onClick={() => send(false)}
          >
            保存设置
          </button>
        </div>
      </header>
      <div className="tabs">
        {tabs.map((t, i) => (
          <button
            key={t}
            aria-pressed={i === tab}
            onClick={() => {
              change(i)
              fail('')
              tell('')
            }}
          >
            {t}
          </button>
        ))}
      </div>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      <fieldset disabled={busy}>
        {tab === 0 && (
          <>
            <h3>研究模型</h3>
            <p>
              模型用于自动提炼与试跑。密钥仅保存在服务器，测试连接会发起一次不含会话的调用。
            </p>
            <div className="line">
              <select
                aria-label="选择模型"
                value={config.target}
                onChange={(e) => patch({ target: e.target.value })}
              >
                <option value="">未选择模型</option>
                {Object.entries(meta.models).map(([id, m]) => (
                  <option key={id} value={id}>
                    {m.label} · {m.name}
                  </option>
                ))}
              </select>
              <button disabled={!model} onClick={() => send(true)}>
                测试连接
              </button>
            </div>
            <small>
              {model?.url ||
                '管理员可在服务端使用 LAZYEXPER_RESEARCH_MODELS 登记模型。'}
            </small>
            <hr />
            <label>
              <input
                type="checkbox"
                checked={config.semantic}
                onChange={(e) => patch({ semantic: e.target.checked })}
              />{' '}
              语义关联候选
            </label>
            <p>
              提炼和试跑时，向当前模型附加同工程最多 6
              条实验摘要，包括编号、名称、首项变更、标签与更新时间。无编号的候选需核实后才能关联。
            </p>
            <hr />
            <h3>自动提炼范围</h3>
            <p>
              只有列表中的工程会把新归档发给所选模型。移除全部工程可暂停自动提炼，已发出的请求会继续完成。
            </p>
            {!meta.archive && (
              <p role="alert">
                服务器未启用归档。启动时加 --archive 可启用自动提炼。
              </p>
            )}
            <div className="line">
              <input
                maxLength={128}
                list="known-projects"
                placeholder="输入或选择工程名"
                value={name}
                onChange={(e) => input(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') add()
                }}
              />
              <datalist id="known-projects">
                {names.map((n) => (
                  <option key={n} value={n} />
                ))}
              </datalist>
              <button disabled={!name.trim() || !meta.archive} onClick={add}>
                添加工程
              </button>
            </div>
            <div className="tags">
              {config.projects.map((n) => (
                <button
                  key={n}
                  aria-label={'移除 ' + n}
                  onClick={() =>
                    patch({ projects: config.projects.filter((x) => x !== n) })
                  }
                >
                  {n}　×
                </button>
              ))}
            </div>
            <label>
              会话空闲时间（秒）
              <input
                type="number"
                min="1"
                max="86400"
                value={config.idle}
                onChange={(e) =>
                  patch({
                    idle: e.target.value === '' ? '' : Number(e.target.value),
                  })
                }
              />
            </label>
            <small>
              范围 1 至 86400 秒。切换模型后，原有积压消息仍绑定原模型。
            </small>
          </>
        )}
        {(tab === 1 || tab === 2) && (
          <>
            <h3>{tabs[tab]}</h3>
            <p>
              {tab === 1
                ? '描述研究方向、评价标准和偏好。画像会随研究请求发送，请勿填写密钥。'
                : '自定义研究任务和判断规则，系统会自动附加输出格式与证据校验要求。'}
            </p>
            <select
              aria-label="编辑范围"
              value={scope}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">全局默认</option>
              {names.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
            <textarea
              aria-label={tabs[tab]}
              rows={tab === 1 ? 9 : 16}
              maxLength={tab === 1 ? 4000 : 16000}
              value={prefs[key] || ''}
              placeholder={
                (scope && config[key]) ||
                (tab === 1
                  ? '例如，优先关注高光区域的伪影，区分主观评价与客观指标。'
                  : meta.builtin)
              }
              onChange={(e) => edit(e.target.value)}
            />
            <small>
              {scope
                ? '留空继承全局配置。填写后仅覆盖该工程的这一项。'
                : '全局配置适用于没有单独设置的工程。'}
              　{prefs[key]?.length || 0} 字
            </small>
            {scope ? (
              <button onClick={() => edit('')}>恢复继承</button>
            ) : (
              tab === 2 && (
                <button onClick={() => edit(meta.builtin)}>
                  恢复内置 Prompt
                </button>
              )
            )}
          </>
        )}
        {tab === 3 && <Trial {...{ meta, config, model, names }} />}
        {tab === 4 && (
          <>
            <h3>设置版本</h3>
            <p>
              保留最近 15
              次保存。载入后可检查模型、授权范围与提示词，点击保存才会生效。
            </p>
            {meta.history.map((h) => (
              <div className="revision" key={h.revision}>
                <div>
                  <b>
                    版本 {h.revision}　
                    {meta.models[h.config.target]?.name || '未配置'}
                  </b>
                  <small>
                    {new Date(h.created * 1000).toLocaleString()} ·{' '}
                    {h.config.projects.length} 个工程
                  </small>
                </div>
                <button
                  onClick={() => {
                    setConfig(h.config)
                    select('')
                    change(0)
                    tell('已载入版本 ' + h.revision + '，保存后生效')
                  }}
                >
                  载入
                </button>
              </div>
            ))}
          </>
        )}
      </fieldset>
    </section>
  )
}
