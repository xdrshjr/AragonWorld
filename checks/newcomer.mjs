// 新用户首屏引导与注册流程验收：加载失败入口、19 位用户名不静默截断、
// 就绪落地卡、游客模式三态文案、已登录加载失败仍显示用户名、新手引导。
// 用法：node checks/newcomer.mjs
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { mkdtempSync, unlinkSync, rmdirSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
import { open } from './browser.mjs'

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const python = existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python'

async function startServer(guests) {
  const dir = mkdtempSync(join(tmpdir(), 'bay-newcomer-'))
  const db = join(dir, 'newcomer.sqlite3')
  const server = spawn(python, ['preview.py', '--port', '0', '--no-browser', '--stop-on-eof'], {
    env: { ...process.env, BAY_DB: db, DATABASE_URL: '', REDIS_URL: '', BAY_GUESTS: guests },
    stdio: ['pipe', 'pipe', 'inherit'],
    windowsHide: true,
  })
  let base = ''
  const lines = createInterface({ input: server.stdout })
  for await (const line of lines) {
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+\//)
    if (!url) continue
    base = url[0]
    break
  }
  if (!base) throw Error('Python failed to start')
  server.stdout.resume()
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + 'api/health').then((r) => r.ok).catch(() => false)) break
    await sleep(100)
  }
  return {
    base,
    async stop() {
      server.stdin.end()
      await once(server, 'exit')
      if (existsSync(db)) unlinkSync(db)
      rmdirSync(dir)
    },
  }
}

let browser
async function newPage(context, viewport = { width: 1440, height: 900 }) {
  const page = await context.newPage()
  await page.setViewportSize(viewport)
  const errors = []
  page.on('pageerror', (e) => {
    errors.push(String(e))
    console.log('pageerror', e)
  })
  return { page, errors }
}

async function waitError(page) {
  await page.waitForSelector('#loading', { timeout: 15000 })
  await page.waitForFunction(
    () => document.querySelector('#loading')?.getAttribute('data-phase') === 'error',
    null,
    { timeout: 40000 },
  )
}

function freshContext() {
  return browser.newContext({ viewport: { width: 1440, height: 900 } })
}

