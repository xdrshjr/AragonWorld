// 端到端回归：登录进度反馈、停用文案、超时可重试、慢取票重连不被 4 s 打断。
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { mkdtempSync, unlinkSync, rmdirSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
import { open } from './browser.mjs'
import { watchTown } from './recovery.mjs'

const dir = mkdtempSync(join(tmpdir(), 'bay-auth-'))
const db = join(dir, 'auth.sqlite3')
const python = existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python'
const server = spawn(python, ['preview.py', '--port', '0', '--no-browser', '--stop-on-eof'], {
  env: { ...process.env, BAY_DB: db, DATABASE_URL: '', REDIS_URL: '', BAY_GUESTS: '1' },
  stdio: ['pipe', 'pipe', 'inherit'],
  windowsHide: true,
})
const exit = once(server, 'exit')
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
let browser

async function startServer() {
  const lines = createInterface({ input: server.stdout })
  for await (const line of lines) {
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+\//)
    if (!url) continue
    process.env.BAY_URL = url[0]
    break
  }
  if (!process.env.BAY_URL) throw Error('Python failed to start')
  server.stdout.resume()
  for (let i = 0; i < 100; i++) {
    if (await fetch(process.env.BAY_URL + 'api/health').then((r) => r.ok).catch(() => false)) break
    await sleep(100)
  }
}

async function load(p) {
  await p.goto(process.env.BAY_URL)
  await p.waitForFunction(() => window.bay?.state?.ready, null, { timeout: 30000 })
  await p.waitForTimeout(400)
}

async function openAccount(p) {
  await p.click('#account')
  await p.waitForSelector('.accountBox form')
}

async function fillLogin(p, username, password) {
  await p.fill('.accountBox [name=username]', username)
  await p.fill('.accountBox [name=password]', password)
}

function loginButton(p) {
  return p.locator('.accountBox form button')
}

async function submitThree(p) {
  await p.evaluate(() => {
    const form = document.querySelector('.accountBox form')
    form.requestSubmit()
    form.requestSubmit()
    form.requestSubmit()
  })
}

async function registerAccount(p) {
  const creds = { username: 'reader_' + Math.random().toString(36).slice(2, 8), password: 'pw-' + Math.random().toString(36).slice(2, 14) }
  const res = await p.request.post(process.env.BAY_URL + 'api/auth/register', { data: creds })
  assert.equal(res.status(), 201)
  return creds
}

async function T1() {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  p.on('pageerror', (e) => console.log('pageerror', e))
  let logins = 0
  p.on('request', (r) => {
    if (r.url().includes('/api/auth/login')) logins++
  })
  await p.route('**/api/auth/login', async (route) => {
    await sleep(3000)
    await route.continue().catch(() => {})
  })
  await load(p)
  await openAccount(p)
  await fillLogin(p, 't1_user', 'password123')
  await submitThree(p)
  await p.waitForTimeout(200)
  const button = loginButton(p)
  assert.equal((await button.textContent()).trim(), '登录中…')
  assert.equal(await button.isDisabled(), true)
  assert.equal(await button.getAttribute('aria-busy'), 'true')
  const status = p.locator('#account-status')
  assert.equal(await status.isVisible(), true)
  assert.match(await status.textContent(), /正在登录/)
  await p.waitForTimeout(500)
  assert.equal(logins, 1, 'lock should dedupe 3 synchronous submits into 1 request')
  await p.close()
  console.log('PASS T1 login progress feedback and dedupe')
}

async function T2() {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  await p.route('**/api/auth/login', async (route) => {
    await sleep(4500)
    await route.continue().catch(() => {})
  })
  await load(p)
  await openAccount(p)
  await fillLogin(p, 't2_user', 'password123')
  await p.evaluate(() => document.querySelector('.accountBox form').requestSubmit())
  await p.waitForFunction(
    () => /已等待/.test(document.querySelector('#account-status')?.textContent || ''),
    null,
    { timeout: 6000 },
  )
  const text = await p.locator('#account-status').textContent()
  assert.match(text, /已等待\s*\d+\s*秒/)
  await p.close()
  console.log('PASS T2 slow wait hint shows elapsed seconds')
}

async function T3() {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  await p.route('**/api/auth/login', (route) =>
    route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ detail: '账号已停用，请联系管理员恢复' }),
    }),
  )
  await load(p)
  await openAccount(p)
  await fillLogin(p, 't3_user', 'password123')
  await p.evaluate(() => document.querySelector('.accountBox form').requestSubmit())
  const alert = p.locator('.accountBox p[role="alert"]')
  await alert.waitFor()
  assert.equal((await alert.textContent()).trim(), '账号已停用，请联系管理员恢复')
  const button = loginButton(p)
  assert.equal((await button.textContent()).trim(), '登录')
  assert.equal(await button.isDisabled(), false)
  await p.evaluate(() => document.querySelector('.accountBox form').requestSubmit())
  await p.waitForTimeout(300)
  await p.close()
  console.log('PASS T3 disabled guidance renders and button unlocks')
}

