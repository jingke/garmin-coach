const { request } = require('../../utils/request.js')

function fmtRhrDelta(delta) {
  if (delta == null) return '-'
  return `${delta > 0 ? '+' : ''}${delta} vs 近7天`
}

function fmtPace(distanceM, durationS) {
  if (!distanceM || !durationS) return '-'
  const total = Math.round(durationS / (distanceM / 1000))
  return `${Math.floor(total / 60)}'${String(total % 60).padStart(2, '0')}"`
}

function fmtDuration(seconds) {
  if (!seconds) return '-'
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  return h > 0 ? `${h}h${m}m` : `${m}m`
}

Page({
  data: {
    bound: true,
    summary: null,
    recovery: null,
    lastWeek: null,
    weekBars: [],
    zoneWeeks: [],
    activities: [],
    dailyRows: [],
    advice: '',
    adviceDate: '',
    loading: false,
    message: '',
  },

  onShow() {
    const app = getApp()
    if (app.globalData.token) {
      this.loadAll()
    } else {
      app.ready.then(() => this.loadAll()).catch(() => {})
    }
  },

  loadAll() {
    this.setData({ loading: true, message: '' })
    Promise.all([
      request('/api/analysis/summary'),
      request('/api/activities?limit=20'),
      request('/api/daily?days=7'),
      request('/api/analysis/weekly-trend'),
      request('/api/garmin/bind'),
      request('/api/analysis/recovery'),
    ]).then(([summary, acts, daily, trend, bind, recovery]) => {
      const weeks = summary.weekly_volume || []
      const trendWeeks = (trend && trend.weeks) || []
      const maxKm = Math.max(...trendWeeks.map((w) => w.distance_km), 1)
      this.setData({
        bound: bind.bound,
        summary,
        recovery: {
          ...recovery,
          days: (recovery && recovery.days) || [],
          today: recovery && recovery.today
            ? { ...recovery.today, factors: { ...recovery.today.factors,
                rhr_delta_fmt: fmtRhrDelta(recovery.today.factors.rhr_delta) } }
            : null,
        },
        lastWeek: weeks.length ? weeks[weeks.length - 1] : null,
        weekBars: trendWeeks.map((w) => ({
          label: w.week.slice(5),
          km: w.distance_km,
          h: Math.max(4, Math.round((w.distance_km / maxKm) * 100)),
        })),
        zoneWeeks: ((trend && trend.zones) || []).map((z) => ({
          week: z.week.slice(5),
          segs: [1, 2, 3, 4, 5].map((n) => ({ pct: z.pct['Z' + n] || 0 })),
        })),
        activities: (acts.items || []).map((a) => ({
          ...a,
          date: a.start_time ? a.start_time.slice(0, 10) : '-',
          km: a.distance_m ? (a.distance_m / 1000).toFixed(2) : '-',
          dur: fmtDuration(a.duration_s),
          pace: fmtPace(a.distance_m, a.duration_s),
        })),
        dailyRows: daily.items || [],
        loading: false,
      })
    }).catch((e) => {
      this.setData({ loading: false, message: e.message })
    })
  },

  openActivity(e) {
    wx.navigateTo({ url: '/pages/activity-detail/activity-detail?id=' + e.currentTarget.dataset.id })
  },

  goBind() {
    wx.navigateTo({ url: '/pages/bind/bind' })
  },

  generateAdvice() {
    this.setData({ loading: true, message: '' })
    request('/api/coach/advice', { method: 'POST' })
      .then((r) => {
        this.setData({ advice: r.advice, adviceDate: r.date, message: '已生成并保存建议', loading: false })
      })
      .catch((e) => this.setData({ loading: false, message: e.message }))
  },

  doSync() {
    wx.showLoading({ title: '同步中…', mask: true })
    request('/api/sync', { method: 'POST' })
      .then(() => {
        wx.hideLoading()
        wx.showToast({ title: '同步完成', icon: 'success' })
        this.loadAll()
      })
      .catch((e) => {
        wx.hideLoading()
        this.setData({ message: e.message })
      })
  },
})

module.exports = { fmtRhrDelta }
