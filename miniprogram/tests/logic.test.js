/**
 * 小程序逻辑单元测试（node 直跑，无需微信开发者工具）：
 *   node miniprogram/tests/logic.test.js
 * 用 stub 模拟 wx/Page/getApp 运行时，加载页面配置后驱动其方法断言行为。
 */
const assert = require('assert')

// ---- stub 微信小程序运行时 ----
const toastTitles = []
const wxRequests = [] // 记录 wx.request 调用，测试里手动触发 success
global.wx = {
  showToast: (o) => toastTitles.push(o.title),
  showLoading: () => {},
  hideLoading: () => {},
  setStorageSync: () => {},
  getStorageSync: () => '',
  request: (opts) => wxRequests.push(opts),
}
global.getApp = () => ({ globalData: { token: 't' }, ready: Promise.resolve() })

let captured
global.Page = (cfg) => { captured = cfg }

// ---- 加载被测页面（require 即触发 Page() 注册）----
const calendarModule = require('../pages/calendar/calendar.js')
const calendar = captured

function makeCtx(initial = {}) {
  return {
    ...calendar,
    data: { ...calendar.data, ...initial },
    setData(patch, cb) {
      this.data = { ...this.data, ...patch }
      if (cb) cb.call(this)
    },
  }
}

// 触发最近一次 wx.request 成功并返回数据；await 它让 Promise 微任务先跑完
async function flushRequest(payload) {
  const req = wxRequests.pop()
  req.success({ statusCode: 200, data: payload })
  await Promise.resolve()
  await Promise.resolve()
}

let passed = 0
const queue = []
function test(name, fn) { queue.push([name, fn]) }

// ---- 日历网格 ----
test('2026年9月：9/1 周二，前两个格子为空，共 5 行', () => {
  const ctx = makeCtx({ year: 2026, month: 9 })
  ctx.buildGrid([])
  const { weeks } = ctx.data
  assert.strictEqual(weeks.length, 5)
  assert.strictEqual(weeks[0].days[0], null)
  assert.strictEqual(weeks[0].days[1], null)
  assert.strictEqual(weeks[0].days[2].d, 1)
  assert.strictEqual(weeks[4].days[3].d, 30)
})

test('2026年1月：1/1 属 ISO 第 1 周', () => {
  const ctx = makeCtx({ year: 2026, month: 1 })
  ctx.buildGrid([])
  assert.strictEqual(ctx.data.weeks[0].weekNum, 1)
})

test('2020年12月：跨年周归次年（12/28 属 2021-W53，首行显示 49 属 2020）', () => {
  const ctx = makeCtx({ year: 2020, month: 12 })
  ctx.buildGrid([])
  // 12/1 周二，第一行含 11/29(日) 起；11/30 周一落在 2020-W49
  assert.strictEqual(ctx.data.weeks[0].weekNum, 49)
  // 12/28 周一属 2021 年的 W53
  const lastRow = ctx.data.weeks[ctx.data.weeks.length - 1]
  assert.strictEqual(lastRow.weekNum, 53)
})

test('建议日期标记 + 今日标记', () => {
  const now = new Date()
  const y = now.getFullYear()
  const m = now.getMonth() + 1
  const pad = (n) => String(n).padStart(2, '0')
  const todayStr = `${y}-${pad(m)}-${pad(now.getDate())}`
  const ctx = makeCtx({ year: y, month: m })
  ctx.buildGrid([todayStr])
  const allDays = ctx.data.weeks.flatMap((w) => w.days).filter(Boolean)
  const today = allDays.find((d) => d.isToday)
  assert.ok(today, '应有今日格')
  assert.strictEqual(today.hasAdvice, true)
  assert.strictEqual(allDays.filter((d) => d.hasAdvice).length, 1)
})

test('shiftMonth 跨年：2026/12 +1 → 2027/1', () => {
  const ctx = makeCtx({ year: 2026, month: 12 })
  const refreshCalls = []
  ctx.refresh = () => refreshCalls.push(1)
  ctx.shiftMonth({ currentTarget: { dataset: { delta: '1' } } })
  assert.strictEqual(ctx.data.year, 2027)
  assert.strictEqual(ctx.data.month, 1)
  assert.strictEqual(refreshCalls.length, 1)
})

test('周报分享卡文案组装（含环比/空态）', () => {
  const text = calendarModule.buildShareText({
    week_start: '2026-12-18', days: 7, activity_count: 4,
    distance_km: 32.4, duration_h: 3.8,
    pace_trend: [{ week: '2026-W51', avg_pace: "5'45\"", runs: 4 }],
    avg_sleep_score: 79, avg_rpe: 13.2, prev_distance_km: 28.0,
  })
  assert.ok(text.includes('4 次活动'))
  assert.ok(text.includes('32.4 km'))
  assert.ok(text.includes("5'45\""))
  assert.ok(text.includes('环比 +16%'))

  const noData = calendarModule.buildShareText({ activity_count: 0, distance_km: 0, avg_sleep_score: null })
  assert.ok(noData.includes('暂无训练数据'))
  assert.ok(calendarModule.buildShareText(null).includes('暂无训练数据'))
})

