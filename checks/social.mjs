import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { open } from './browser.mjs'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { existsSync } from 'node:fs'
const { page, browser, errors } = await open(1366, 850)
const phone = await browser.newPage({
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  isMobile: true,
})
phone.on('pageerror', (e) => errors.push(String(e)))
const url = process.env.BAY_URL
const button = (p, name) => p.getByRole('button', { name, exact: true })
const state = new Map()
let bot
async function join(p, username, nickname) {
  const result = await p.request.post(url + 'api/auth/register', {
    data: { username, password: randomUUID() },
  })
  assert.equal(result.status(), 201)
  p.on('websocket', (s) =>
    s.on('framereceived', ({ payload }) => {
      const msg = JSON.parse(payload)
      if (msg.type === 'state') state.set(p, msg.self)
    }),
  )
  p.setDefaultTimeout(14000)
  await p.goto(url)
  await p.waitForFunction(() => window.bay?.state?.ready)
  await p.click('#enter')
  await p.fill('#nickname', nickname)
  await p.click('#join')
  await p.click('#social')
}
try {
  await join(page, 'sea_salt', '海盐')
  await join(phone, 'postcard', '小满')
  await button(page.locator('.socialCard').filter({ hasText: '小满' }), '加好友').click()
  await button(phone.locator('.socialCard').filter({ hasText: '海盐' }), '同意好友').click()
  await button(page, '私聊').click()
  await page.fill('[aria-label="私信内容"]', '小满，去咖啡馆一起盖章吗？')
  await button(page, '发送').click()
  await button(phone, '私聊 · 1').click()
  await phone.getByText('小满，去咖啡馆一起盖章吗？').waitFor()
  await phone.fill('[aria-label="私信内容"]', '好呀，我带上明信片！')
  await button(phone, '发送').click()
  await page.getByText('好呀，我带上明信片！').waitFor()
  assert.ok(!state.get(page).messages.some((m) => m.text.includes('带上明信片')))
  await phone.screenshot({ path: 'checks/social-phone.jpg' })
  for (const p of [phone, page]) await button(p, '← 返回').click()
  await button(page, '邀请组队').click()
  await button(phone, '加入小队').click()
  await button(page, '发起共同委托').waitFor()
  await page.screenshot({ path: 'checks/social.jpg' })
  await phone.click('#social')
  await button(page, '发起共同委托').click()
  await button(phone, '接受').click()
  await button(page, '共同签到').click()
  await page.getByText('已签到，等待队友', { exact: true }).first().waitFor()
  assert.equal(state.get(page).stamps, 0)
  await button(phone, '共同签到').click()
  for (const p of [page, phone]) {
    await p.locator('.toast').filter({ hasText: '共同委托完成' }).waitFor()
    assert.equal(state.get(p).stamps, 1)
  }
  assert.equal(state.get(phone).last_award.task, state.get(page).last_award.task)
  await page.click('#social')
  await page
    .locator('.socialCard')
    .filter({ hasText: '小满' })
    .getByText('屏蔽', { exact: true })
    .click()
  await button(page, '确认屏蔽').click()
  await button(page, '退出小队').waitFor({ state: 'hidden' })
  await page.locator('.neighbours').getByText('屏蔽', { exact: true }).click()
  await button(page, '解除屏蔽').waitFor()
  await phone.click('#leave')
  const account = await browser.newContext()
  assert.equal(
    (
      await account.request.post(url + 'api/auth/register', {
        data: { username: 'town_helper', password: randomUUID() },
      })
    ).status(),
    201,
  )
  const grant = await (
    await account.request.post(url + 'api/tickets', { data: { kind: 'agent' } })
  ).json()
  const leader = await page.inputValue('[aria-label="我的角色 ID"]')
  const python = existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python'
  bot = spawn(
    python,
    [
      '-c',
      `import asyncio,sys,json
sys.path.insert(0,'examples')
from town import teammate
asyncio.run(teammate(**json.load(sys.stdin)))`,
    ],
    { windowsHide: true, stdio: ['pipe', 'pipe', 'inherit'] },
  )
  let log = ''
  bot.stdout.on('data', (chunk) => (log += chunk))
  const exited = once(bot, 'exit')
  bot.stdin.end(
    JSON.stringify({
      url: url.replace('http:', 'ws:') + 'ws/town',
      admission: { type: 'join', v: 2, ticket: grant.ticket },
      leader,
    }),
  )
  await page.locator('.neighbours button').first().click()
  await page.getByText('独立 Agent', { exact: true }).waitFor()
  await button(page, '邀请组队').click()
  await button(page, '发起共同委托').click()
  await button(page, '共同签到').click()
  await page.getByText('手记', { exact: true }).click()
  await page.locator('#stamps').filter({ hasText: '2 枚' }).waitFor()
  assert.equal((await exited)[0], 0)
  assert.match(log, /Team stamp received/)
  console.log('PASS independent Python teammate and browser player completed a commission')
  assert.deepEqual(errors, [])
  console.log(
    'PASS social desktop + phone, friends, direct messages, team confirmation, shared stamps and block',
  )
} finally {
  if (bot && bot.exitCode === null) bot.kill()
  await browser.close()
}