async function scenarioA(base) {
  // A.1 加载失败仍有登录 / 注册入口与产品说明
  {
    const context = await freshContext()
    const { page, errors } = await newPage(context)
    await page.route('**/*.glb*', (route) => route.abort())
    await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
    await waitError(page)
    assert.equal(await page.locator('#account').isVisible(), true, '加载失败时 #account 应可见')
    assert.equal(await page.locator('#account').isEnabled(), true, '加载失败时 #account 应可点击')
    assert.equal(await page.locator('#newcomer').isVisible(), true, '加载失败时 #newcomer 应可见')
    assert.equal(await page.locator('#newcomer-steps li').count(), 3, '玩法应为 3 步')
    const status = page.locator('#guest-status')
    assert.equal(await status.getAttribute('data-guests'), 'false')
    const statusText = await status.textContent()
    assert.match(statusText, /未开启游客模式/)
    assert.match(statusText, /必须先注册/)
    await page.click('#newcomer-register')
    await page.waitForSelector('.accountBox', { timeout: 5000 })
    assert.equal(await page.locator('#register-name').isVisible(), true, '注册页签应显示显示名输入')
    const hint = await page.locator('#newcomer .newcomer-intro').textContent()
    assert.match(hint, /玩家与自主 Agent/, '应有一句话产品说明')
    assert.deepEqual(errors, [])
    await context.close()
    console.log('PASS A.1 加载失败仍有入口、说明与 3 步玩法')
  }

  // A.2 19 位用户名注册不静默截断（界面路径）
  {
    const context = await freshContext()
    const { page, errors } = await newPage(context)
    await page.route('**/*.glb*', (route) => route.abort())
    await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
    await waitError(page)
    await page.click('#newcomer-register')
    await page.waitForSelector('.accountBox #register-name')
    const password = 'pw-' + Math.random().toString(36).slice(2, 14)
    await page.fill('.accountBox [name=username]', 'auditprobe_20261217')
    assert.equal(await page.inputValue('#register-name'), 'auditprobe_20261')
    const hint = page.locator('#register-name-hint')
    assert.equal(await hint.isVisible(), true, '超过 16 字符应显示截断提示')
    const hintText = await hint.textContent()
    assert.match(hintText, /16/)
    assert.match(hintText, /已填入前 16 个字符/)
    await page.fill('#register-name', '海风新人')
    await page.fill('.accountBox [name=password]', password)
    const [registered] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/auth/register')),
      page.locator('.accountBox form button').click(),
    ])
    assert.equal(registered.status(), 201, '注册应成功')
    await page.waitForFunction(
      () => /auditprobe_20261217/.test(document.querySelector('#account')?.textContent || ''),
      null,
      { timeout: 30000 },
    )
    await waitError(page)
    const me = await (await context.request.get(base + 'api/auth/me')).json()
    assert.equal(me.user.username, 'auditprobe_20261217')
    assert.equal(me.user.characters[0].profile.name, '海风新人')
    const accountText = (await page.locator('#account').textContent()) || ''
    assert.match(accountText, /auditprobe_20261217/, '重新加载后应显示登录用户名')
    assert.deepEqual(errors, [])
    await context.close()
    console.log('PASS A.2 19 位用户名注册显示提示并采用用户填写的角色名')
  }

  // A.3 就绪落地卡 + 关闭 + #enter 强制注册路径 + 与 #account/#enter 不重叠
  {
    for (const viewport of [
      { width: 1440, height: 900 },
      { width: 390, height: 844 },
    ]) {
      const context = await freshContext()
      const { page, errors } = await newPage(context, viewport)
      await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
      await page.waitForFunction(() => window.bay?.state?.ready, null, { timeout: 60000 })
      await page.waitForSelector('#welcome', { timeout: 5000 })
      assert.equal(await page.locator('#account').isVisible(), true)
      assert.equal(await page.locator('#welcome #newcomer-steps li').count(), 3)
      const status = page.locator('#welcome #guest-status')
      assert.equal(await status.getAttribute('data-guests'), 'false')
      assert.match((await status.textContent()) || '', /未开启游客模式/)
      const overlap = await page.evaluate(() => {
        const welcome = document.querySelector('#welcome').getBoundingClientRect()
        const account = document.querySelector('#account').getBoundingClientRect()
        const enter = document.querySelector('#enter').getBoundingClientRect()
        const share = (a, b) =>
          a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
        const style = getComputedStyle(document.querySelector('#welcome'))
        return {
          withAccount: share(welcome, account),
          withEnter: share(welcome, enter),
          position: style.position,
          zIndex: style.zIndex,
        }
      })
      assert.equal(overlap.position, 'fixed')
      assert.equal(overlap.zIndex, '3')
      assert.equal(overlap.withAccount, false, '落地卡不应与 #account 重叠')
      assert.equal(overlap.withEnter, false, '落地卡不应与 #enter 重叠')
      await page.click('#welcome-close')
      await page.waitForSelector('#welcome', { state: 'detached' })
      assert.equal(await page.locator('#enter').isEnabled(), true)
      await page.click('#enter')
      await page.waitForSelector('.accountBox', { timeout: 5000 })
      assert.equal(await page.locator('.accountBox #register-name').count(), 0, '点击 #enter 默认打开登录页签')
      assert.equal(await page.locator('.accountBox [name=username]').isVisible(), true)
      await page.click('.accountBox .dismiss')
      await page.click('#account')
      await page.waitForSelector('.accountBox #auth-guests')
      assert.equal(await page.locator('#auth-guests').getAttribute('data-guests'), 'false')
      assert.match((await page.locator('#auth-guests').textContent()) || '', /未开启游客模式/)
      assert.deepEqual(errors, [])
      await context.close()
      console.log('PASS A.3/A.4 就绪落地卡、关闭、#enter 强制登录与账号面板游客提示 (' + viewport.width + 'x' + viewport.height + ')')
    }
  }

  // A.5 账号态未知不谎报：me() 失败时 data-guests 必须为 unknown
  {
    const context = await freshContext()
    const { page, errors } = await newPage(context)
    await page.route('**/api/auth/me', (route) => route.abort())
    await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
    await page.waitForSelector('#loading', { timeout: 15000 })
    const status = page.locator('#guest-status')
    await page.waitForFunction(
      () => document.querySelector('#guest-status')?.getAttribute('data-guests') === 'unknown',
      null,
      { timeout: 5000 },
    )
    assert.match((await status.textContent()) || '', /正在确认游客模式/)
    await page.click('#newcomer-login')
    await page.waitForSelector('.accountBox #auth-guests')
    assert.equal(await page.locator('#auth-guests').getAttribute('data-guests'), 'unknown')
    assert.deepEqual(errors, [])
    await context.close()
    console.log('PASS A.5 me() 失败时游客模式为 unknown，不谎报 false')
  }

  // A.6 已登录用户加载失败仍显示自己的用户名
  {
    const context = await freshContext()
    const registered = await context.request.post(base + 'api/auth/register', {
      data: { username: 'newcomer_probe', password: 'pw-' + Math.random().toString(36).slice(2, 14) },
    })
    assert.equal(registered.status(), 201)
    const { page, errors } = await newPage(context)
    await page.route('**/*.glb*', (route) => route.abort())
    await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
    await waitError(page)
    const accountText = (await page.locator('#account').textContent()) || ''
    assert.match(accountText, /newcomer_probe/, '已登录用户加载失败后 #account 应显示用户名')
    await page.click('#account')
    await page.waitForSelector('.accountBox h2')
    assert.match((await page.locator('.accountBox h2').textContent()) || '', /newcomer_probe 的角色/)
    assert.equal(await page.locator('#register-name').count(), 0, '应为已登录视图')
    assert.deepEqual(errors, [])
    await context.close()
    console.log('PASS A.6 已登录用户加载失败仍显示用户名与角色列表')
  }
}

