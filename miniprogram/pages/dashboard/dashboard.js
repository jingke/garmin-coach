const { request } = require('../../utils/request.js')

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
    summary: null,
    lastWeek: null,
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
    ]).then(([summary, acts, daily]) => {
      const weeks = summary.weekly_volume || []
      this.setData({
        summary,
        lastWeek: weeks.length ? weeks[weeks.length - 1] : null,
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
