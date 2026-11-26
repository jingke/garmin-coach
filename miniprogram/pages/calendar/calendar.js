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

Page({
  data: {
    year: 0,
    month: 0,
    weeks: [], // [{ weekNum, days: [{d,dateStr,hasAdvice,isToday} | null] }]
    popup: null,
    loading: false,
    message: '',
  },

  onShow() {
    if (!this.data.year) {
      const now = new Date()
      this.setData({ year: now.getFullYear(), month: now.getMonth() + 1 })
    }
    this.refresh()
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

  // 阻止点弹层内容误触关闭
  noop() {},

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
