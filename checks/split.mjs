import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { open } from './browser.mjs'
import { watchTown, exerciseRecovery } from './recovery.mjs'
import assert from 'node:assert/strict'
const project = 'bay-test-' + randomUUID()
const base = 'http://127.0.0.1:19080/',
  adminURL = 'http://127.0.0.1:19081',
  api = 'http://127.0.0.1:19082'
const env = {
  ...process.env,
  BAY_API_URL: api,
  BAY_WS_URL: 'ws://127.0.0.1:19083',
  BAY_ASSET_URL: 'http://127.0.0.1:19084',
  BAY_ORIGINS: base.slice(0, -1) + ',' + adminURL,
  BAY_SECURE_COOKIE: '0',
  DATABASE_URL: '',
  REDIS_URL: '',
  BAY_ROOM: project,
}
const compose = (...args) =>
  execFileSync(
    'docker',
    ['compose', '-p', project, '-f', 'deploy/compose.yml', '-f', 'deploy/test.yml', ...args],
    { env, windowsHide: true, stdio: 'inherit' },
  )
process.env.BAY_URL = base
const { browser, page, visit, errors } = await open(1366, 850)
const player = { username: 'traveler', password: randomUUID() },
  operator = { username: 'operator', password: randomUUID() }
let agent
try {
  // 前端产物已改成在镜像里构建，先把七个服务的镜像建出来；
  // 后面 game 的强制重启继续用 --no-build 复用同一批镜像。
  compose('build')
  compose('up', '-d', '--wait', '--no-build')
  const admin = await browser.newPage({ viewport: { width: 1400, height: 900 } })
  admin.on('pageerror', (e) => errors.push(e.message))
  const client = await browser.newContext()
  const register = async (ctx, creds) => {
    const r = await ctx.post(api + '/api/auth/register', { data: creds })
    assert.equal(r.status(), 201)
    return await r.json()
  }
  await register(admin.request, operator)
  compose('exec', '-T', 'api', 'python', '-m', 'backend.manage', 'promote', operator.username)
  await watchTown(page)
  await visit()
  await page.click('#account')
  await page.click('#switch-auth')
  await page.fill('[name=username]', player.username)
  await page.fill('[name=password]', player.password)
  await page.locator('.accountBox form button').click()
  await page.waitForSelector('#account:has-text("traveler")')
  await page.click('#account')
  await page.fill('#new-character', '晴天')
  await page.locator('.accountBox form button').click()
  await page.waitForFunction(
    () => window.bay?.state?.ready && !document.querySelector('.accountBox'),
  )
  await page.click('#enter')
  assert.equal(await page.inputValue('#nickname'), '晴天')
  await page.click('#join')
  await page.waitForFunction(() => window.bay.live.people.size === 1)
  assert.equal((await page.request.get(api + '/api/admin/overview')).status(), 403)
  await page.getByText('手记', { exact: true }).click()
  await page.locator('summary').click()
  await page.click('#allow')
  await page.waitForSelector('#cancel')
  const pyro = existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python'
  const delegated = execFileSync(
    pyro,
    [
      '-c',
      `import asyncio,json,sys
sys.path.insert(0,"examples")
from town import TownAgent
from client import AgentAccount
sample=json.load(sys.stdin.buffer)
client=AgentAccount(sample["api"])
u=client.login(sample["username"],sample["password"])
character=next(c["character_id"] for c in u["characters"] if c["profile"]["name"]==sample["name"])
async def run():
    async with TownAgent(sample["url"],client.admission(character),attach=True) as bot:
        initial=await bot.observe()
        assert initial["control"]=="remote" and not initial["people"]
        assert initial["social"] is None
        assert initial["economy"] is None
        assert await bot.social("open",character)=="请使用已登录的独立角色"
        await bot.navigate("bench4")
        await bot.cancel()
        await bot.say("Hi!")
        await bot.wave()
        await bot.meet()
        while True:
            state=await bot.observe()
            assert state["meeting"]
            if state["ready"]: break
        await bot.interact("cafe")
        print("FINISHED")
asyncio.run(run())
client.logout()`,
    ],
    {
      windowsHide: true,
      timeout: 30000,
      input: JSON.stringify({ ...player, name: '晴天', api, url: env.BAY_WS_URL + '/ws/town' }),
    },
  )
  assert.match(delegated.toString(), /FINISHED/)
  await page.waitForFunction(() => bay.live.people.size === 1 && !document.querySelector('#cancel'))
  await page.click('#leave')
  await page.waitForTimeout(500)
  await page.click('#enter')
  await page.click('#join')
  await page.getByText('手记', { exact: true }).click()
  await page
    .locator('.trip')
    .getByText(/赴约成功/)
    .waitFor()
  await page.getByText('手记', { exact: true }).click()
  await exerciseRecovery(page, () => {
    compose('kill', '-s', 'SIGKILL', 'game')
    compose('up', '-d', '--no-build', '--no-deps', 'game')
  })
  await page.click('#market')
  await page.click('#work-mail')
  await page.click('#job-step')
  await page.getByRole('button', { name: '前往邮局 ›' }).click()
  await page.click('#job-step')
  await page.locator('#coins').filter({ hasText: /^12$/ }).waitFor()
  await page.getByRole('button', { name: '商店', exact: true }).click()
  await page.locator('[data-good="card"]').getByRole('button', { name: '购买' }).click()
  await page.evaluate(() => {
    const socket = window.testSocket
    const send = socket.send.bind(socket)
    socket.send = (data) => {
      if (JSON.parse(data).action === 'buy') window.purchase = data
      send(data)
    }
  })
  await page.click('#confirm-purchase')
  await page.locator('#coins').filter({ hasText: /^9$/ }).waitFor()
  const oldUid = await page.evaluate(() => window.frame.uid)
  compose('kill', '-s', 'SIGKILL', 'game')
  compose('up', '-d', '--no-build', '--no-deps', 'game')
  await page.waitForFunction((old) => window.frame.uid !== old, oldUid, { timeout: 20000 })
  await page.evaluate(() => window.testSocket.send(window.purchase))
  await page.click('#market')
  await page.getByRole('button', { name: '背包', exact: true }).click()
  await page.getByText('风景明信片 × 1', { exact: true }).waitFor()
  await page.locator('#coins').filter({ hasText: /^9$/ }).waitFor()
  await page.click('#market')
  assert.equal((await page.request.get(api + '/api/admin/economy')).status(), 403)
  const economic = await (await admin.request.get(api + '/api/admin/economy')).json()
  const purchases = economic.entries.filter((e) => e.action === 'buy' && e.kind === 'player')
  assert.equal(purchases.length, 1)
  assert.equal(purchases[0].balance, 9)
  console.log('PASS PostgreSQL wallet, shop debit, restart and replay')
  const homeButton = (name) => page.getByRole('button', { name, exact: true })
  await page.click('#housing')
  await homeButton('使用悬浮板').click()
  await homeButton('收起悬浮板').waitFor()
  await homeButton('前往住宅入口').click()
  await homeButton('进入我的家').click()
  await page.waitForFunction(() => bay.state.indoor)
  await page.click('#housing')
  await homeButton('收纳').click()
  await page.waitForFunction(
    () => bay.state.revision === 1 || window.frame.notice?.includes('冲突'),
  )
  assert.equal(await page.evaluate(() => bay.state.revision), 1)
  await page.selectOption('[aria-label="选择家具"]', 'lamp')
  await page.waitForTimeout(250)
  await homeButton('收纳').click()
  await page.waitForFunction(() => bay.state.revision === 2)
  const homeUid = await page.evaluate(() => window.frame.uid)
  compose('kill', '-s', 'SIGKILL', 'game')
  compose('up', '-d', '--no-build', '--no-deps', 'game')
  await page.waitForFunction((old) => window.frame.uid !== old, homeUid, { timeout: 20000 })
  const restored = await page.evaluate(() => window.firstFrame)
  assert.equal(restored.home.owner, null)
  assert.deepEqual([restored.x, restored.z], restored.home.door)
  await page.click('#housing')
  await homeButton('进入我的家').click()
  await page.waitForFunction(() => bay.state.indoor && bay.state.revision === 2)
  assert.equal(await page.evaluate(() => bay.scene.getObjectByName('sofa').visible), false)
  assert.equal(await page.evaluate(() => bay.scene.getObjectByName('lamp').visible), false)
  await page.click('#exit-home')
  await page.waitForFunction(() => !bay.state.indoor)
  console.log('PASS PostgreSQL home, world restart at entrance and restored furniture')
  const demo = { username: 'agent_demo', password: randomUUID() }
  await register(client.request, demo)
  const python = existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python'
  const check = `import asyncio,json,sys
sys.path.insert(0,'examples')
from agent import visit,AgentAccount
sample=json.load(sys.stdin)
client=AgentAccount(sample["api"])
client.login(sample["username"],sample["password"])
asyncio.run(visit(sample["url"],None,1.2,client.admission()))
client.logout()`
  const log = execFileSync(python, ['-c', check], {
    windowsHide: true,
    input: JSON.stringify({ ...demo, api, url: env.BAY_WS_URL + '/ws/town' }),
  })
  assert.match(log.toString(), /2 online.*Walk/)
  await page.waitForFunction(() => window.bay.live.people.size === 1)
  const grant = await (
    await client.request.post(api + '/api/tickets', { data: { kind: 'agent' } })
  ).json()
  agent = new WebSocket(env.BAY_WS_URL + '/ws/town')
  await new Promise((resolve, reject) => {
    agent.onopen = () => {
      agent.send(JSON.stringify({ type: 'join', v: 2, ticket: grant.ticket }))
      resolve()
    }
    agent.onerror = reject
  })
  await page.waitForFunction(() => window.bay.live.people.size === 2)
  await admin.goto(adminURL)
  await admin.fill('[name=username]', operator.username)
  await admin.fill('[name=password]', operator.password)
  await admin.locator('form button').click()
  await admin.waitForSelector('.world')
  await admin.getByText('在线居民 · 8').waitFor()
  const marker = admin.locator('svg g').filter({ hasText: '晴天' }).last()
  const before = await marker.getAttribute('transform')
  await page.click('#outing')
  await page.selectOption('[aria-label="约见地点"]', 'bench4')
  await page.click('#navigate')
  await admin.waitForFunction(
    (old) =>
      Array.from(document.querySelectorAll('svg g')).some(
        (el) => el.textContent.trim() === '晴天' && el.getAttribute('transform') !== old,
      ),
    before,
    { timeout: 12000 },
  )
  await admin.screenshot({ path: 'renders/admin.png' })
  await page.waitForSelector('#cancel', { state: 'hidden' })
  await page.click('#daybook')
  // Pick a public resident, as any particular citizen might be visiting a home.
  const citizen = await page.evaluate(
    () =>
      window.frame.life.npcs.find(
        (n) => !n.indoor && !n.paused && !n.status.includes('约') && !n.status.includes('伙伴'),
      ).id,
  )
  await page.click('[data-npc="' + citizen + '"]')
  if (await page.locator('#go-npc').count()) {
    await page.click('#go-npc')
    await page.waitForSelector('#cancel')
    await page.waitForSelector('#cancel', { state: 'hidden' })
    await page.click('#daybook')
    await page.click('[data-npc="' + citizen + '"]')
  }
  await page.click('#talk-coffee')
  await page.locator('.toast').filter({ hasText: '初次见面' }).waitFor()
  await admin.getByRole('button', { name: '小镇日程' }).click()
  await admin.getByText('居民对话', { exact: true }).waitFor()
  await admin.getByText(/初识 → 聊咖啡/).waitFor()
  await admin.screenshot({ path: 'checks/life-admin.jpg' })
  await page.click('#social')
  await page.locator('.socialCard').getByText('独立 Agent', { exact: true }).waitFor()
  let social
  agent.onmessage = ({ data }) => {
    const view = JSON.parse(data).self?.social
    if (view) social = view
  }
  await page
    .locator('.socialCard')
    .filter({ hasText: '独立 Agent' })
    .getByRole('button', { name: '加好友' })
    .click()
  for (let i = 0; i < 50 && !social; i++) await page.waitForTimeout(100)
  const playerId = Object.keys(social.contacts).find((k) => k.length === 32)
  assert.equal(social.contacts[playerId].status, 'incoming')
  agent.send(JSON.stringify({ type: 'social', action: 'accept', target: playerId }))
  await page.getByRole('button', { name: '私聊' }).click()
  agent.send(
    JSON.stringify({
      type: 'social',
      action: 'message',
      target: playerId,
      text: 'hello from the agent',
    }),
  )
  await page.getByText('hello from the agent').waitFor()
  await page.getByRole('button', { name: '举报', exact: true }).click()
  await page.fill('[aria-label="举报说明"]', '测试重复邀请')
  await page.getByRole('button', { name: '确认举报' }).click()
  await admin.getByRole('button', { name: '举报审核' }).click()
  await admin.getByText('测试重复邀请').waitFor()
  const overview = await (await admin.request.get(api + '/api/admin/overview')).json()
  assert.ok(!JSON.stringify(overview).includes('hello from the agent'))
  const report = overview.reports[0]
  assert.equal(report.kind, 'agent')
  const decision = () =>
    page.request.put(api + '/api/admin/reports/' + report.id, { data: { status: '已处理' } })
  assert.equal((await decision()).status(), 403)
  await admin.getByRole('button', { name: '未采纳' }).click()
  await admin.getByRole('button', { name: /确\s*定/ }).click()
  await admin
    .getByRole('row')
    .filter({ hasText: '测试重复邀请' })
    .getByText('operator', { exact: false })
    .waitFor()
  await admin.screenshot({ path: 'checks/social-admin.jpg' })
  await admin.getByRole('button', { name: '经济与订单' }).click()
  await admin.getByText('买到风景明信片', { exact: false }).first().waitFor()
  await admin.screenshot({ path: 'checks/economy-admin.jpg' })
  const order = purchases[0].order_id
  await admin.fill('[placeholder="输入完整订单号"]', order)
  await admin.press('[placeholder="输入完整订单号"]', 'Enter')
  await admin.waitForFunction(() => document.querySelectorAll('tr.ant-table-row').length === 1)
  await admin.getByText(order, { exact: true }).waitFor()
  console.log('PASS Agent friendship, private message, report review and non-admin isolation')
  await page.click('#agent-center')
  await page.click('#toggle-agency')
  await page.waitForSelector('#take-control')
  assert.equal((await page.request.get(api + '/api/admin/agents')).status(), 403)
  await admin.getByRole('button', { name: '全天托管' }).click()
  await admin.getByText('世界调度', { exact: true }).waitFor()
  await admin.getByText('托管 · 已连接', { exact: true }).waitFor()
  await admin.screenshot({ path: 'checks/agents-admin.jpg' })
  assert.equal((await page.request.get(api + '/api/admin/npcs')).status(), 403)
  await admin.getByRole('button', { name: 'NPC 管理' }).click()
  const kai = admin.locator('[data-citizen=Kai]')
  await admin.getByText('6 / 6 运行中', { exact: false }).waitFor()
  await admin.screenshot({ path: 'checks/npc-admin.jpg', fullPage: true })
  await kai.getByRole('button', { name: /暂\s*停/ }).click()
  await kai.locator('.ant-tag').filter({ hasText: '已暂停' }).waitFor()
  await kai.getByRole('button', { name: /恢\s*复/ }).click()
  await kai.getByText('本地规则', { exact: true }).waitFor()
  await kai.getByText('配置与记录').click()
  await admin.locator('.npc-edit textarea').first().fill('喜欢听邻居分享旅行故事')
  await admin.screenshot({ path: 'checks/npc-edit.jpg', animations:'disabled' })
  await admin.getByText('保存配置').click()
  await admin.locator('.npc-edit').waitFor({ state: 'hidden' })
  await kai.getByText('本地规则', { exact: true }).waitFor()
  await kai.getByText('配置与记录').click()
  await admin.waitForFunction(
    () => document.querySelector('.npc-edit textarea')?.value === '喜欢听邻居分享旅行故事',
  )
  await admin.keyboard.press('Escape')
  console.log('PASS NPC dashboard, permissions, pause/resume and persistent persona')
  const original = await page.evaluate(() => window.frame.uid)
  compose('kill', '-s', 'SIGKILL', 'game')
  compose('up', '-d', '--no-build', '--no-deps', 'game')
  await page.waitForFunction((old) => window.frame.uid !== old, original, { timeout: 24000 })
  await page.waitForSelector('#take-control')
  await page.click('#take-control')
  await page.waitForSelector('#give-control')
  console.log('PASS PostgreSQL autonomous restart, player takeover and admin roster')
  await admin.getByRole('button', { name: '账号与角色' }).click()
  await admin.getByRole('row').filter({ hasText: 'traveler' }).getByRole('button').click()
  await admin.getByRole('button', { name: /确\s*定/ }).click()
  await page.waitForSelector('#enter')
  await admin.getByText('操作记录').click()
  await admin.getByText('停用', { exact: true }).waitFor()
  assert.deepEqual(errors, [])
  console.log(
    'PASS separate game, admin, API, world, assets, PostgreSQL and Redis; account, second character, Agent, admin map and suspension',
  )
} finally {
  agent?.close()
  await browser.close()
  compose('down', '-v')
}
