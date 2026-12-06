import React, { useCallback, useEffect, useState } from 'react'

const PAGES = ["装情笺", "介质闸", "求解簿", "暂存匣", "解包阶", "媒拒证", "装册本", "文件账", "回滚楔", "装核对"]
const LIST_MAP = {
  求解簿: '求解簿',
  暂存匣: '暂存匣',
  解包阶: '解包阶',
  媒拒证: '媒拒证',
  装册本: '装册本',
  文件账: '文件账',
  回滚楔: '回滚楔',
  装核对: null,
  装情笺: null,
  介质闸: null,
}

const MEDIA_COLS = [
  { k: '包号', t: '包号' },
  { k: '媒拒证有无', t: '媒拒证' },
  { k: '证号', t: '证号' },
  { k: '介质码', t: '介质码' },
  { k: '阶态', t: '阶态' },
  { k: '闸世代', t: '媒阈号' },
  { k: '灯', t: '介质灯' },
]

function 读错(err) {
  let raw = err?.message || String(err || '')
  if (raw.startsWith('Error: ')) raw = raw.slice(7)
  try {
    const j = JSON.parse(raw)
    const d = j.detail
    if (typeof d === 'string') {
      if (d === 'Not Found') return '接口不存在或路径写错了'
      return d
    }
    if (Array.isArray(d) && d[0]?.msg) return d.map((x) => x.msg).join('；')
    if (j.错码) {
      const 证号 = j.媒拒证?.证号
      return String(j.错码) + (证号 ? `（媒拒证 ${证号}）` : '')
    }
  } catch (_) { /* 非 JSON */ }
  if (/not found/i.test(raw)) return '接口不存在或路径写错了'
  return raw || '请求失败'
}

