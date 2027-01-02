const { request } = require('../../utils/request.js')
const { recoveryLineChart, recoveryStatus } = require('../../utils/chart.js')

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
    chartLegend: [],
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
      const recDays = (recovery && recovery.days) || []
      const chart = recoveryLineChart(recDays)
      this.setData({
        bound: bind.bound,
        summary,
        recovery: {
          ...recovery,
          days: (recovery && recovery.days) || [],
          today: recovery && recovery.today
            ? (() => {
                const st = recoveryStatus(recovery.today.recovery_score)
                return { ...recovery.today,
                  statusLabel: st.label, statusClass: st.cls,
                  factors: { ...recovery.today.factors,
                    rhr_delta_fmt: fmtRhrDelta(recovery.today.factors.rhr_delta) } }
              })()
            : null,
        },
        chartLegend: chart.series.map((s) => ({
          key: s.key, label: s.label, color: s.color, lastValue: s.lastValue,
        })),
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
      this.drawRecovery(recDays, recovery && recovery.today)
    }).catch((e) => {
      this.setData({ loading: false, message: e.message })
    })
  },

  // 恢复度面板 v2：评分环 + 三因子折线（canvas 2d）。测试环境无 canvas，静默跳过。
  drawRecovery(days, today) {
    if (typeof this.createSelectorQuery !== 'function') return
    const dpr = (wx && wx.getWindowInfo && wx.getWindowInfo().pixelRatio) || 2
    const query = this.createSelectorQuery()
    if (today) {
      query.select('#scoreRing').fields({ node: true, size: true }).exec((res) => {
        const r = res && res[0]
        if (!r || !r.node) return
        this.paintRing(r.node, r.width, r.height, dpr, today)
      })
    }
    if (days.length >= 3) {
      query.select('#recoveryChart').fields({ node: true, size: true }).exec((res) => {
        const r = res && res[0]
        if (!r || !r.node) return
        // 按画布实际尺寸重算几何：手机 CSS 宽 ~375，用默认 660 会整体缩到 57% 导致字号过小
        const chart = recoveryLineChart(days, { width: r.width, height: r.height })
        this.paintLines(r.node, r.width, r.height, dpr, chart)
      })
    }
  },

  // 今日评分环：底圈 + 进度弧 + 中心分数/文案
  paintRing(node, w, h, dpr, today) {
    node.width = w * dpr
    node.height = h * dpr
    const ctx = node.getContext('2d')
    ctx.scale(dpr, dpr)
    const cx = w / 2, cy = h / 2, rad = Math.min(w, h) / 2 - 8
    const colors = { good: '#34d399', fair: '#fbbf24', poor: '#f87171' }
    const color = colors[today.statusClass] || '#34d399'
    ctx.lineWidth = 9
    ctx.lineCap = 'round'
    ctx.strokeStyle = '#1e293b'
    ctx.beginPath()
    ctx.arc(cx, cy, rad, 0, Math.PI * 2)
    ctx.stroke()
    ctx.strokeStyle = color
    ctx.beginPath()
    ctx.arc(cx, cy, rad, -Math.PI / 2, -Math.PI / 2 + (today.recovery_score / 100) * Math.PI * 2)
    ctx.stroke()
    ctx.fillStyle = '#f1f5f9'
    ctx.font = 'bold 26px sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(String(today.recovery_score), cx, cy - 8)
    ctx.fillStyle = '#64748b'
    ctx.font = '11px sans-serif'
    ctx.fillText('恢复分', cx, cy + 14)
  },

  // 三因子折线：网格 + 左右轴刻度 + 三条线（缺数据断线）+ x 轴日期
  paintLines(node, w, h, dpr, chart) {
    const g = chart.geometry
    node.width = w * dpr
    node.height = h * dpr
    const ctx = node.getContext('2d')
    ctx.scale((w * dpr) / g.width, (h * dpr) / g.height)
    const { padL, padR, padT, padB, width, height } = g
    const ih = height - padT - padB

    ctx.font = '12px sans-serif'
    ctx.textBaseline = 'middle'
    // 横向网格 + 左右轴刻度
    chart.leftTicks.forEach((v) => {
      const y = padT + ih - (v / 100) * ih
      ctx.strokeStyle = '#1e293b'
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.moveTo(padL, y)
      ctx.lineTo(width - padR, y)
      ctx.stroke()
      ctx.fillStyle = '#475569'
      ctx.textAlign = 'right'
      ctx.fillText(String(v), padL - 5, y)
    })
    if (chart.rightTicks) {
      const lo = chart.rightTicks[0]
      const hi = chart.rightTicks[chart.rightTicks.length - 1]
      ctx.fillStyle = '#7f1d1d'
      ctx.textAlign = 'left'
      chart.rightTicks.forEach((v) => {
        const y = padT + ih - ((v - lo) / (hi - lo)) * ih
        ctx.fillText(String(Math.round(v)), width - padR + 5, y)
      })
    }
    // x 轴日期（今天高亮）
    ctx.font = '11px sans-serif'
    chart.xLabels.forEach((xl) => {
      ctx.fillStyle = xl.isToday ? '#34d399' : '#475569'
      ctx.textAlign = 'center'
      ctx.fillText(xl.text, xl.x, height - padB + 14)
    })
    // 三因子折线
    ctx.lineWidth = 2
    chart.series.forEach((s) => {
      ctx.strokeStyle = s.color
      ctx.lineJoin = 'round'
      let prev = null
      s.points.forEach((p) => {
        if (!p) { prev = null; return } // 缺数据断线
        ctx.beginPath()
        if (prev) { ctx.moveTo(prev[0], prev[1]); ctx.lineTo(p[0], p[1]); ctx.stroke() }
        prev = p
      })
      const last = [...s.points].reverse().find(Boolean)
      if (last) {
        ctx.fillStyle = s.color
        ctx.beginPath()
        ctx.arc(last[0], last[1], 3, 0, Math.PI * 2)
        ctx.fill()
      }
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
