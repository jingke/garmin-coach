// 统一 API 入口。将来移动端复用同一套 REST 接口，
// 只需把 base 换成部署后的地址。
const BASE = import.meta.env.VITE_API_BASE || ''

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, options)
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || `请求失败: ${res.status}`)
  }
  return res.json()
}

export const api = {
  health: () => request('/api/health'),
  sync: () => request('/api/sync', { method: 'POST' }),
  activities: (limit = 50) => request(`/api/activities?limit=${limit}`),
  daily: (days = 14) => request(`/api/daily?days=${days}`),
  summary: () => request('/api/analysis/summary'),
  recovery: (days = 14) => request(`/api/analysis/recovery?days=${days}`),
  weeklyReport: () => request('/api/analysis/weekly-report'),
  advice: () => request('/api/coach/advice', { method: 'POST' }),
  adviceByDate: (date) => request(`/api/coach/advice?date=${date}`),
  adviceCalendar: (month) => request(`/api/coach/advice/calendar?month=${month}`),
  genPlan: () => request('/api/coach/plan', { method: 'POST' }),
  getPlan: (week) => request(`/api/coach/plan?week=${week}`),
  patchPlanItem: (date, status) =>
    request('/api/coach/plan/item', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ date, status }),
    }),
  // 五期：教练追问对话
  sendChat: (message) =>
    request('/api/coach/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
    }),
  chatHistory: (limit = 50) => request(`/api/coach/chat?limit=${limit}`),
  clearChat: () => request('/api/coach/chat', { method: 'DELETE' }),
}

// 五期：导出下载直链（同源部署直接 <a href>，浏览器按 Content-Disposition 存文件）
export const exportUrl = (kind, format = 'csv') =>
  `${BASE}/api/export/${kind}?format=${format}`
