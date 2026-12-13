import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { open } from './browser.mjs'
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
  const demo = { username: 'agent_demo', password: randomUUID() }
  await register(client.request, demo)
  const python=existsSync('.venv/Scripts/python.exe')?'.venv/Scripts/python.exe':'python'
  const check=`import asyncio,json,sys
sys.path.insert(0,'examples')
from agent import visit,AgentAccount
sample=json.load(sys.stdin)
client=AgentAccount(sample["api"])
client.login(sample["username"],sample["password"])
asyncio.run(visit(sample["url"],None,1.2,client.admission()))
client.logout()`
  const log=execFileSync(python,['-c',check],{windowsHide:true,input:JSON.stringify({...demo,api,url:env.BAY_WS_URL+'/ws/town'})})
  assert.match(log.toString(),/2 online.*Walk/)
  await page.waitForFunction(()=>window.bay.live.people.size===1)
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
  await admin.getByText('在线居民 · 2').waitFor()
  await admin.screenshot({ path: 'renders/admin.png' })
  await admin.getByText('账号与角色').click()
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
