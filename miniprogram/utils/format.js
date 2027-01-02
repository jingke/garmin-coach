// 展示格式化工具：训练效应等 Garmin 原始标签 → 中文。
// 纯函数，node 直跑可测（见 tests/logic.test.js）。

// Garmin trainingEffectLabel 原始值 → 中文
const TE_LABEL_ZH = {
  NO_EFFECT: '无效果',
  RECOVERY: '恢复',
  AEROBIC_BASE: '有氧基础',
  AEROBIC_TEMPO: '有氧节奏',
  AEROBIC_THRESHOLD: '有氧阈值',
  AEROBIC_INTERVAL: '有氧间歇',
  ANAEROBIC_BASE: '无氧基础',
  ANAEROBIC_TEMPO: '无氧节奏',
  ANAEROBIC_THRESHOLD: '无氧阈值',
  ANAEROBIC_INTERVAL: '无氧间歇',
  ANAEROBIC_SPEED: '无氧速度',
  OVERREACHING: '过度训练',
  PEAKING: '巅峰',
}

// 训练效应标签中文化；未知值原样返回（去下划线），空值返回空串
function fmtTeLabel(label) {
  if (!label) return ''
  return TE_LABEL_ZH[label] || label.replace(/_/g, ' ')
}

module.exports = { fmtTeLabel, TE_LABEL_ZH }
