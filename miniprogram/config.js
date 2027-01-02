// 后端服务地址。
// 开发版：在开发者工具「详情 → 本地设置」勾选一次"不校验合法域名"，
// 设置会持久化到本机的 project.private.config.json（已 gitignore，随分支切换不丢），
// 这里填局域网 IP 即可调试（真机预览必须局域网 IP，模拟器也可用 127.0.0.1）
// 生产：必须是 HTTPS + 已备案域名，且在小程序后台配置 request 合法域名
const baseUrl = 'http://192.168.1.20:8000'

module.exports = { baseUrl }
