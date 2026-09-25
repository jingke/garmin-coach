const { baseUrl } = require('../config.js')

function token() {
  const app = getApp()
  return (app && app.globalData.token) || wx.getStorageSync('token') || ''
}

function request(path, { method = 'GET', data } = {}) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: baseUrl + path,
      method,
      data,
      header: { Authorization: 'Bearer ' + token() },
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data)
        } else {
          reject(new Error((res.data && res.data.detail) || `请求失败 (${res.statusCode})`))
        }
      },
      fail: () => reject(new Error('无法连接服务器')),
    })
  })
}

module.exports = { request }
