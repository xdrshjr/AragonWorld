import assert from 'node:assert/strict'
import { open } from './browser.mjs'

const { browser, page, visit, errors } = await open(1250, 790)
let agent
try {
  await visit()
  await page.click('#avatar')
  await page.click('[data-actor=Mia]')
  await page.fill('#nickname', '海盐')
  await page.selectOption('#top', '3')
  await page.click('#save-profile')
  await page.waitForSelector('#save-profile:has-text("已保存")')
  await page.reload()
  await page.waitForFunction(() => window.bay?.state.currentId === 'Mia')
  assert.equal(await page.evaluate(() => bay.state.outfit.top), 3)
  await page.click('#enter')
  assert.equal(await page.inputValue('#nickname'), '海盐')
  await page.click('#join')
  await page.waitForFunction(() => bay.live.people.size >= 1)
  const second = await browser.newPage({ viewport: { width: 390, height: 844 } })
  second.on('pageerror', (e) => errors.push(String(e)))
  await second.goto(page.url())
  await second.waitForSelector('#enter')
  await second.click('#enter')
  assert.equal(await second.inputValue('#nickname'), '旅行者')
  await second.fill('#nickname', '小风')
  await second.click('#join')
  await page.waitForFunction(() => bay.live.people.size >= 2)
  const wsUrl = new URL('/ws/town', page.url())
  wsUrl.protocol = 'ws:'
  agent = new WebSocket(wsUrl)
  await new Promise((resolve, reject) => {
    agent.onopen = () => {
      agent.send(JSON.stringify({ type: 'join', kind: 'agent', name: '海鸥', id: 'Pip' }))
      resolve()
    }
    agent.onerror = reject
  })
  await page.waitForFunction(() => bay.live.people.size >= 3)
  const id = await page.evaluate(() => [...bay.live.people.keys()][0])
  const before = await page.evaluate((id) => bay.live.people.get(id).target.x, id)
  await page.keyboard.down('d')
  await second.waitForFunction((id) => bay.live.people.get(id)?.action === 'Walk', id)
  await page.waitForTimeout(320)
  await page.keyboard.up('d')
  await second.waitForFunction(
    ([id, x]) => bay.live.people.get(id).target.x > x + 0.2,
    [id, before],
  )
  await page.keyboard.press('Space')
  await second.waitForFunction((id) => bay.live.people.get(id)?.action === 'Wave', id)
  await page.waitForTimeout(250)
  await page.screenshot({ path: 'checks/live.jpg', quality: 92 })
  await second.screenshot({ path: 'checks/mobile.jpg', quality: 90 })
  agent.close()
  await second.click('#leave')
  await page.waitForFunction(() => bay.live.people.size === 1)
  await page.click('#leave')
  assert.equal(await page.evaluate(() => bay.live.people.size), 0)
  assert.deepEqual(errors, [])
  console.log(
    'PASS independent profiles, reload, player and Agent presence, motion, gestures, cleanup',
  )
} finally {
  agent?.close()
  await browser.close()
}
