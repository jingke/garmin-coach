import { useEffect, useRef, useState } from 'react'
import { api, exportUrl } from './api'

function formatDuration(seconds) {
  if (!seconds) return '-'
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  return h > 0 ? `${h}h${m}m` : `${m}m`
}

function formatPace(distanceM, durationS) {
  if (!distanceM || !durationS) return '-'
  const pace = durationS / (distanceM / 1000)
  const total = Math.round(pace)
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}'${String(s).padStart(2, '0')}"`
}

// ISO 8601 周数（周四落在哪一年即算哪一年的第几周）
function isoWeek(date) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()))
  const day = d.getUTCDay() || 7
  d.setUTCDate(d.getUTCDate() + 4 - day)
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1))
  return Math.ceil((((d - yearStart) / 86400000) + 1) / 7)
}

export default function App() {
  const [tab, setTab] = useState('dashboard') // 'dashboard' | 'calendar'
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-6 max-w-5xl mx-auto">
      <header className="flex items-center justify-between mb-8">
        <h1 className="text-2xl font-bold">Garmin Coach</h1>
        <div className="flex gap-3">
          <button
            onClick={() => setTab('dashboard')}
            className={`px-4 py-2 rounded-lg ${tab === 'dashboard' ? 'bg-sky-600' : 'bg-slate-800 hover:bg-slate-700'}`}
          >
            仪表盘
          </button>
          <button
            onClick={() => setTab('calendar')}
            className={`px-4 py-2 rounded-lg ${tab === 'calendar' ? 'bg-sky-600' : 'bg-slate-800 hover:bg-slate-700'}`}
          >
            建议日历
          </button>
        </div>
      </header>
      {tab === 'dashboard' ? <Dashboard /> : <CalendarView />}
    </div>
  )
}

