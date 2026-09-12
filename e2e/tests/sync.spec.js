import { test, expect } from '@playwright/test'

// mock 形状对齐后端真实响应（backend/app/storage.py list_activities、analysis.py summarize）
// UI 未渲染的字段（max_hr、calories 等）保留，用于防回归
const SAMPLE_ACTIVITIES = {
  items: [
    {
      activity_id: 1,
      start_time: '2026-09-06 06:30:00',
      name: '晨跑',
      sport: 'running',
      distance_m: 10000,
      duration_s: 3300,
      avg_hr: 152,
      max_hr: 178,
      calories: 620,
    },
  ],
}

const SAMPLE_SUMMARY = {
  activity_count: 1,
  total_distance_km: 10.0,
  total_duration_h: 0.92,
  by_sport: { running: 1 },
  weekly_volume: [],
  pace_trend: [],
  avg_resting_hr: 52,
  avg_sleep_score: 85,
}

// state.synced 由 sync 路由翻转；activities 据此返回空列表或样例数据，
// 从而验证「同步触发列表刷新」这一完整链路
function makeState() {
  return { synced: false }
}

async function mockBaseRoutes(page, state) {
  // 兜底：任何未显式 mock 的 /api 请求一律中止，杜绝误触真实后端/Garmin
  // Playwright 后注册的路由优先匹配，所以兜底必须最先注册
  await page.route('**/api/**', (route) => route.abort())

  await page.route('**/api/health', (route) =>
    route.fulfill({
      json: {
        status: 'ok',
        last_sync: null,
        llm_configured: false,
        garmin_configured: true,
        garmin_is_cn: true,
      },
    }),
  )

  await page.route('**/api/activities**', (route) =>
    route.fulfill({ json: state.synced ? SAMPLE_ACTIVITIES : { items: [] } }),
  )

  await page.route('**/api/analysis/summary', (route) =>
    route.fulfill({ json: SAMPLE_SUMMARY }),
  )
}

test('同步成功：刷新活动列表并显示同步结果', async ({ page }) => {
  const state = makeState()
  await mockBaseRoutes(page, state)
  await page.route('**/api/sync', (route) => {
    state.synced = true
    return route.fulfill({ json: { activities_synced: 2, daily_synced: 3 } })
  })

  await page.goto('/')

  // 同步前：空态
  await expect(page.getByText('暂无数据，点击「同步 Garmin 数据」开始')).toBeVisible()

  // 确认 sync 请求真的发出，而不是只靠初始数据误判
  const syncRequest = page.waitForRequest('**/api/sync')
  await page.getByRole('button', { name: '同步 Garmin 数据' }).click()
  await syncRequest

  await expect(page.getByText('同步完成：2 条活动，3 天健康数据')).toBeVisible()
  // 同步后：列表刷新出数据，空态消失
  await expect(page.getByText('晨跑')).toBeVisible()
  await expect(page.getByText('暂无数据，点击「同步 Garmin 数据」开始')).not.toBeVisible()
})

test('同步失败：显示后端返回的错误信息', async ({ page }) => {
  const state = makeState()
  await mockBaseRoutes(page, state)
  await page.route('**/api/sync', (route) =>
    route.fulfill({
      status: 502,
      json: { detail: 'Garmin 同步失败: 429 rate limited' },
    }),
  )

  await page.goto('/')
  await page.getByRole('button', { name: '同步 Garmin 数据' }).click()

  await expect(page.getByText(/Garmin 同步失败/)).toBeVisible()
  // 按钮应恢复可用，允许用户重试
  await expect(page.getByRole('button', { name: '同步 Garmin 数据' })).toBeEnabled()
})
