import { useEffect, useState } from 'react'
import { api } from './api'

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

export default function App() {
  const [health, setHealth] = useState(null)
  const [activities, setActivities] = useState([])
  const [summary, setSummary] = useState(null)
  const [advice, setAdvice] = useState(null)
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)

  const refresh = () => {
    api.activities().then((d) => setActivities(d.items)).catch(() => {})
    api.summary().then(setSummary).catch(() => {})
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
    } catch (e) {
      setMessage(e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-6 max-w-5xl mx-auto">
      <header className="flex items-center justify-between mb-8">
        <h1 className="text-2xl font-bold">Garmin Coach</h1>
        <div className="flex gap-3">
          <button
            onClick={doSync}
            disabled={loading}
            className="px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50"
          >
            同步 Garmin 数据
          </button>
          <button
            onClick={getAdvice}
            disabled={loading}
            className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50"
          >
            AI 训练建议
          </button>
        </div>
      </header>

      {message && (
        <div className="mb-6 p-3 rounded-lg bg-slate-800 text-sm">{message}</div>
      )}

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

      {advice && (
        <section className="mb-8 p-5 rounded-xl bg-emerald-950 border border-emerald-800">
          <h2 className="font-semibold mb-3">AI 教练建议</h2>
          <p className="whitespace-pre-wrap text-sm leading-relaxed">{advice}</p>
        </section>
      )}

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
                  <td className="p-3 text-right">
                    {a.distance_m ? `${(a.distance_m / 1000).toFixed(2)} km` : '-'}
                  </td>
                  <td className="p-3 text-right">{formatDuration(a.duration_s)}</td>
                  <td className="p-3 text-right">{formatPace(a.distance_m, a.duration_s)}</td>
                  <td className="p-3 text-right">{a.avg_hr ? Math.round(a.avg_hr) : '-'}</td>
                </tr>
              ))}
              {activities.length === 0 && (
                <tr>
                  <td colSpan={7} className="p-6 text-center text-slate-500">
                    暂无数据，点击「同步 Garmin 数据」开始
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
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