async function scenarioB(base) {
  const context = await freshContext()
  const { page, errors } = await newPage(context)
  await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
  await page.waitForFunction(() => window.bay?.state?.ready, null, { timeout: 60000 })
  await page.waitForSelector('#welcome', { timeout: 5000 })
  const status = page.locator('#welcome #guest-status')
  assert.equal(await status.getAttribute('data-guests'), 'true')
  assert.match((await status.textContent()) || '', /已开启游客模式/)
  await page.click('#enter')
  await page.waitForSelector('#join', { timeout: 5000 })
  await page.click('#join')
  await page.waitForSelector('#outing', { timeout: 20000 })
  // 首次入场自动展开新手引导
  await page.waitForSelector('#guide-steps', { timeout: 5000 })
  assert.equal(await page.locator('#guide-steps li').count(), 3)
  assert.equal(await page.locator('#guide').isVisible(), true)
  await page.click('#guide-done')
  await page.waitForSelector('#guide-steps', { state: 'detached' })
  const remembered = await page.evaluate(() => localStorage.getItem('bay.guide.v1'))
  assert.equal(remembered, '1')
  await page.click('#guide')
  await page.waitForSelector('#guide-steps', { timeout: 5000 })
  assert.equal(await page.locator('#guide-steps li').count(), 3)
  await page.click('.trip .tripTitle button')
  await page.reload({ waitUntil: 'domcontentloaded' })
  await page.waitForFunction(() => window.bay?.state?.ready, null, { timeout: 60000 })
  await page.click('#enter')
  await page.waitForSelector('#join', { timeout: 5000 })
  await page.click('#join')
  await page.waitForSelector('#outing', { timeout: 20000 })
  assert.equal(await page.locator('#guide-steps').count(), 0, '已看过引导不应再次自动展开')
  assert.deepEqual(errors, [])
  await context.close()
  console.log('PASS B 游客模式文案、#join 游客路径、首次自动展开引导与记忆')
}

async function scenarioBAccount(base) {
  const context = await freshContext()
  const { page, errors } = await newPage(context)
  await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 60000 })
  await page.waitForFunction(() => window.bay?.state?.ready, null, { timeout: 60000 })
  await page.click('#account')
  await page.waitForSelector('.accountBox #auth-guests')
  assert.equal(await page.locator('#auth-guests').getAttribute('data-guests'), 'true')
  assert.match((await page.locator('#auth-guests').textContent()) || '', /已开启游客模式/)
  assert.deepEqual(errors, [])
  await context.close()
  console.log('PASS B.2 账号面板游客模式提示为 true')
}

try {
  ;({ browser } = await open(1440, 900))
  const a = await startServer('0')
  try {
    await scenarioA(a.base)
  } finally {
    await a.stop()
  }
  const b = await startServer('1')
  try {
    await scenarioB(b.base)
    await scenarioBAccount(b.base)
  } finally {
    await b.stop()
  }
  console.log('PASS newcomer all scenarios')
} finally {
  await browser?.close().catch(() => {})
}
