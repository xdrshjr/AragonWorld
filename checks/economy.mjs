import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { open } from './browser.mjs'
const { browser, page, errors } = await open(1366, 850)
const url = process.env.BAY_URL
const phone = await browser.newPage({
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  isMobile: true,
})
phone.on('pageerror', (e) => errors.push(String(e)))
const button = (p, name) => p.getByRole('button', { name, exact: true })
const wallets = new Map()
let child
async function join(p, user, name) {
  p.setDefaultTimeout(18000)
  if (user) {
    assert.equal(
      (
        await p.request.post(url + 'api/auth/register', {
          data: { username: user, password: randomUUID() },
        })
      ).status(),
      201,
    )
    p.on('websocket', (s) =>
      s.on('framereceived', ({ payload }) => {
        const msg = JSON.parse(payload)
        if (msg.self?.economy) wallets.set(p, msg.self.economy)
      }),
    )
  }
  await p.goto(url)
  await p.waitForFunction(() => window.bay?.state?.ready)
  await p.click('#enter')
  if (name) await p.fill('#nickname', name)
  await p.click('#join')
  await p.click('#market')
}
async function deliver(p) {
  await p.click('#work-mail')
  await button(p, '前往咖啡馆 ›').click()
  await p.click('#job-step')
  await button(p, '前往邮局 ›').click()
  await p.click('#job-step')
  await p.locator('#coins').filter({ hasText: /^12$/ }).waitFor()
}
try {
  await Promise.all([join(page, 'bay_courier', '海风'), join(phone, 'bay_trader', '冬青')])
  await page.screenshot({ path: 'checks/jobs.jpg' })
  await Promise.all([deliver(page), deliver(phone)])
  await button(page, '商店').click()
  const buy = page.locator('[data-good="card"]').getByRole('button', { name: '购买' })
  await buy.click()
  await page.locator('.marketBox').getByText('取消', { exact: true }).click()
  assert.equal(wallets.get(page).coins, 12)
  await buy.click()
  await page.click('[aria-label="增加数量"]')
  await page.click('#confirm-purchase')
  await page.locator('#coins').filter({ hasText: /^6$/ }).waitFor()
  await page.screenshot({ path: 'checks/shop.jpg' })
  await button(page, '背包').click()
  await button(page, '使用一件').click()
  await page.locator('#energy').filter({ hasText: /^1$/ }).waitFor()
  assert.deepEqual(wallets.get(page).bag, { card: 1 })
  for (const p of [page, phone]) await p.click('#social')
  await button(page.locator('.socialCard').filter({ hasText: '冬青' }), '加好友').click()
  await button(phone.locator('.socialCard').filter({ hasText: '海风' }), '同意好友').click()
  await button(phone, '私聊').waitFor()
  for (const p of [page, phone]) await p.click('#market')
  await button(page, '背包').click()
  async function offer() {
    await button(page, '卖给好友').click()
    await page.fill('.marketBox input[type=number]', '4')
    await button(page, '发送报价').click()
    await button(phone, '支付 4 贝币').waitFor()
  }
  await offer()
  await button(phone, '拒绝交易').click()
  await page.locator('.offer').waitFor({ state: 'hidden' })
  assert.equal(wallets.get(phone).coins, 12)
  await offer()
  await phone.screenshot({ path: 'checks/trade-phone.jpg' })
  await button(phone, '支付 4 贝币').click()
  await page.locator('#coins').filter({ hasText: /^10$/ }).waitFor()
  await phone.locator('#coins').filter({ hasText: /^8$/ }).waitFor()
  assert.equal(wallets.get(page).history[0].order_id, wallets.get(phone).history[0].order_id)
  await phone.click('#leave')
  await phone.waitForTimeout(500)
  await join(phone)
  await button(phone, '背包').click()
  await phone.getByText('风景明信片 × 1', { exact: true }).waitFor()
  assert.equal(wallets.get(phone).coins, 8)
  console.log(
    'PASS browser wages, cancellation, checkout, energy, friend offer decline/accept and inventory after re-entry',
  )
  const client = await browser.newContext()
  assert.equal(
    (
      await client.request.post(url + 'api/auth/register', {
        data: { username: 'bay_worker', password: randomUUID() },
      })
    ).status(),
    201,
  )
  const grant = await (
    await client.request.post(url + 'api/tickets', { data: { kind: 'agent' } })
  ).json()
  child = spawn(
    existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python',
    [
      '-c',
      `import asyncio,json,sys
sys.path.insert(0,'examples')
from town import work
asyncio.run(work(**json.load(sys.stdin)))`,
    ],
    { windowsHide: true, stdio: ['pipe', 'pipe', 'inherit'] },
  )
  let log = ''
  child.stdout.on('data', (v) => (log += v))
  const exit = once(child, 'exit')
  child.stdin.end(
    JSON.stringify({
      url: url.replace('http:', 'ws:') + 'ws/town',
      admission: { type: 'join', v: 2, ticket: grant.ticket },
      key: 'mail',
    }),
  )
  assert.equal((await exit)[0], 0)
  assert.match(log, /Delivery complete, balance 12/)
  console.log('PASS independent Python agent picked up a parcel, delivered and collected 12 coins')
  assert.deepEqual(errors, [])
} finally {
  if (child && child.exitCode === null) child.kill()
  await browser.close()
}
