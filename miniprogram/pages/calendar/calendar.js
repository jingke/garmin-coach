const { request } = require('../../utils/request.js')

// ISO 8601 周数（周四落在哪一年即算哪一年的第几周），与 Web 版同算法
function isoWeek(date) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()))
  const day = d.getUTCDay() || 7
  d.setUTCDate(d.getUTCDate() + 4 - day)
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1))
  return Math.ceil((((d - yearStart) / 86400000) + 1) / 7)
}

const pad = (n) => String(n).padStart(2, '0')

// 周报分享卡文案组装（纯函数，node 可测）；结构化数据来自 /api/analysis/weekly-report
function buildShareLines(r) {
  if (!r || (!r.activity_count && !r.avg_sleep_score)) {
    return ['本周暂无训练数据', '先同步 Garmin，去跑一次吧']
  }
  const lines = [`近 7 天 ${r.activity_count} 次活动`]
  if (r.distance_km) lines.push(`总距离 ${r.distance_km} km`)
  if (r.duration_h) lines.push(`总时长 ${r.duration_h} 小时`)
  const pace = (r.pace_trend && r.pace_trend.length)
    ? r.pace_trend[r.pace_trend.length - 1].avg_pace : null
  if (pace) lines.push(`平均配速 ${pace}`)
  if (r.avg_sleep_score) lines.push(`平均睡眠 ${r.avg_sleep_score} 分`)
  if (r.avg_rpe) lines.push(`平均 RPE ${r.avg_rpe}`)
  if (r.prev_distance_km) {
    const pct = Math.round((r.distance_km - r.prev_distance_km) / r.prev_distance_km * 100)
    lines.push(`跑量环比 ${pct > 0 ? '+' : ''}${pct}%`)
  }
  return lines
}

function buildShareText(r) {
  return buildShareLines(r).join(' · ')
}

// 四期：训练课表展示格式化（纯函数，node 可测）
const PLAN_TYPE_LABELS = {
  easy: '轻松跑', tempo: '节奏跑', interval: '间歇',
  long: '长距离', rest: '休息', cross: '交叉训练',
}
const PLAN_WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六']

function decoratePlan(plan) {
  if (!plan) return null
  return plan.map((item) => ({
    ...item,
    label: `${item.date.slice(5)} 周${PLAN_WEEKDAYS[new Date(`${item.date}T00:00:00`).getDay()]}`,
    typeLabel: PLAN_TYPE_LABELS[item.type] || item.type,
    distText: item.distance_km ? `${item.distance_km} km` : '-',
  }))
}

