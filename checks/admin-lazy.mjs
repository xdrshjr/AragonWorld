// A8 网络时序：Playwright 断言首屏不请求页签 chunk，点击页签后才请求。
// 用法：ADMIN_URL=http://127.0.0.1:5174 node checks/admin-lazy.mjs
// 分服版：ADMIN_URL=http://127.0.0.1:18081 node checks/admin-lazy.mjs（需已有管理员会话）
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { open } from './browser.mjs'

const adminUrl = (process.env.ADMIN_URL || 'http://127.0.0.1:5174').replace(/\/$/, '')
const user = process.env.BAY_ADMIN_USER
const pass = process.env.BAY_ADMIN_PASS

const { browser, page } = await open(1400, 900)
const requested = []
page.on('request', (r) => {
  if (r.url().includes('/client/')) requested.push(r.url())
})
try {
  await page.goto(adminUrl + '/', { waitUntil: 'domcontentloaded' })
  if (user && pass) {
    await page.fill('[name=username]', user)
    await page.fill('[name=password]', pass)
    await page.locator('form button').click()
  }
  // 等登录完成（有管理员会话时首屏无需登录）
  await page.locator('nav button').first().waitFor({ timeout: 30000 })
  const initial = [...requested]
  assert.ok(
    initial.some((u) => /\/index-.*\.js/.test(u)),
    '首屏应请求入口 chunk',
  )
  const tabChunks = ['Npcs', 'Agents', 'EconomyPanel', 'Accounts', 'Life', 'Reports', 'Logs']
  for (const tab of tabChunks) {
    assert.ok(
      !initial.some((u) => new RegExp('/' + tab + '-').test(u)),
      '首屏不应提前请求页签 chunk: ' + tab,
    )
  }
  // 点击「经济与订单」后应请求 EconomyPanel chunk
  const before = requested.length
  await page.getByRole('button', { name: '经济与订单' }).click()
  await page
    .locator('[placeholder="输入完整订单号"]')
    .waitFor({ timeout: 20000 })
  const after = requested.slice(before)
  assert.ok(after.some((u) => /\/EconomyPanel-/.test(u)), '点击页签后才请求对应 chunk')
  console.log('PASS admin-lazy: 首屏不请求页签 chunk，点击后按需拉取')
} finally {
  await browser.close()
}