async function T4() {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  await load(p)
  await p.clock.install()
  await p.route('**/api/auth/login', () => {})
  await openAccount(p)
  await fillLogin(p, 't4_user', 'password123')
  await p.evaluate(() => document.querySelector('.accountBox form').requestSubmit())
  await p.waitForTimeout(100)
  await p.clock.fastForward(61000)
  const alert = p.locator('.accountBox p[role="alert"]')
  await alert.waitFor({ timeout: 5000 })
  assert.match(await alert.textContent(), /请求超时/)
  const button = loginButton(p)
  assert.equal((await button.textContent()).trim(), '登录')
  assert.equal(await button.isDisabled(), false)
  await p.close()
  console.log('PASS T4 timeout error is retryable (fake clock)')
}

async function T5() {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  await watchTown(p)
  await registerAccount(p)
  await load(p)
  await p.click('#enter')
  await p.click('#join')
  await p.waitForFunction(() => window.frame?.uid, null, { timeout: 20000 })
  const before = await p.evaluate(() => window.frame.uid)
  let tickets = 0
  await p.route('**/api/tickets', async (route) => {
    tickets++
    await sleep(6500)
    await route.continue().catch(() => {})
  })
  const started = Date.now()
  await p.evaluate(() => window.testSocket.close(4100, 'test interruption'))
  await p.waitForFunction((old) => window.frame?.uid && window.frame.uid !== old, before, {
    timeout: 20000,
  })
  const elapsed = Date.now() - started
  assert.ok(elapsed < 20000, `reconnect took ${elapsed} ms`)
  const body = await p.locator('body').textContent()
  assert.ok(!body.includes('重连超时'), 'should not report reconnect timeout')
  assert.equal(tickets, 1, 'slow ticket request must succeed on first reconnect attempt')
  await p.close()
  console.log('PASS T5 slow 6.5 s ticket reconnect survives (attempt 1)')
}

async function T6() {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  await watchTown(p)
  await registerAccount(p)
  await load(p)
  await p.click('#enter')
  await p.click('#join')
  await p.waitForFunction(() => window.frame?.uid, null, { timeout: 20000 })
  let tickets = 0
  p.on('request', (r) => {
    if (r.url().includes('/api/tickets')) tickets++
  })
  await p.route('**/api/tickets', (route) => route.abort())
  await p.evaluate(() => window.testSocket.close(4100, 'test interruption'))
  await p.getByText(/重连超时，请重新进入小镇恢复进度/).waitFor({ timeout: 30000 })
  assert.ok(tickets >= 1 && tickets <= 6, `expected at most 6 ticket requests, got ${tickets}`)
  await p.close()
  console.log('PASS T6 reconnect gives up after at most 6 attempts')
}

try {
  await startServer()
  ;({ browser } = await open(1280, 800))
  await T1()
  await T2()
  await T3()
  await T4()
  await T5()
  await T6()
  console.log('PASS auth-timeout all 6 scenarios')
} finally {
  await browser?.close().catch(() => {})
  server.stdin.end()
  await exit
  if (existsSync(db)) unlinkSync(db)
  rmdirSync(dir)
}
