// Opt-in smoke test. One real paid model request, using a temporary test world.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { open } from './browser.mjs'
const { browser, page, visit, errors } = await open(1366, 850)
const url = process.env.BAY_URL
try {
  const signup = await page.request.post(url + 'api/auth/register', {
    data: { username: 'bayvisitor', password: randomUUID() },
  })
  assert.equal(signup.status(), 201)
  let plan = [],
    last,
    deepseek
  page.on('websocket', (s) =>
    s.on('framereceived', ({ payload }) => {
      const msg = JSON.parse(payload)
      if (msg.type !== 'state') return
      last = msg.self
      deepseek = msg.deepseek
      if (last.plan.length) plan = last.plan
    }),
  )
  await visit()
  await page.click('#enter')
  await page.fill('#nickname', '小满')
  await page.click('#join')
  await page.waitForSelector('#daybook')
  assert.equal(deepseek, true, 'Configure the local backend before running this test')
  await page.click('#daybook')
  assert.equal(await page.locator('.shopList button').count(), 4)
  assert.equal(await page.locator('[data-npc]').count(), 6)
  await page.screenshot({ path: 'checks/day.jpg' })
  await page.click('#deepseek')
  await page.fill('#goal', '先去最近的信箱领取明信片，再挥手，最后约小橘在咖啡馆碰面。')
  await page.screenshot({ path: 'checks/agent.jpg' })
  await page.click('#think')
  await page.waitForSelector('#cancel')
  for (let i = 0; i < 150 && !plan.length && last.control !== 'manual'; i++)
    await page.waitForTimeout(200)
  assert.ok(plan.length, last.notice)
  console.log('deepseek-flash plan', plan)
  await page.screenshot({ path: 'checks/agent-route.jpg' })
  await page.waitForSelector('#cancel', { state: 'hidden', timeout: 100000 })
  assert.equal(last.stamps, 1, last.notice)
  assert.ok(last.history.some((e) => e.text.includes('明信片')))
  assert.equal(last.control, 'manual')
  await page.getByText('手记', { exact: true }).click()
  await page.screenshot({ path: 'checks/agent-result.jpg' })
  assert.deepEqual(errors, [])
  console.log('PASS real DeepSeek browser task, interaction and settlement')
} finally {
  await browser.close()
}
