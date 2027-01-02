// 折线图绘制计算：把恢复度三因子序列算成 canvas 坐标。
// 纯函数（不碰 canvas API），node 直跑可测（见 tests/logic.test.js）。

// 三因子绘图配置：value 从 day 行取数
const SERIES_DEF = [
  { key: 'sleep_score', label: '睡眠', color: '#34d399' },
  { key: 'stress_avg', label: '压力', color: '#a78bfa' },
  { key: 'resting_hr', label: '静息心率', color: '#f87171' },
]
// 睡眠/压力共用左轴 0-100；RHR 走独立右轴（自动范围）
const LEFT_AXIS_MAX = 100
const RHR_AXIS = { key: 'resting_hr', pad: 5 }

// 默认画布几何（px）
const GEOMETRY = {
  width: 660, height: 260,
  padL: 40, padR: 40, padT: 24, padB: 28,
}

// 轴刻度：0-100 固定 5 格；RHR 取数据 min/max 加边距后凑整
function niceTicks(min, max, count) {
  if (min === max) { min -= 1; max += 1 }
  const span = max - min
  const step0 = span / count
  const mag = Math.pow(10, Math.floor(Math.log10(step0)))
  const step = Math.ceil(step0 / mag) * mag
  const lo = Math.floor(min / step) * step
  const ticks = []
  for (let v = lo; v <= max + step * 0.5; v += step) ticks.push(Math.round(v * 10) / 10)
  return { min: lo, max: ticks[ticks.length - 1], step, ticks }
}

function rhrRange(days) {
  const vals = days.map((d) => d.resting_hr).filter((v) => v != null)
  if (!vals.length) return null
  return niceTicks(Math.min(...vals) - RHR_AXIS.pad, Math.max(...vals) + RHR_AXIS.pad, 4)
}

/**
 * 三因子折线绘图数据。
 * @param days recovery_series.days（升序，最多取最后 maxDays 天）
 * @param geom 画布几何，可覆盖（测试用小画布）
 * @returns {series:[{key,label,color,points:[[x,y]...],lastValue}], leftTicks, rightTicks|null, xLabels, geometry}
 *          缺数据的点跳过（points 里 null 占位，调用方断线处理）
 */
function recoveryLineChart(days, geom = {}) {
  const g = { ...GEOMETRY, ...geom }
  const slice = days.slice(-14)
  const n = slice.length
  const iw = g.width - g.padL - g.padR
  const ih = g.height - g.padT - g.padB
  const xAt = (i) => (n <= 1 ? g.padL + iw / 2 : g.padL + (i / (n - 1)) * iw)
  const yAtLeft = (v) => g.padT + ih - (Math.max(0, Math.min(LEFT_AXIS_MAX, v)) / LEFT_AXIS_MAX) * ih

  const rr = rhrRange(slice)
  const yAtRight = (v) =>
    g.padT + ih - ((v - rr.min) / (rr.max - rr.min)) * ih

  const series = SERIES_DEF.map((def) => ({
    key: def.key,
    label: def.label,
    color: def.color,
    points: slice.map((d, i) => {
      const v = d[def.key]
      if (v == null) return null
      const y = def.key === RHR_AXIS.key ? yAtRight(v) : yAtLeft(v)
      return [Math.round(xAt(i)), Math.round(y)]
    }),
    lastValue: slice.length ? slice[slice.length - 1][def.key] : null,
  }))

  const xLabels = slice.map((d, i) => ({
    x: Math.round(xAt(i)),
    text: (d.date || '').slice(5), // MM-DD
    isToday: i === n - 1,
  }))

  return {
    series,
    leftTicks: [0, 25, 50, 75, 100],
    rightTicks: rr ? rr.ticks : null,
    xLabels,
    geometry: g,
  }
}

// 评分状态分档（环形仪表配色与文案）
function recoveryStatus(score) {
  if (score >= 75) return { label: '恢复良好', cls: 'good' }
  if (score >= 50) return { label: '恢复一般', cls: 'fair' }
  return { label: '恢复欠佳', cls: 'poor' }
}

module.exports = { recoveryLineChart, niceTicks, recoveryStatus, SERIES_DEF }