async function api(path, opts) {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

function 回执文案(path, r) {
  if (!r || typeof r !== 'object') return String(r)
  if (r.ok === false) return `未成：${r.错码 || '未知原因'}`
  if (path.includes('清场归零')) return '台面已卸净。装册与文件账归空。'
  if (path.includes('求解一撮')) {
    const bag = (r.闭包 || []).join('、')
    return `闭包 ${r.求解号 || ''} 已齐：${bag || '—'}`
  }
  if (path.includes('落入暂存')) return `已入匣 ${(r.行 || []).length} 件。`
  if (path.includes('介质/塞匣')) return `已塞匣 ${r.包号}：求解 ${r.求解号 || '—'}，入匣 ${(r.入匣?.行 || []).length} 件。`
  if (path.includes('介质闸/换白名单')) {
    return `已拨新介质闸世代 ${r.世代?.闸世代号 || '—'}：前缀 ${(r.世代?.前缀白名单 || []).join('、') || '—'}。`
  }
  if (path.includes('推进解包')) return `解包阶爬到 ${r.进度 ?? '—'}。`
  if (path.includes('提交装册')) return `已落册入账。楔号 ${r.楔号 || '—'}。`
  if (path.includes('半截提交')) return '已打脏半票，装核对会未齐。'
  return '操作完成。'
}

function 灯标({ 灯 }) {
  const 文案 = { 绿: '绿·白名单可解', 红: '红·媒拒', 花: '花·链异常', 待: '待·未爬齐' }[灯] || 灯
  return (
    <span className={`lamp-cell lamp-${灯 || '待'}`} title={文案}>
      <span className="lamp-dot" />{文案}
    </span>
  )
}

function 介质表({ rows, 空文 = '暂无在演包：先塞匣并推进。' }) {
  if (!rows || !rows.length) return <p className="empty">{空文}</p>
  return (
    <div className="table-wrap">
      <table className="media-table">
        <thead>
          <tr>{MEDIA_COLS.map((c) => <th key={c.k}>{c.t}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={`row-lamp-${r.灯}`}>
              {MEDIA_COLS.map((c) => (
                <td key={c.k}>
                  {c.k === '灯' ? <灯标 灯={r.灯} /> : String(r[c.k] ?? '')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function App() {
  const [page, setPage] = useState('装情笺')
  const [概, set概] = useState(null)
  const [rows, setRows] = useState([])
  const [核, set核] = useState(null)
  const [媒核, set媒核] = useState(null)
  const [闸册, set闸册] = useState(null)
  const [msg, setMsg] = useState('')
  const [bad, setBad] = useState(false)

  const refresh = useCallback(async () => {
    const g = await api('/api/情概况')
    set概(g)
    const m = await api('/api/介质核对').catch(() => null)
    set媒核(m)
    if (page === '装核对') {
      set核(await api('/api/装核对'))
      setRows([])
      set闸册(null)
    } else if (page === '介质闸') {
      set闸册(await api('/api/介质闸/世代').catch(() => null))
      setRows([])
      set核(null)
    } else if (LIST_MAP[page]) {
      setRows(await api('/api/列表/' + LIST_MAP[page]))
      set核(null)
      set闸册(null)
    } else {
      setRows([])
      set核(null)
      set闸册(null)
    }
  }, [page])

  useEffect(() => {
    refresh()
      .then(() => { setBad(false) })
      .catch((e) => { setBad(true); setMsg(读错(e)) })
  }, [refresh])

  async function act(path, body) {
    setMsg('')
    setBad(false)
    try {
      const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setMsg(回执文案(path, r))
      await refresh()
    } catch (e) {
      setBad(true)
      setMsg(读错(e))
      await refresh().catch(() => {})
    }
  }

  const cols = rows[0] ? Object.keys(rows[0]) : []
  const 介质行 = 核?.介质行 || 媒核?.行 || []
  const 当前闸 = 闸册?.当前 || 媒核?.闸世代

  return (
    <div className="shell">
      <header className="mast">
        <div className="brand">
          <h1>装封</h1>
          <p>求解闭包 → 暂存解包 → 介质白名单闸 → 装册与文件账同票</p>
        </div>
        <nav className="rail" aria-label="装封导航">
          {PAGES.map((p) => (
            <button
              key={p}
              type="button"
              className={page === p ? 'on' : ''}
              onClick={() => setPage(p)}
            >
              {p}
            </button>
          ))}
        </nav>
      </header>

      <div className="layout">
        <aside className="meters" aria-label="装情概览">
          <div><em>{概?.求解齐 ?? '—'}</em><span>求解齐</span></div>
          <div><em>{概?.暂存在 ?? '—'}</em><span>暂存在</span></div>
          <div><em>{概?.装册活 ?? '—'}</em><span>装册活</span></div>
          <div className={概?.半截脏 ? 'danger' : ''}>
            <em>{概?.半截脏 ? '脏' : '净'}</em>
            <span>半截票</span>
          </div>
          <div className={`meter-media lamp-${概?.介质灯 || '待'} ${概?.介质链ok === false ? 'danger' : ''}`}>
            <em><span className="lamp-dot" />{概?.介质灯 ?? '—'}</em>
            <span>介质灯 · {概?.媒阈号 ?? '—'}</span>
          </div>
        </aside>

        <main className="stage">
          {page === '装情笺' && (
            <section>
              <header className="stage-head">
                <h2>装情笺</h2>
                <p className="hint">闭包齐后入匣，再爬解包阶；半程挂介质白名单闸，非白名单拒解并落媒拒证，最后落册。介质灯与装核对同源。</p>
              </header>
              <div className="ops">
                <button type="button" className="op" onClick={() => act('/api/清场归零')}>
                  <span className="op-k">01</span>
                  <span className="op-t">卸净台面</span>
                </button>
                <button type="button" className="op" onClick={() => act('/api/求解一撮', { 目标包: '包甲' })}>
                  <span className="op-k">02</span>
                  <span className="op-t">闭包一撮</span>
                </button>
                <button type="button" className="op" onClick={() => act('/api/落入暂存')}>
                  <span className="op-k">03</span>
                  <span className="op-t">入匣暂存</span>
                </button>
                <button type="button" className="op" onClick={() => act('/api/推进解包')}>
                  <span className="op-k">04</span>
                  <span className="op-t">爬解包阶</span>
                </button>
                <button type="button" className="op primary" onClick={() => act('/api/提交装册')}>
                  <span className="op-k">05</span>
                  <span className="op-t">落册入账</span>
                </button>
                <button type="button" className="op risk" onClick={() => act('/api/半截提交')}>
                  <span className="op-k">!!</span>
                  <span className="op-t">打脏半票</span>
                </button>
              </div>

              <div className="media-panel">
                <div className="media-panel-head">
                  <h3>介质灯（同源装核对）</h3>
                  <span className="gate-tag">媒阈号 {概?.媒阈号 ?? '—'}</span>
                </div>
                <介质表 行={媒核?.行} />
                <div className="media-ops">
                  <button type="button" className="op mini" onClick={() => act('/api/介质/塞匣', { 包号: '包禁软盘' })}>
                    <span className="op-k">禁袋</span><span className="op-t">塞 media_ban 包禁软盘</span>
                  </button>
                  <button type="button" className="op mini risk" onClick={() => act('/api/推进解包', { 包号: '包禁软盘' })}>
                    <span className="op-k">推红</span><span className="op-t">诱导非白名单推进</span>
                  </button>
                  <button type="button" className="op mini" onClick={() => act('/api/介质闸/换白名单', { 前缀: ['USB', 'DVD', 'FLOP'], 注: '装情笺换白名单复测' })}>
                    <span className="op-k">换阈</span><span className="op-t">换白名单纳 FLOP</span>
                  </button>
                  <button type="button" className="op mini primary" onClick={() => act('/api/推进解包', { 包号: '包禁软盘' })}>
                    <span className="op-k">复测</span><span className="op-t">换阈后再推</span>
                  </button>
                  <button type="button" className="op mini" onClick={() => setPage('媒拒证')}>
                    <span className="op-k">读票</span><span className="op-t">看媒拒证簿</span>
                  </button>
                  <button type="button" className="op mini" onClick={() => setPage('介质闸')}>
                    <span className="op-k">世代</span><span className="op-t">导出介质闸世代</span>
                  </button>
                </div>
              </div>
            </section>
          )}

          {page === '介质闸' && (
            <section>
              <header className="stage-head">
                <h2>介质闸世代</h2>
                <p className="hint">权威轴：解包阶侧介质闸唯一拒推；媒拒证是同事务回执，不另立决策轴。世代只增不改，换白名单即拨新媒阈号。</p>
              </header>
              <div className="gate-current">
                <div className="gate-current-main">
                  <span className="gate-label">当前媒阈号</span>
                  <b>{当前闸?.闸世代号 ?? '—'}</b>
                  <span className="gate-note">{当前闸?.注 || '—'}</span>
                </div>
                <div className="prefix-chips">
                  {(当前闸?.前缀白名单 || []).map((p) => <span key={p} className="chip">{p}</span>)}
                </div>
              </div>
              <div className="ops">
                <button type="button" className="op mini" onClick={() => act('/api/介质/塞匣', { 包号: '包禁软盘' })}>
                  <span className="op-k">01</span><span className="op-t">塞匣包禁软盘</span>
                </button>
                <button type="button" className="op mini risk" onClick={() => act('/api/推进解包', { 包号: '包禁软盘' })}>
                  <span className="op-k">02</span><span className="op-t">非白名单推进看红</span>
                </button>
                <button type="button" className="op mini" onClick={() => act('/api/介质闸/换白名单', { 前缀: ['USB', 'DVD', 'FLOP'], 注: '介质闸页换白名单复测' })}>
                  <span className="op-k">03</span><span className="op-t">换白名单纳 FLOP</span>
                </button>
                <button type="button" className="op mini primary" onClick={() => act('/api/推进解包', { 包号: '包禁软盘' })}>
                  <span className="op-k">04</span><span className="op-t">换阈复测推进</span>
                </button>
                <button type="button" className="op mini" onClick={() => refresh()}>
                  <span className="op-k">05</span><span className="op-t">刷新导出世代</span>
                </button>
              </div>
              <h3 className="sub-h">世代轴（导出）</h3>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>闸世代号</th><th>前缀白名单</th><th>态</th><th>时</th><th>注</th></tr></thead>
                  <tbody>
                    {(闸册?.世代 || []).map((g) => (
                      <tr key={g.闸世代号} className={g.闸世代号 === 当前闸?.闸世代号 ? 'row-current' : ''}>
                        <td>{g.闸世代号}</td>
                        <td>{(JSON.parse(g.前缀白名单 || '[]')).join('、')}</td>
                        <td>{g.态}</td>
                        <td>{g.时}</td>
                        <td>{g.注}</td>
                      </tr>
                    ))}
                    {!闸册?.世代?.length && <tr><td colSpan={5} className="empty">暂无世代。</td></tr>}
                  </tbody>
                </table>
              </div>
              <h3 className="sub-h">媒阈号与包号同屏（介质核对同源）</h3>
              <介质表 行={媒核?.行} />
            </section>
          )}

          {LIST_MAP[page] && (
            <section>
              <header className="stage-head"><h2>{page}</h2></header>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i}>{cols.map((c) => <td key={c}>{String(r[c] ?? '')}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
                {!rows.length && <p className="empty">暂无行。</p>}
              </div>
            </section>
          )}

          {page === '装核对' && 核 && (
            <section>
              <header className="stage-head"><h2>装核对</h2></header>
              <div className={`attest ${核.核对位 === '通过' ? 'ok' : 'bad'}`}>
                <b>{核.核对位}</b>
                <span>求解齐 {核.求解齐} · 暂存在 {核.暂存在} · 装册活 {核.装册活} · 文件挂 {核.文件挂} · 介质灯 {核.介质灯}（{核.媒阈号}）</span>
              </div>
              {核.介质链ok === false && (
                <div className="chain-bad">
                  <b>介质链异常，已 fail-closed：</b>
                  {(核.介质异常 || []).map((a, i) => (
                    <span key={i} className="anom">{a.码}｜{a.包号}｜{a.说明}</span>
                  ))}
                </div>
              )}
              <h3 className="sub-h">介质核对：包号 · 媒拒证有无 · 介质码 · 阶态（解包阶主写，暂存匣/装册本旁听）</h3>
              <介质表 行={核.介质行} />
            </section>
          )}

          {msg && <p className={`toast ${bad ? 'err' : ''}`}>{msg}</p>}
        </main>
      </div>
    </div>
  )
}