/* ============ 仪表盘（原有内容） ============ */
function Dashboard() {
  const [health, setHealth] = useState(null)
  const [activities, setActivities] = useState([])
  const [summary, setSummary] = useState(null)
  const [recovery, setRecovery] = useState(null)
  const [advice, setAdvice] = useState(null)
  const [adviceDate, setAdviceDate] = useState(null)
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)

  const refresh = () => {
    api.activities().then((d) => setActivities(d.items)).catch(() => {})
    api.summary().then(setSummary).catch(() => {})
    api.recovery().then(setRecovery).catch(() => {})
  }

  useEffect(() => {
    api.health().then(setHealth).catch(() => setMessage('后端未启动'))
    refresh()
  }, [])

  const doSync = async () => {
    setLoading(true)
    setMessage('')
    try {
      const r = await api.sync()
      setMessage(`同步完成：${r.activities_synced} 条活动，${r.daily_synced} 天健康数据`)
      refresh()
    } catch (e) {
      setMessage(e.message)
    } finally {
      setLoading(false)
    }
  }

  const getAdvice = async () => {
    setLoading(true)
    setAdvice(null)
    setMessage('')
    try {
      const r = await api.advice()
      setAdvice(r.advice)
      setAdviceDate(r.date)
    } catch (e) {
      setMessage(e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <div className="mb-6 flex gap-3">
        <button onClick={doSync} disabled={loading}
          className="px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50">
          同步 Garmin 数据
        </button>
        <button onClick={getAdvice} disabled={loading}
          className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50">
          AI 训练建议
        </button>
      </div>

      {message && <div className="mb-6 p-3 rounded-lg bg-slate-800 text-sm">{message}</div>}

      {health && (
        <p className="mb-6 text-sm text-slate-400">
          上次同步：{health.last_sync || '从未'} ·
          AI 教练：{health.llm_configured ? '已配置' : '未配置（在 backend/.env 填 LLM_API_KEY）'}
        </p>
      )}

      {summary && (
        <section className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
          <StatCard label="活动总数" value={summary.activity_count} />
          <StatCard label="总距离" value={`${summary.total_distance_km} km`} />
          <StatCard label="平均静息心率" value={summary.avg_resting_hr ?? '-'} />
          <StatCard label="平均睡眠分" value={summary.avg_sleep_score ?? '-'} />
        </section>
      )}

      {recovery && <RecoverySection recovery={recovery} />}

      {advice && (
        <section className="mb-8 p-5 rounded-xl bg-emerald-950 border border-emerald-800">
          <h2 className="font-semibold mb-3">AI 教练建议{adviceDate ? ` · ${adviceDate}` : ''}</h2>
          <p className="whitespace-pre-wrap text-sm leading-relaxed">{advice}</p>
          {adviceDate && (
            <p className="mt-3 text-xs text-emerald-400">已保存 · 可在「建议日历」中回看</p>
          )}
        </section>
      )}

      <CoachChat llmConfigured={health?.llm_configured} />

      <section className="mb-8">
        <h2 className="font-semibold mb-3">导出数据</h2>
        <div className="flex gap-3 text-sm">
          <a href={exportUrl('activities')} download className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700">
            活动 CSV
          </a>
          <a href={exportUrl('daily')} download className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700">
            日汇总 CSV
          </a>
          <a href={exportUrl('activities', 'json')} download className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700">
            活动 JSON
          </a>
          <a href={exportUrl('daily', 'json')} download className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700">
            日汇总 JSON
          </a>
        </div>
        <p className="mt-2 text-xs text-slate-500">导出当前账号全部展示口径数据，不含原始轨迹与睡眠明细。</p>
      </section>

      <section>
        <h2 className="font-semibold mb-3">最近活动</h2>
        <div className="overflow-x-auto rounded-xl border border-slate-800">
          <table className="w-full text-sm">
            <thead className="bg-slate-900 text-slate-400">
              <tr>
                <th className="text-left p-3">时间</th>
                <th className="text-left p-3">名称</th>
                <th className="text-left p-3">类型</th>
                <th className="text-right p-3">距离</th>
                <th className="text-right p-3">时长</th>
                <th className="text-right p-3">配速</th>
                <th className="text-right p-3">平均心率</th>
              </tr>
            </thead>
            <tbody>
              {activities.map((a) => (
                <tr key={a.activity_id} className="border-t border-slate-800">
                  <td className="p-3">{a.start_time}</td>
                  <td className="p-3">{a.name}</td>
                  <td className="p-3 text-slate-400">{a.sport}</td>
                  <td className="p-3 text-right">{a.distance_m ? `${(a.distance_m / 1000).toFixed(2)} km` : '-'}</td>
                  <td className="p-3 text-right">{formatDuration(a.duration_s)}</td>
                  <td className="p-3 text-right">{formatPace(a.distance_m, a.duration_s)}</td>
                  <td className="p-3 text-right">{a.avg_hr ? Math.round(a.avg_hr) : '-'}</td>
                </tr>
              ))}
              {activities.length === 0 && (
                <tr><td colSpan={7} className="p-6 text-center text-slate-500">暂无数据，点击「同步 Garmin 数据」开始</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

/* ============ 教练追问对话（五期） ============ */
function CoachChat({ llmConfigured }) {
  const [history, setHistory] = useState([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const bottomRef = useRef(null)
  const inflightRef = useRef(false) // 同步防重：闭包竞态下同 tick 连击只发一次

  useEffect(() => {
    api.chatHistory(50)
      .then((r) => setHistory(Array.isArray(r.items) ? r.items : []))
      .catch(() => {}) // 后端未升级等场景静默
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [history])

  const send = async () => {
    const msg = input.trim()
    if (!msg || inflightRef.current) return
    inflightRef.current = true
    setSending(true)
    setError('')
    setHistory((h) => [...h, { role: 'user', content: msg }])
    setInput('')
    try {
      const r = await api.sendChat(msg)
      setHistory((h) => [...h, { role: 'assistant', content: r.reply }])
    } catch (e) {
      setError(e.message)
      // 失败重拉服务端历史，避免乐观插入与已落库状态脱节
      api.chatHistory(50)
        .then((r) => setHistory(Array.isArray(r.items) ? r.items : []))
        .catch(() => {})
    } finally {
      inflightRef.current = false
      setSending(false)
    }
  }

  const clear = async () => {
    if (!window.confirm('确定清空与教练的全部对话记录？')) return
    try {
      await api.clearChat()
      setHistory([])
      setError('')
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <section className="mb-8 p-5 rounded-xl bg-slate-900 border border-slate-800">
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">追问教练</h2>
        {history.length > 0 && (
          <button onClick={clear} className="text-xs text-slate-400 hover:text-red-400">
            清空对话
          </button>
        )}
      </div>

      {history.length > 0 && (
        <div className="mb-3 max-h-80 overflow-y-auto space-y-2 pr-1">
          {history.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-[80%] px-3 py-2 rounded-lg text-sm whitespace-pre-wrap leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-sky-600 text-white'
                    : 'bg-slate-800 text-slate-100'
                }`}
              >
                {m.content}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      )}

      {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

      {llmConfigured === false ? (
        <p className="text-xs text-slate-500">
          AI 教练未配置（在 backend/.env 填 LLM_API_KEY 后可用）
        </p>
      ) : (
        <div className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && send()}
            placeholder="例如：为什么这周要减量？"
            maxLength={2000}
            disabled={sending}
            className="flex-1 px-3 py-2 rounded-lg bg-slate-800 text-sm outline-none focus:ring-1 ring-sky-500 disabled:opacity-50"
          />
          <button
            onClick={send}
            disabled={sending || !input.trim()}
            className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-sm disabled:opacity-50"
          >
            {sending ? '发送中…' : '发送'}
          </button>
        </div>
      )}
    </section>
  )
}

/* ============ 本周训练课表（四期） ============ */
const PLAN_TYPE_LABELS = {
  easy: '轻松跑', tempo: '节奏跑', interval: '间歇',
  long: '长距离', rest: '休息', cross: '交叉训练',
}
const PLAN_WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

function localToday() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function WeekPlan() {
  const [plan, setPlan] = useState(null)
  const [adviceFallback, setAdviceFallback] = useState(null)
  const [llmReady, setLlmReady] = useState(true)
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState('')

  const load = async () => {
    try {
      const [health, r] = await Promise.all([api.health(), api.getPlan(localToday())])
      setLlmReady(health.llm_configured)
      setPlan(r.plan)
    } catch (e) {
      setMessage(e.message)
    }
  }

  useEffect(() => { load() }, [])

  const generate = async () => {
    setLoading(true)
    setMessage('')
    try {
      const r = await api.genPlan()
      setPlan(r.plan)
      setAdviceFallback(r.advice)
      if (r.advice) setMessage('LLM 未输出标准课表，已降级为文本建议')
    } catch (e) {
      setMessage(e.message)
    } finally {
      setLoading(false)
    }
  }

  const mark = async (item, status) => {
    if (item.status === status) return
    try {
      const r = await api.patchPlanItem(item.date, status)
      setPlan(r.plan)
    } catch (e) {
      setMessage(e.message)
    }
  }

  return (
    <div className="mb-6 p-4 rounded-xl bg-slate-900 border border-slate-800">
      <div className="flex items-center justify-between mb-3">
        <h3 className="font-semibold">本周课表</h3>
        <button onClick={generate} disabled={loading || !llmReady}
          title={llmReady ? '' : '未配置 LLM_API_KEY'}
          className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-sm">
          {loading ? '生成中…' : plan ? '重新生成' : '生成本周计划'}
        </button>
      </div>
      {message && <div className="mb-3 p-2 rounded-lg bg-slate-800 text-xs">{message}</div>}
      {!plan && !adviceFallback && (
        <p className="text-sm text-slate-400">
          {llmReady ? '还没有课表，点击生成未来 7 天训练计划' : '未配置 LLM，无法生成课表'}
        </p>
      )}
      {adviceFallback && <p className="whitespace-pre-wrap text-sm leading-relaxed">{adviceFallback}</p>}
      {plan && (
        <ul className="space-y-1.5">
          {plan.map((item) => {
            const d = new Date(`${item.date}T00:00:00`)
            const label = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${PLAN_WEEKDAYS[d.getDay()]}`
            return (
              <li key={item.date}
                className={`flex items-center gap-3 text-sm rounded-lg px-2 py-1.5 bg-slate-800/60 ${
                  item.status === 'done' ? 'line-through opacity-50' : ''}${
                  item.status === 'skipped' ? 'opacity-40' : ''}`}>
                <span className="w-20 shrink-0 text-slate-400">{label}</span>
                <span className="w-14 shrink-0 font-medium">{PLAN_TYPE_LABELS[item.type] || item.type}</span>
                <span className="w-16 shrink-0">{item.distance_km ? `${item.distance_km} km` : '-'}</span>
                <span className="flex-1 truncate text-slate-400">{[item.pace, item.note].filter(Boolean).join(' · ')}</span>
                <button onClick={() => mark(item, 'done')}
                  className={`px-2 py-0.5 rounded text-xs ${item.status === 'done' ? 'bg-emerald-600' : 'bg-slate-700 hover:bg-slate-600'}`}>完成</button>
                <button onClick={() => mark(item, 'skipped')}
                  className={`px-2 py-0.5 rounded text-xs ${item.status === 'skipped' ? 'bg-amber-600' : 'bg-slate-700 hover:bg-slate-600'}`}>跳过</button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/* ============ 建议日历 ============ */
function CalendarView() {
  const [cursor, setCursor] = useState(() => {
    const d = new Date()
    return { year: d.getFullYear(), month: d.getMonth() + 1 }
  })
  const [adviceDates, setAdviceDates] = useState([])
  const [selected, setSelected] = useState(null)
  const [adviceMap, setAdviceMap] = useState({}) // date -> { date, advice, summary, updated_at }
  const [popup, setPopup] = useState(null) // 悬浮卡片 { date, advice, summary, updated_at }
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState('')

  const monthStr = `${cursor.year}-${String(cursor.month).padStart(2, '0')}`

  useEffect(() => {
    api.adviceCalendar(monthStr).then(async (r) => {
      setAdviceDates(r.dates)
      const entries = await Promise.all(
        r.dates.map((d) => api.adviceByDate(d).then((a) => [d, a]).catch(() => null))
      )
      setAdviceMap(Object.fromEntries(entries.filter(Boolean)))
    }).catch(() => { setAdviceDates([]); setAdviceMap({}) })
  }, [monthStr])

  const shiftMonth = (delta) => {
    let m = cursor.month + delta
    let y = cursor.year
    if (m < 1) { m = 12; y -= 1 }
    if (m > 12) { m = 1; y += 1 }
    setCursor({ year: y, month: m })
    setSelected(null)
    setPopup(null)
  }

  const showPopup = (dateStr, el) => {
    const rec = adviceMap[dateStr]
    if (!rec) return
    setPopup(rec)
  }

  const selectDate = (dateStr) => {
    setSelected(dateStr)
    showPopup(dateStr)
  }

  const generateAdvice = async () => {
    setLoading(true)
    setMessage('')
    try {
      const r = await api.advice()
      const today = new Date().toISOString().slice(0, 10)
      setAdviceDates((prev) => (prev.includes(today) ? prev : [...prev, today]))
      setAdviceMap((prev) => ({ ...prev, [today]: { date: today, advice: r.advice, summary: r.summary, updated_at: r.updated_at } }))
      setSelected(today)
      setMessage('已生成并保存建议（同一天重复生成会覆盖旧记录）')
    } catch (e) {
      setMessage(e.message)
    } finally {
      setLoading(false)
    }
  }

  // 构建月历网格
  const firstDay = new Date(cursor.year, cursor.month - 1, 1)
  const startWeekday = firstDay.getDay() // 0=Sun
  const daysInMonth = new Date(cursor.year, cursor.month, 0).getDate()
  const cells = []
  for (let i = 0; i < startWeekday; i++) cells.push(null)
  for (let d = 1; d <= daysInMonth; d++) cells.push(d)
  while (cells.length % 7 !== 0) cells.push(null)
  const weeks = []
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7))

  const weekdays = ['日', '一', '二', '三', '四', '五', '六']

  return (
    <>
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <button onClick={() => shiftMonth(-1)} className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700">‹ 上月</button>
          <h2 className="text-xl font-semibold">{cursor.year} 年 {cursor.month} 月</h2>
          <button onClick={() => shiftMonth(1)} className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700">下月 ›</button>
        </div>
        <div className="flex gap-2">
          <button onClick={generateAdvice} disabled={loading}
            className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50">
            生成建议
          </button>
        </div>
      </div>

      {message && <div className="mb-4 p-3 rounded-lg bg-slate-800 text-sm">{message}</div>}

      <WeekPlan />

      <div onMouseLeave={() => setPopup(null)}>
        {/* 日历网格 */}
        <div>
          <div className="grid grid-cols-[2.25rem_repeat(7,1fr)] gap-1.5 mb-1.5">
            <div />
            {weekdays.map((w) => (
              <div key={w} className="text-center text-xs text-slate-500 font-semibold py-1">{w}</div>
            ))}
          </div>
          {weeks.map((week, wi) => {
            const firstDom = week.find((d) => d !== null)
            // 周数按该行周一计算（周日开头的月份周一日期为 -5，Date 自动处理跨月）
            const mondayDate = firstDay.getDay() === 0 ? -5 : 2 - firstDay.getDay()
            const weekNum = firstDom
              ? isoWeek(new Date(cursor.year, cursor.month - 1, mondayDate + wi * 7))
              : null
            return (
              <div key={wi} className="grid grid-cols-[2.25rem_repeat(7,1fr)] gap-1.5 mb-1.5 last:mb-0">
                <div className="flex items-center justify-center text-xs text-slate-500">{weekNum ? `W${weekNum}` : ''}</div>
                {week.map((d, i) => {
                  if (!d) return <div key={i} className="aspect-square" />
                  const dateStr = `${cursor.year}-${String(cursor.month).padStart(2, '0')}-${String(d).padStart(2, '0')}`
                  const hasAdvice = adviceDates.includes(dateStr)
                  const isSelected = selected === dateStr
                  return (
                    <button
                      key={i}
                      onClick={() => selectDate(dateStr)}
                      onMouseEnter={() => hasAdvice && showPopup(dateStr)}
                      className={`aspect-square rounded-lg flex flex-col items-center justify-center text-sm border transition-colors ${
                        isSelected
                          ? 'bg-emerald-600 border-emerald-500 text-white'
                          : hasAdvice
                          ? 'bg-emerald-900/40 border-emerald-700 hover:bg-emerald-800/60'
                          : 'bg-slate-900 border-slate-800 hover:bg-slate-800'
                      }`}
                    >
                      <span>{d}</span>
                      {hasAdvice && <span className={`w-1.5 h-1.5 rounded-full mt-1 ${isSelected ? 'bg-white' : 'bg-emerald-400'}`} />}
                    </button>
                  )
                })}
              </div>
            )
          })}
        </div>

        {/* AI 建议悬浮卡片 */}
        {popup && (
          <div
            key={popup.date}
            onMouseLeave={() => setPopup(null)}
            className="advice-popup-in fixed z-50 left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-4/5 max-w-3xl max-h-[70vh] overflow-y-auto overscroll-contain p-6 rounded-xl bg-emerald-950/95 backdrop-blur-sm border border-emerald-800 shadow-2xl"
          >
            <div className="text-xs text-emerald-400 mb-3">
              {popup.date}
              {popup.updated_at && <span className="text-emerald-600"> · 更新于 {popup.updated_at}</span>}
            </div>
            <p className="whitespace-pre-wrap text-base leading-relaxed">{popup.advice}</p>
          </div>
        )}
      </div>
    </>
  )
}

function StatCard({ label, value }) {
  return (
    <div className="p-4 rounded-xl bg-slate-900 border border-slate-800">
      <div className="text-xs text-slate-400 mb-1">{label}</div>
      <div className="text-xl font-semibold">{value}</div>
    </div>
  )
}

/* ============ 恢复度（三期）：今日评分卡 + 14 天趋势折线 ============ */

const RECOVERY_LINES = [
  { key: 'sleep_score', label: '睡眠', color: '#34d399' },
  { key: 'stress_avg', label: '压力', color: '#a78bfa' },
  { key: 'resting_hr', label: '静息心率', color: '#f87171' },
]

const RECOVERY_STATUS = [
  { min: 75, label: '恢复良好', cls: 'text-emerald-400' },
  { min: 50, label: '恢复一般', cls: 'text-amber-400' },
  { min: 0, label: '恢复欠佳', cls: 'text-red-400' },
]

function recoveryStatusOf(score) {
  return RECOVERY_STATUS.find((s) => score >= s.min)
}

// 恢复度面板 v2：评分环（SVG）+ 三因子折线（睡眠/压力左轴 0-100，RHR 右轴自动）
function RecoverySection({ recovery }) {
  const { today, days } = recovery
  const hasData = days.length > 0 && days.some((d) =>
    RECOVERY_LINES.some((l) => d[l.key] != null))

  if (!hasData) {
    return (
      <section className="mb-8 p-5 rounded-xl bg-slate-900 border border-slate-800">
        <h2 className="font-semibold mb-2">恢复度</h2>
        <p className="text-sm text-slate-500">暂无恢复数据，同步 Garmin 后这里会展示睡眠、静息心率与压力趋势</p>
      </section>
    )
  }

  const st = today ? recoveryStatusOf(today.recovery_score) : null

  return (
    <section className="mb-8 p-5 rounded-xl bg-slate-900 border border-slate-800">
      <h2 className="font-semibold mb-3">恢复度</h2>
      {today && st && (
        <div className="flex items-center gap-6 mb-5">
          <ScoreRing score={today.recovery_score} statusCls={st.cls} />
          <div>
            <div className={`text-xl font-bold ${st.cls}`}>{st.label}</div>
            <div className="text-xs text-slate-400 mt-1 leading-relaxed">
              睡眠 {today.factors.sleep ?? '-'} 分 · 静息心率{' '}
              {today.factors.rhr_delta == null
                ? '-'
                : `${today.factors.rhr_delta > 0 ? '+' : ''}${today.factors.rhr_delta} vs 近7天`}{' '}
              · 压力 {today.factors.stress ?? '-'}
            </div>
            {today.partial && (
              <div className="text-xs text-amber-400 mt-1">部分数据缺失，评分为估算</div>
            )}
          </div>
        </div>
      )}
      {days.length >= 3 ? <RecoveryChart days={days} /> : (
        <p className="text-xs text-slate-500">趋势折线需至少 3 天数据（当前 {days.length} 天）</p>
      )}
    </section>
  )
}

function ScoreRing({ score, statusCls }) {
  const R = 34, C = 2 * Math.PI * R
  const color = statusCls.includes('emerald') ? '#34d399'
    : statusCls.includes('amber') ? '#fbbf24' : '#f87171'
  return (
    <svg width="84" height="84" viewBox="0 0 84 84" role="img" aria-label={`恢复分 ${score}`}>
      <circle cx="42" cy="42" r={R} fill="none" stroke="#1e293b" strokeWidth="7" />
      <circle cx="42" cy="42" r={R} fill="none" stroke={color} strokeWidth="7"
        strokeLinecap="round" strokeDasharray={`${(score / 100) * C} ${C}`}
        transform="rotate(-90 42 42)" />
      <text x="42" y="40" textAnchor="middle" fill="#f1f5f9"
        fontSize="20" fontWeight="bold">{score}</text>
      <text x="42" y="55" textAnchor="middle" fill="#64748b" fontSize="9">恢复分</text>
    </svg>
  )
}

// 轻量自绘折线（数据点少，不引图表库）；缺数据断线，按连续分段绘制
function RecoveryChart({ days }) {
  const W = 660, H = 260, PAD_L = 40, PAD_R = 40, PAD_T = 24, PAD_B = 28
  const slice = days.slice(-14)
  const n = slice.length
  const ih = H - PAD_T - PAD_B
  const xAt = (i) => (n <= 1 ? PAD_L + (W - PAD_L - PAD_R) / 2
    : PAD_L + (i / (n - 1)) * (W - PAD_L - PAD_R))
  const yAtLeft = (v) => PAD_T + ih - (Math.max(0, Math.min(100, v)) / 100) * ih

  const rhrVals = slice.map((d) => d.resting_hr).filter((v) => v != null)
  const rhrLo = rhrVals.length ? Math.floor(Math.min(...rhrVals) - 5) : 0
  const rhrHi = rhrVals.length ? Math.ceil(Math.max(...rhrVals) + 5) : 1
  const yAtRight = (v) => PAD_T + ih - ((v - rhrLo) / (rhrHi - rhrLo || 1)) * ih

  const segsOf = (key) => {
    const segs = []
    let cur = []
    slice.forEach((d, i) => {
      const v = d[key]
      if (v == null) {
        if (cur.length) segs.push(cur)
        cur = []
        return
      }
      const y = key === 'resting_hr' ? yAtRight(v) : yAtLeft(v)
      cur.push(`${xAt(i).toFixed(1)},${y.toFixed(1)}`)
    })
    if (cur.length) segs.push(cur)
    return segs
  }

  const visible = RECOVERY_LINES.filter((l) => slice.some((d) => d[l.key] != null))

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img">
        {[0, 25, 50, 75, 100].map((v) => {
          const y = yAtLeft(v)
          return (
            <g key={v}>
              <line x1={PAD_L} y1={y} x2={W - PAD_R} y2={y} stroke="#1e293b" />
              <text x={PAD_L - 5} y={y} textAnchor="end" dominantBaseline="middle"
                fill="#475569" fontSize="10">{v}</text>
            </g>
          )
        })}
        {rhrVals.length > 0 && (
          <text x={W - PAD_R + 5} y={yAtRight(rhrLo)} dominantBaseline="middle"
            fill="#f87171" fontSize="10">{rhrLo}</text>
        )}
        {rhrVals.length > 0 && (
          <text x={W - PAD_R + 5} y={yAtRight(rhrHi)} dominantBaseline="middle"
            fill="#f87171" fontSize="10">{rhrHi}</text>
        )}
        {slice.map((d, i) => (
          <text key={d.date} x={xAt(i)} y={H - PAD_B + 12} textAnchor="middle"
            fill={i === n - 1 ? '#34d399' : '#475569'} fontSize="10">
            {(d.date || '').slice(5)}
          </text>
        ))}
        {visible.map((line) =>
          segsOf(line.key).map((pts, si) => (
            <polyline key={`${line.key}-${si}`} points={pts.join(' ')} fill="none"
              stroke={line.color} strokeWidth="2" strokeLinejoin="round" />
          ))
        )}
        {visible.map((line) => {
          const lastIdx = (() => {
            for (let i = slice.length - 1; i >= 0; i--) {
              if (slice[i][line.key] != null) return i
            }
            return -1
          })()
          if (lastIdx < 0) return null
          const v = slice[lastIdx][line.key]
          const y = line.key === 'resting_hr' ? yAtRight(v) : yAtLeft(v)
          return <circle key={line.key} cx={xAt(lastIdx)} cy={y} r="3" fill={line.color} />
        })}
      </svg>
      <div className="flex gap-4 mt-2">
        {visible.map((line) => {
          let last = null
          for (let i = slice.length - 1; i >= 0; i--) {
            if (slice[i][line.key] != null) { last = slice[i][line.key]; break }
          }
          return (
            <span key={line.key} className="text-xs text-slate-400 flex items-center gap-1">
              <span className="inline-block w-2.5 h-0.5" style={{ background: line.color }} />
              {line.label}
              {last != null && <span className="text-slate-200 font-semibold">{last}</span>}
            </span>
          )
        })}
      </div>
    </div>
  )
}
