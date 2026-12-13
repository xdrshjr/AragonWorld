import { open } from './browser.mjs'
import { randomUUID } from 'node:crypto'
import assert from 'node:assert/strict'
const { browser, page, visit, errors } = await open(1440, 900)
const url = process.env.BAY_URL
const button = (p, name) => p.getByRole('button', { name, exact: true })
try {
  const registration = await page.request.post(url + 'api/auth/register', {
    data: { username: 'autonomous', password: randomUUID() },
  })
  assert.equal(registration.status(), 201)
  const id = (await registration.json()).active
  const base = url + 'api/characters/' + id + '/'
  await visit()
  await page.click('#enter')
  await page.fill('#nickname', '青禾')
  await page.click('#join')
  await page.click('#agent-center')
  await button(page, '人设').click()
  await page.fill('#persona', '喜欢旅行、和邻居聊咖啡。')
  await button(page, '保存设置').click()
  await page.locator('.agentCenter [role=status]').waitFor()
  await button(page, '动态').click()
  await page.click('#toggle-agency')
  await page.waitForSelector('#take-control')
  await page.waitForTimeout(3000)
  await page.screenshot({ path: 'checks/autonomy.jpg' })
  await page.click('#take-control')
  await page.waitForSelector('#give-control')
  await page.click('#give-control')
  await page.waitForSelector('#take-control')
  await page.keyboard.press('ArrowUp')
  await page.waitForSelector('#give-control')
  await page.click('#leave')
  await page.waitForTimeout(3000)
  assert.equal((await (await page.request.get(url + 'api/health')).json()).online, 1)
  const state = await (await page.request.get(base + 'agent')).json()
  assert.equal(state.state.grace, 0)
  assert.equal(state.state.auto, true)
  assert.match(state.policy.persona, /咖啡/)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.click('#enter')
  await page.click('#join')
  await page.waitForSelector('#take-control')
  await page.click('#agent-center')
  await button(page, '记忆').click()
  await page.locator('.agentEntry summary').first().click()
  await page.locator('[aria-label="记忆内容"]').first().fill('今天的海风很温柔')
  await button(page, '保存记忆').click()
  await page.getByText('今天的海风很温柔', { exact: false }).first().waitFor()
  await button(page, '授权').click()
  await page.screenshot({ path: 'checks/autonomy-phone.jpg' })
  await button(page, '动态').click()
  await page.click('#toggle-agency')
  await page.getByText('未托管', { exact: true }).waitFor()
  await page.click('#leave')
  assert.deepEqual(errors, [])
  console.log(
    'PASS autonomous resident, persona, observe, handoff, manual input, offline, return, memory and disable',
  )
} catch (e) {
  await page.screenshot({ path: 'checks/autonomy-error.jpg' })
  console.log(await page.locator('body').innerText())
  throw e
} finally {
  await browser.close()
}