Page({
  data: {
    year: 0,
    month: 0,
    weeks: [], // [{ weekNum, days: [{d,dateStr,hasAdvice,isToday} | null] }]
    popup: null,
    shareImage: '',
    loading: false,
    message: '',
    plan: null,        // 四期：本周课表（decoratePlan 格式化后）
    planAdvice: '',    // LLM 未输出 JSON 时的降级文本建议
    planLoading: false,
  },

  onShow() {
    if (!this.data.year) {
      const now = new Date()
      this.setData({ year: now.getFullYear(), month: now.getMonth() + 1 })
    }
    this.refresh()
    this.loadPlan()
  },

  refresh() {
    const app = getApp()
    const load = () => {
      const monthStr = `${this.data.year}-${pad(this.data.month)}`
      request(`/api/coach/advice/calendar?month=${monthStr}`)
        .then((r) => this.buildGrid(r.dates || []))
        .catch((e) => this.setData({ message: e.message }))
    }
    if (app.globalData.token) load()
    else app.ready.then(load).catch(() => {})
  },

  buildGrid(adviceDates) {
    const { year, month } = this.data
    const firstDay = new Date(year, month - 1, 1)
    const daysInMonth = new Date(year, month, 0).getDate()
    const cells = []
    for (let i = 0; i < firstDay.getDay(); i++) cells.push(null)
    for (let d = 1; d <= daysInMonth; d++) cells.push(d)
    while (cells.length % 7) cells.push(null)

    const now = new Date()
    const todayStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`

    // 周数以该行的周一为准（ISO 周以周四归年）；周一恒在第 1 列，
    // 其日期 = 2 - 1号星期（周日开头时为 -5，即上月日期），JS Date 自动处理跨月
    const monday0 = firstDay.getDay() === 0 ? -5 : 2 - firstDay.getDay()

    const weeks = []
    for (let i = 0; i < cells.length; i += 7) {
      const row = cells.slice(i, i + 7)
      const firstDom = row.find((d) => d !== null)
      weeks.push({
        weekNum: firstDom ? isoWeek(new Date(year, month - 1, monday0 + i)) : '',
        days: row.map((d) => {
          if (!d) return null
          const dateStr = `${year}-${pad(month)}-${pad(d)}`
          return { d, dateStr, hasAdvice: adviceDates.includes(dateStr), isToday: dateStr === todayStr }
        }),
      })
    }
    this.setData({ weeks })
  },

  shiftMonth(e) {
    let { year, month } = this.data
    month += Number(e.currentTarget.dataset.delta)
    if (month < 1) { month = 12; year -= 1 }
    if (month > 12) { month = 1; year += 1 }
    this.setData({ year, month, popup: null })
    this.refresh()
  },

  onDayTap(e) {
    const { date, hasAdvice } = e.currentTarget.dataset
    if (!hasAdvice) {
      wx.showToast({ title: '暂无建议', icon: 'none' })
      return
    }
    request(`/api/coach/advice?date=${date}`)
      .then((r) => this.setData({ popup: r }))
      .catch((e) => this.setData({ message: e.message }))
  },

  closePopup() {
    this.setData({ popup: null })
  },

  // ---- 周报分享卡（三期）：canvas 2d 绘制，保存相册 + 转发 ----

  buildShareCard() {
    this.setData({ loading: true, message: '' })
    request('/api/analysis/weekly-report')
      .then((r) => this.drawShareCard(r))
      .catch((e) => this.setData({ loading: false, message: e.message }))
  },

  drawShareCard(report) {
    wx.createSelectorQuery()
      .select('#shareCanvas')
      .fields({ node: true, size: true })
      .exec((res) => {
        this.setData({ loading: false })
        const canvas = res && res[0] && res[0].node
        if (!canvas) {
          this.setData({ message: '画布初始化失败' })
          return
        }
        const ctx = canvas.getContext('2d')
        const dpr = 2
        const W = res[0].width, H = res[0].height
        canvas.width = W * dpr
        canvas.height = H * dpr
        ctx.scale(dpr, dpr)

        ctx.fillStyle = '#0f172a'
        ctx.fillRect(0, 0, W, H)
        ctx.fillStyle = '#f8fafc'
        ctx.font = 'bold 20px sans-serif'
        ctx.fillText('Garmin Coach 训练周报', 24, 42)
        ctx.font = '12px sans-serif'
        ctx.fillStyle = '#94a3b8'
        ctx.fillText(`统计区间 ${report.week_start || ''} 起近 7 天`, 24, 66)
        ctx.fillStyle = '#e2e8f0'
        ctx.font = '14px sans-serif'
        buildShareLines(report).forEach((line, i) => {
          ctx.fillText(line, 24, 104 + i * 30)
        })
        ctx.font = '11px sans-serif'
        ctx.fillStyle = '#64748b'
        ctx.fillText('—— 来自 Garmin Coach', 24, H - 20)

        wx.canvasToTempFilePath({
          canvas,
          success: (r2) => this.setData({ shareImage: r2.tempFilePath }),
          fail: () => this.setData({ message: '生成分享卡失败' }),
        })
      })
  },

  saveShareCard() {
    if (!this.data.shareImage) return
    wx.saveImageToPhotosAlbum({
      filePath: this.data.shareImage,
      success: () => wx.showToast({ title: '已保存到相册', icon: 'success' }),
      fail: () => wx.showToast({ title: '保存失败，请检查相册权限', icon: 'none' }),
    })
  },

  closeShare() {
    this.setData({ shareImage: '' })
  },

  onShareAppMessage() {
    // 已生成分享卡时转发卡片图，否则默认分享小程序
    if (this.data.shareImage) {
      return { title: '我的训练周报', imageUrl: this.data.shareImage }
    }
    return { title: 'Garmin Coach 训练日历' }
  },

  // 阻止点弹层内容误触关闭
  noop() {},

  // ---- 四期：训练课表 ----

  loadPlan() {
    const app = getApp()
    const now = new Date()
    const todayStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
    const load = () => request(`/api/coach/plan?week=${todayStr}`)
      .then((r) => this.setData({ plan: decoratePlan(r.plan) }))
      .catch(() => {}) // 课表是增强功能，失败不打扰日历主流程
    if (app.globalData.token) load()
    else app.ready.then(load).catch(() => {})
  },

  generatePlan() {
    this.setData({ planLoading: true, message: '' })
    request('/api/coach/plan', { method: 'POST' })
      .then((r) => {
        this.setData({
          plan: decoratePlan(r.plan),
          planAdvice: r.plan ? '' : (r.advice || ''),
          planLoading: false,
        })
        wx.showToast({ title: r.plan ? '课表已生成' : '已降级为文本建议', icon: 'none' })
      })
      .catch((e) => this.setData({ planLoading: false, message: e.message }))
  },

  markPlanItem(e) {
    const { date, status } = e.currentTarget.dataset
    request('/api/coach/plan/item', { method: 'PATCH', data: { date, status } })
      .then((r) => this.setData({ plan: decoratePlan(r.plan) }))
      .catch((err) => this.setData({ message: err.message }))
  },

  generateAdvice() {
    this.setData({ loading: true, message: '' })
    request('/api/coach/advice', { method: 'POST' })
      .then((r) => {
        this.setData({ loading: false })
        wx.showToast({ title: '已生成并保存', icon: 'success' })
        this.refresh()
        this.setData({ popup: { date: r.date, advice: r.advice, updated_at: r.updated_at } })
      })
      .catch((e) => this.setData({ loading: false, message: e.message }))
  },
})

module.exports = { buildShareLines, buildShareText, decoratePlan }