test('点按无建议日期提示暂无建议；有建议日期弹层显示', async () => {
  const ctx = makeCtx({ year: 2026, month: 9 })
  ctx.onDayTap({ currentTarget: { dataset: { date: '2026-09-15', hasAdvice: false } } })
  assert.ok(toastTitles.includes('暂无建议'))

  ctx.onDayTap({ currentTarget: { dataset: { date: '2026-09-15', hasAdvice: true } } })
  await flushRequest({ date: '2026-09-15', advice: '建议内容', updated_at: '2026-09-15 10:00:00' })
  assert.strictEqual(ctx.data.popup.advice, '建议内容')
  ctx.closePopup()
  assert.strictEqual(ctx.data.popup, null)
})

test('生成建议后刷新日历并弹出今日建议', async () => {
  const ctx = makeCtx({ year: 2026, month: 9 })
  const refreshCalls = []
  ctx.refresh = () => refreshCalls.push(1)
  ctx.generateAdvice()
  await flushRequest({ date: '2026-09-15', advice: '新建议', summary: {}, updated_at: '2026-09-15 12:00:00' })
  assert.strictEqual(refreshCalls.length, 1)
  assert.strictEqual(ctx.data.popup.advice, '新建议')
  assert.strictEqual(ctx.data.loading, false)
})

// ---- 四期：训练课表 ----
test('decoratePlan 格式化课表条目（标签/类型/距离）', () => {
  const out = calendarModule.decoratePlan([
    { date: '2026-12-25', type: 'easy', distance_km: 5, pace: null, note: null, status: null },
    { date: '2026-12-26', type: 'rest', distance_km: null, status: null },
    { date: '2026-12-27', type: 'long', distance_km: 15, status: 'skipped' },
  ])
  assert.strictEqual(out[0].label, '12-25 周五')
  assert.strictEqual(out[0].typeLabel, '轻松跑')
  assert.strictEqual(out[0].distText, '5 km')
  assert.strictEqual(out[1].distText, '-')
  assert.strictEqual(out[2].typeLabel, '长距离')
  assert.strictEqual(out[2].status, 'skipped')
})

test('loadPlan 拉取本周课表并格式化', async () => {
  const ctx = makeCtx({ plan: null })
  ctx.loadPlan()
  await flushRequest({ week_start: '2026-12-25', plan: [
    { date: '2026-12-25', type: 'easy', distance_km: 5, status: null },
  ] })
  assert.strictEqual(ctx.data.plan.length, 1)
  assert.strictEqual(ctx.data.plan[0].typeLabel, '轻松跑')
})

test('generatePlan 生成课表；降级时显示文本建议', async () => {
  const ctx = makeCtx({ plan: null })
  ctx.generatePlan()
  await flushRequest({ week_start: '2026-12-25', plan: null, advice: '文本建议' })
  assert.strictEqual(ctx.data.plan, null)
  assert.strictEqual(ctx.data.planAdvice, '文本建议')
  assert.strictEqual(ctx.data.planLoading, false)
})

test('markPlanItem 勾选后回写课表状态', async () => {
  const ctx = makeCtx({ plan: null })
  ctx.markPlanItem({ currentTarget: { dataset: { date: '2026-12-25', status: 'done' } } })
  await flushRequest({ week_start: '2026-12-25', plan: [
    { date: '2026-12-25', type: 'easy', distance_km: 5, status: 'done' },
  ] })
  assert.strictEqual(ctx.data.plan[0].status, 'done')
})

// ---- 仪表盘格式化 ----
global.Page = (cfg) => { captured = cfg }
require('../pages/dashboard/dashboard.js')
const dashboard = captured

test('仪表盘：活动字段格式化', async () => {
  const ctx = {
    ...dashboard,
    data: { ...dashboard.data },
    setData(patch) { this.data = { ...this.data, ...patch } },
  }
  // 模拟 loadAll 的 Promise 链路：直接验证 request 调用后的映射逻辑
  dashboard.onShow.call(ctx) // 触发 loadAll → wx.request 记录 5 个请求
  assert.strictEqual(wxRequests.length, 6) // summary/acts/daily/trend/bind/recovery
  const [summaryReq, actsReq, dailyReq, trendReq, bindReq, recoveryReq] = wxRequests
  wxRequests.length = 0
  summaryReq.success({
    statusCode: 200,
    data: {
      activity_count: 3,
      total_distance_km: 42.2,
      avg_resting_hr: 58,
      avg_sleep_score: 85,
      avg_rpe: 3.5,
      weekly_volume: [{ week: '2026-W39', distance_km: 21.1, duration_min: 120, count: 2 }],
    },
  })
  actsReq.success({
    statusCode: 200,
    data: {
      items: [
        { activity_id: 1, name: '晨跑', start_time: '2026-09-29T06:00:00', distance_m: 5000, duration_s: 1500 },
        { activity_id: 2, name: '骑行', start_time: '2026-09-28T07:00:00', distance_m: 20000, duration_s: 3600 },
      ],
    },
  })
  dailyReq.success({ statusCode: 200, data: { items: [] } })
  trendReq.success({ statusCode: 200, data: { weeks: [], zones: [] } })
  bindReq.success({ statusCode: 200, data: { bound: true, email: 'a@b.com' } })
  recoveryReq.success({ statusCode: 200, data: { today: null, days: [] } })
  // 等 Promise.all 微任务跑完再断言
  await Promise.resolve()
  await Promise.resolve()
  await Promise.resolve()
  const d = ctx.data
  assert.strictEqual(d.lastWeek.week, '2026-W39')
  assert.strictEqual(d.bound, true)
  assert.strictEqual(d.activities[0].km, '5.00')
  assert.strictEqual(d.activities[0].dur, '25m')
  assert.strictEqual(d.activities[0].pace, "5'00\"")
  assert.strictEqual(d.activities[1].pace, "3'00\"")
  assert.strictEqual(d.activities[0].date, '2026-09-29')
  assert.strictEqual(d.loading, false)
})

