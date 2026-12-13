import { open } from './browser.mjs'
import { randomUUID } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import assert from 'node:assert/strict'

const { page, browser, errors } = await open(1440, 900)
const phone = await browser.newPage({
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  isMobile: true,
})
phone.on('pageerror', (e) => errors.push(String(e)))
const button = (p, name) => p.getByRole('button', { name, exact: true })
const url = process.env.BAY_URL
const views = new Map()
async function join(p, username, nickname) {
  p.setDefaultTimeout(20000)
  const result = await p.request.post(url + 'api/auth/register', {
    data: { username, password: randomUUID() },
  })
  assert.equal(result.status(), 201)
  p.on('websocket', (s) =>
    s.on('framereceived', ({ payload }) => {
      const msg = JSON.parse(payload)
      if (msg.self?.home) views.set(p, msg.self.home)
    }),
  )
  await p.goto(url)
  await p.waitForFunction(() => window.bay?.state?.ready)
  await p.click('#enter')
  await p.fill('#nickname', nickname)
  await p.click('#join')
  await p.click('#social')
}
async function ride(p) {
  await p.click('#housing')
  await button(p, '使用悬浮板').click()
  await button(p, '收起悬浮板').waitFor()
  await button(p, '前往住宅入口').click()
}
try {
  await Promise.all([join(page, 'loft_owner', '小满'), join(phone, 'loft_guest', '海盐')])
  await button(page.locator('.socialCard').filter({ hasText: '海盐' }), '加好友').click()
  await button(phone.locator('.socialCard').filter({ hasText: '小满' }), '同意好友').click()
  await button(page, '私聊').waitFor()
  await Promise.all([ride(page), ride(phone)])
  await page.waitForTimeout(1050)
  await page.screenshot({ path: 'checks/board.jpg' })
  await button(page, '进入我的家').click()
  await page.waitForFunction(() => bay.state.indoor)
  await page.waitForTimeout(500)
  assert.equal(views.get(phone).layout, null)
  await page.screenshot({ path: 'checks/home.jpg' })
  await page.click('#housing')
  await page.selectOption('[aria-label="选择家具"]', 'pouf')
  await button(page, '旋转').click()
  const grid = page.locator('[aria-label="住宅平面图"]')
  const bounds = await grid.boundingBox()
  await page.mouse.click(bounds.x + bounds.width * 0.65, bounds.y + bounds.height * 0.69)
  await button(page, '保存布置').click()
  await page.waitForFunction(() => bay.state.revision === 1)
  assert.deepEqual(views.get(page).layout.pouf, [1.5, 1.5, 1])
  await page.screenshot({ path: 'checks/decor.jpg' })
  await button(page, '访客 · 0').click()
  await button(page, '邀请做客').click()
  await button(phone, '进屋做客').click()
  await phone.waitForFunction(() => bay.state.indoor)
  await page.waitForFunction(() => bay.live.people.size === 2)
  await phone.waitForTimeout(650)
  await phone.screenshot({ path: 'checks/guest.jpg' })
  assert.deepEqual(views.get(phone).layout, views.get(page).layout)
  await phone.click('#housing')
  assert.equal(await phone.locator('.decor').count(), 0)
  await button(page, '送客').click()
  await phone.waitForFunction(() => !bay.state.indoor)
  await page.click('#exit-home')
  await page.waitForFunction(() => !bay.state.indoor)
  await page.click('#housing')
  await button(page, '进入我的家').click()
  await page.waitForFunction(() => bay.state.indoor && bay.state.revision === 1)
  assert.deepEqual(views.get(page).layout.pouf, [1.5, 1.5, 1])
  const cut = await page.evaluate(() => {
    const walls = () => ['Back', 'West', 'East'].map((k) => bay.scene.getObjectByName(k).visible)
    const start = walls()
    bay.frame([0, 1, 0], [-1, 1, -1], 11, 12)
    return new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve([start, walls()]))),
    )
  })
  assert.deepEqual(cut, [
    [true, true, false],
    [false, false, true],
  ])
  const agent = await browser.newContext()
  const account = await agent.request.post(url + 'api/auth/register', {
    data: { username: 'loft_agent', password: randomUUID() },
  })
  assert.equal(account.status(), 201)
  const grant = await agent.request.post(url + 'api/tickets', { data: { kind: 'agent' } })
  const admission = { type: 'join', v: 2, ticket: (await grant.json()).ticket }
  const log = execFileSync(
    existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python',
    [
      '-c',
      `import asyncio,json,sys
sys.path.insert(0,'examples')
from town import visit_home
asyncio.run(visit_home(**json.load(sys.stdin)))`,
    ],
    {
      windowsHide: true,
      timeout: 75000,
      input: JSON.stringify({ url: url.replace(/^http/, 'ws') + 'ws/town', admission }),
    },
  )
  assert.match(log.toString(), /Arrived home, layout revision 0\s+Back outside/)
  console.log('PASS independent Python agent traveled home and returned to town')
  assert.deepEqual(errors, [])
  console.log(
    'PASS board, apartment, furniture, re-entry, wall cutaway and mobile guest invitation/ejection',
  )
} catch (e) {
  await page.screenshot({ path: 'checks/home-error.jpg' })
  console.log(
    'Home UI',
    await page
      .locator('.journey')
      .innerText()
      .catch(() => 'unavailable'),
  )
  throw e
} finally {
  await browser.close()
}
