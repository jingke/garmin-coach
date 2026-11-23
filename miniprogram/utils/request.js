const { baseUrl } = require('../config.js')

function relogin() {
  const app = getApp()
  // 多个并发请求同时 401 时共享同一次重登，避免重复 wx.login
  if (!app._reloginPromise) {
    app.globalData.token = ''
    app._reloginPromise = app.login().finally(() => {
      app._reloginPromise = null
    })
  }
  return app._reloginPromise
}

function token() {
  const app = getApp()
  return (app && app.globalData.token) || wx.getStorageSync('token') || ''
}

function request(path, { method = 'GET', data } = {}, _retried = false) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: baseUrl + path,
      method,
      data,
      header: { Authorization: 'Bearer ' + token() },
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data)
        } else if (res.statusCode === 401 && !_retried) {
          // token 过期：自动重新登录并重放原请求一次
          relogin()
            .then(() => resolve(request(path, { method, data }, true)))
            .catch(reject)
        } else {
          reject(new Error((res.data && res.data.detail) || `请求失败 (${res.statusCode})`))
        }
      },
      fail: () => reject(new Error('无法连接服务器')),
    })
  })
}

module.exports = { request }
