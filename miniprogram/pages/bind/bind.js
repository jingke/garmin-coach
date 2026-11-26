const { request } = require('../../utils/request.js')

Page({
  data: {
    bound: false,
    email: '',
    formEmail: '',
    formPassword: '',
    submitting: false,
    message: '',
  },

  onShow() {
    request('/api/garmin/bind')
      .then((r) => this.setData({ bound: r.bound, email: r.email || '' }))
      .catch((e) => this.setData({ message: e.message }))
  },

  onEmailInput(e) { this.setData({ formEmail: e.detail.value }) },
  onPasswordInput(e) { this.setData({ formPassword: e.detail.value }) },

  submit() {
    const { formEmail, formPassword } = this.data
    if (!formEmail || !formPassword) {
      this.setData({ message: '请填写 Garmin 账号和密码' })
      return
    }
    this.setData({ submitting: true, message: '' })
    request('/api/garmin/bind', {
      method: 'POST',
      data: { email: formEmail, password: formPassword },
    }).then((r) => {
      this.setData({
        bound: true, email: r.email, formPassword: '', submitting: false,
        message: '绑定成功，回仪表盘点「同步 Garmin」拉取数据',
      })
    }).catch((e) => {
      this.setData({ submitting: false, message: e.message })
    })
  },

  unbind() {
    wx.showModal({
      title: '解绑 Garmin 账号',
      content: '解绑后停止同步，历史数据保留。确定解绑？',
      confirmColor: '#ef4444',
      success: (res) => {
        if (!res.confirm) return
        request('/api/garmin/bind', { method: 'DELETE' })
          .then(() => this.setData({ bound: false, email: '', message: '已解绑' }))
          .catch((e) => this.setData({ message: e.message }))
      },
    })
  },
})