test('仪表盘：恢复度数据组装（评分/因子/空态容错）', async () => {
  const ctx = {
    ...dashboard,
    data: { ...dashboard.data },
    setData(patch) { this.data = { ...this.data, ...patch } },
  }
  dashboard.onShow.call(ctx)
  assert.strictEqual(wxRequests.length, 6) // 含 /api/analysis/recovery
  const [summaryReq, actsReq, dailyReq, trendReq, bindReq, recoveryReq] = wxRequests
  wxRequests.length = 0
  summaryReq.success({ statusCode: 200, data: { weekly_volume: [] } })
  actsReq.success({ statusCode: 200, data: { items: [] } })
  dailyReq.success({ statusCode: 200, data: { items: [] } })
  trendReq.success({ statusCode: 200, data: { weeks: [], zones: [] } })
  bindReq.success({ statusCode: 200, data: { bound: true } })
  recoveryReq.success({
    statusCode: 200,
    data: {
      today: { recovery_score: 78, partial: false,
               factors: { sleep: 82, rhr_delta: -1, stress: 31 } },
      days: [
        { date: '2026-12-22', resting_hr: 50, sleep_score: 80, sleep_minutes: 400,
          stress_avg: 30, steps: 8000 },
        { date: '2026-12-23', resting_hr: 48, sleep_score: 82, sleep_minutes: null,
          stress_avg: 31, steps: 9000 },
      ],
    },
  })
  await Promise.resolve()
  await Promise.resolve()
  await Promise.resolve()
  const r = ctx.data.recovery
  assert.strictEqual(r.today.recovery_score, 78)
  assert.strictEqual(r.today.factors.rhr_delta_fmt, '-1 vs 近7天')
  assert.strictEqual(r.days.length, 2)
  assert.strictEqual(r.days[0].sleep_minutes, 400)
  assert.strictEqual(r.days[1].sleep_minutes, null) // 缺 raw_json 不报错
})

test('仪表盘：恢复度接口失败/空数据不阻塞仪表盘', async () => {
  const ctx = {
    ...dashboard,
    data: { ...dashboard.data },
    setData(patch) { this.data = { ...this.data, ...patch } },
  }
  dashboard.onShow.call(ctx)
  const [summaryReq, actsReq, dailyReq, trendReq, bindReq, recoveryReq] = wxRequests
  wxRequests.length = 0
  summaryReq.success({ statusCode: 200, data: { weekly_volume: [] } })
  actsReq.success({ statusCode: 200, data: { items: [] } })
  dailyReq.success({ statusCode: 200, data: { items: [] } })
  trendReq.success({ statusCode: 200, data: { weeks: [], zones: [] } })
  bindReq.success({ statusCode: 200, data: { bound: true } })
  recoveryReq.fail() // 恢复度请求失败
  await Promise.resolve()
  await Promise.resolve()
  await Promise.resolve()
  assert.strictEqual(ctx.data.recovery, null) // 保持 null，wxml 走空态分支
  assert.strictEqual(ctx.data.loading, false)
})

;(async () => {
  for (const [name, fn] of queue) {
    await fn()
    passed += 1
    console.log('ok -', name)
  }
  console.log(`\n${passed} passed, 0 failed`)
})().catch((e) => {
  console.error(e)
  process.exit(1)
})


// ---- 训练效应标签中文化 ----
const { fmtTeLabel } = require('../utils/format.js')

test('fmtTeLabel 常见标签中文化', () => {
  assert.strictEqual(fmtTeLabel('AEROBIC_BASE'), '有氧基础')
  assert.strictEqual(fmtTeLabel('OVERREACHING'), '过度训练')
  assert.strictEqual(fmtTeLabel('NO_EFFECT'), '无效果')
  assert.strictEqual(fmtTeLabel('RECOVERY'), '恢复')
})

test('fmtTeLabel 空值与未知值容错', () => {
  assert.strictEqual(fmtTeLabel(null), '')
  assert.strictEqual(fmtTeLabel(''), '')
  assert.strictEqual(fmtTeLabel('SOME_FUTURE_LABEL'), 'SOME FUTURE LABEL')
})
