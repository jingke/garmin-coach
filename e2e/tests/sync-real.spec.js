import { test, expect } from '@playwright/test'

// 真实同步会消耗 Garmin 登录/拉取配额，每天最多跑 1-2 次
test.skip(!process.env.E2E_REAL, '真实同步仅手动运行：npm run test:real')

test('真实 Garmin 同步冒烟', async ({ page }) => {
  test.setTimeout(180_000) // Garmin 拉取较慢

  // 前置检查：后端已配置凭据（经 Vite 代理访问）
  const resp = await page.request.get('/api/health')
  const health = await resp.json()
  test.skip(!health.garmin_configured, 'backend/.env 未配置 Garmin 凭据')

  await page.goto('/')
  await page.getByRole('button', { name: '同步 Garmin 数据' }).click()

  // 成功显示「同步完成：…」；失败显示错误详情——两者都是合法结果，
  // 本测试断言的是「应用优雅地报告了结果」，而不是「Garmin 一定可用」
  const result = page.getByText(/同步完成：|同步失败|失败/)
  await expect(result).toBeVisible({ timeout: 120_000 })

  const text = await result.first().textContent()
  if (/同步完成/.test(text)) {
    // 成功后活动表不应再是空态文案
    await expect(
      page.getByText('暂无数据，点击「同步 Garmin 数据」开始'),
    ).not.toBeVisible()
  } else {
    // 失败时给出可读的排查提示（429 → 等冷却；SSL → 检查代理规则）
    test.info().annotations.push({
      type: 'hint',
      description: `真实同步返回失败（可能是 429 限流或代理未生效）：${text}`,
    })
  }
})
