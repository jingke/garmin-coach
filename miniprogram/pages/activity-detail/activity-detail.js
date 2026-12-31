const { request } = require('../../utils/request.js')
const { fmtTeLabel } = require('../../utils/format.js')

function fmtDuration(seconds) {
  if (!seconds) return '-'
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  return h > 0 ? `${h}h${m}m` : `${m}m`
}

function fmtPace(distanceM, durationS) {
  if (!distanceM || !durationS) return '-'
  const total = Math.round(durationS / (distanceM / 1000))
  return `${Math.floor(total / 60)}'${String(total % 60).padStart(2, '0')}"`
}

Page({
  data: {
    id: 0,
    summary: null,
    zones: null,
    mapPoints: [],
    mapPolyline: [],
    hasDetail: false,
    advice: '',
    adviceLoading: false,
    loading: true,
    message: '',
  },

  onLoad(options) {
    this.setData({ id: Number(options.id) })
    const app = getApp()
    const load = () => this.loadDetail()
    if (app.globalData.token) load()
    else app.ready.then(load).catch(() => this.setData({ loading: false }))
  },

  loadDetail() {
    this.setData({ loading: true, message: '' })
    request(`/api/activities/${this.data.id}`)
      .then((r) => {
        const s = r.summary || {}
        const track = r.track || []
        const zones = (r.hr_zones || []).map((z) => ({
          zoneNumber: z.zoneNumber,
          mins: Math.round((z.secsInZone || 0) / 60),
          pct: s.duration_s
            ? Math.min(100, Math.round(((z.secsInZone || 0) / s.duration_s) * 100))
            : 0,
        }))
        this.setData({
          summary: {
            ...s,
            km: s.distance_m ? (s.distance_m / 1000).toFixed(2) : null,
            dur: fmtDuration(s.duration_s),
            pace: fmtPace(s.distance_m, s.duration_s),
            te_label: fmtTeLabel(s.te_label),
          },
          zones: zones.length ? zones : null,
          mapPoints: track.map(([lat, lng]) => ({ latitude: lat, longitude: lng })),
          mapPolyline: track.length
            ? [{ points: track.map((p) => ({ latitude: p[0], longitude: p[1] })), color: '#10b981', width: 6 }]
            : [],
          hasDetail: !!r.detail,
          loading: false,
        })
      })
      .catch((e) => this.setData({ loading: false, message: e.message }))
  },

  loadAdvice() {
    if (this.data.adviceLoading) return
    this.setData({ adviceLoading: true, message: '' })
    request('/api/coach/advice', { method: 'POST' })
      .then((r) => this.setData({ advice: r.advice, adviceLoading: false }))
      .catch((e) => this.setData({ adviceLoading: false, message: e.message }))
  },
})
