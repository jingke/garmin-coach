const { request } = require('./utils/request.js')

App({
  globalData: { token: wx.getStorageSync('token') || '' },

  onLaunch() {
    // 页面通过 getApp().ready 等待登录完成后再请求业务接口
    this.ready = this.login()
  },

  // wx.login 的 code 一次性且 5 分钟有效，失败必须重新 wx.login 拿新 code
  login() {
    return new Promise((resolve, reject) => {
      wx.login({
        success: (res) => {
          request('/api/wechat/login', { method: 'POST', data: { code: res.code } })
            .then((r) => {
              this.globalData.token = r.token
              wx.setStorageSync('token', r.token)
              resolve(r.token)
            })
            .catch((e) => {
              wx.showToast({ title: e.message, icon: 'none' })
              reject(e)
            })
        },
        fail: reject,
      })
    })
  },
})
