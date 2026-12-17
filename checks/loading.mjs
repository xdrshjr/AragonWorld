// A7：验证首页加载的进度、错误分类、空闲超时与断点续传（重试不整页刷新）。
// 用法：BAY_URL=http://127.0.0.1:8000 node checks/loading.mjs
import assert from 'node:assert/strict'
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { open } from './browser.mjs'

const base = (process.env.BAY_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

const { browser, page } = await open(1440, 900)
const glbRequests = []
let blocking = true
let blockedUrl = ''

// 只针对「第一个被请求的 GLB」持续 abort 直到错误态出现（AssetLoader 默认重试 2 次，
// 每次尝试都会被截断，最终进入 error）；得到断点状态后再放行并点击重试。
try {
  await page.route('**/*.glb*', (route) => {
    const url = route.request().url()
    glbRequests.push(url)
    if (!blockedUrl) blockedUrl = url
    if (blocking && url === blockedUrl) return route.abort()
    return route.continue()
  })
  await page.goto(base + '/', { waitUntil: 'domcontentloaded', timeout: 60000 })
  await page.waitForSelector('#loading', { timeout: 15000 })
  await page.waitForFunction(
    () => document.querySelector('#loading')?.getAttribute('data-phase') === 'error',
    null,
    { timeout: 30000 },
  )
  const probe = await page.evaluate(() => ({
    phase: document.querySelector('#loading')?.getAttribute('data-phase'),
    loaded: Number(document.querySelector('#loading')?.getAttribute('data-loaded') || 0),
    total: Number(document.querySelector('#loading')?.getAttribute('data-total') || 0),
    title: document.querySelector('#loading .load-error strong')?.textContent || '',
    text: document.querySelector('#loading')?.textContent || '',
  }))
  assert.equal(probe.total, 49, '总资产数应为 49，实际 ' + probe.total)
  // 错误文案准确：不含「Python 服务未启动」「Failed to fetch」主标题，详情含已加载数。
  assert.ok(!probe.text.includes('Python 服务未启动'), '不应误报 Python 服务未启动')
  assert.ok(!probe.title.includes('Failed to fetch'), '主标题不应是 Failed to fetch')
  assert.match(probe.title, /网络连接中断|加载超时|服务器|资源/, '错误文案应分类')
  assert.match(probe.text, new RegExp(probe.loaded + ' / 49'), '错误详情应包含已加载 n / 49')
  assert.ok(probe.text.includes('从断点继续'), '重试按钮应提示从断点继续')
  assert.ok(probe.loaded > 0, '已成功下载的资产应计入断点进度')

  // 点击 #retry：无整页刷新、已成功资产不重复请求，最终 ready 且 loaded 49。
  const before = await page.evaluate(() => location.href)
  const navEvents = []
  page.on('framenavigated', (frame) => {
    if (page.mainFrame() === frame) navEvents.push(frame.url())
  })
  blocking = false
  const beforeCount = glbRequests.length
  await page.click('#retry')
  await page.waitForFunction(
    () => window.bay?.state?.ready === true && window.bay.state.loaded === 49,
    null,
    { timeout: 60000 },
  )
  const after = await page.evaluate(() => location.href)
  assert.equal(after, before, '重试不应整页刷新（location.href 应不变）')
  assert.equal(navEvents.length, 0, '重试不应触发 framenavigated')
  const retried = glbRequests.slice(beforeCount)
  assert.ok(retried.length > 0, '重试应补缺失的 GLB')
  assert.ok(retried.length < 40, '重试不应重新下载全部 49 个 GLB，实际新请求 ' + retried.length)

  // 空闲超时：GLB 请求永不响应（无任何字节到达）→ 报「加载超时」。
  const idlePage = await browser.newPage()
  try {
    await idlePage.route('**/*.glb*', () => new Promise(() => {}))
    idlePage.goto(base + '/', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {})
    await idlePage.waitForFunction(
      () => document.querySelector('#loading')?.getAttribute('data-phase') === 'error',
      null,
      { timeout: 120000 },
    )
    const idleTitle = await idlePage.evaluate(
      () => document.querySelector('#loading .load-error strong')?.textContent || '',
    )
    assert.equal(idleTitle, '加载超时', '无字节到达应报加载超时，实际：' + idleTitle)
  } finally {
    await idlePage.close()
  }

  // 慢速持续有字节流动 > 20 s 不得报加载超时（P0-1）：
  // 启动一个把某个 GLB 以 100 ms/块 缓慢吐出的代理，超过空闲超时阈值仍应最终就绪。
  if (base.startsWith('http://127.0.0.1') || base.startsWith('http://localhost')) {
    const slow = await runSlowStream(base)
    assert.ok(slow.ready === true, '慢速持续流动应最终就绪，实际 phase=' + slow.phase)
    assert.ok(!slow.sawTimeout, '慢速持续流动不得出现加载超时')
    assert.ok(slow.elapsedMs > 20000, '用例应实际超过 20 s 空闲阈值，实际 ' + slow.elapsedMs)
  }

  console.log('PASS loading: 进度、错误分类、断点重试不刷新、空闲超时与慢速流动均符合预期')
} finally {
  await browser.close()
}

async function runSlowStream(targetBase) {
  const slowName = 'cafe.'
  const server = http.createServer((req, res) => {
    const url = req.url.split('?')[0]
    if (url.includes('/assets/') && url.includes(slowName) && url.endsWith('.glb')) {
      const local = path.join(process.cwd(), url.slice(1))
      if (fs.existsSync(local)) {
        const body = fs.readFileSync(local)
        res.writeHead(200, {
          'Content-Type': 'model/gltf-binary',
          'Content-Length': String(body.length),
        })
        // 约 22 秒内分块吐出：每 110 ms 一块 → 每块间隔远小于 20 s 空闲超时。
        const step = Math.max(1, Math.ceil(body.length / 200))
        let offset = 0
        const timer = setInterval(() => {
          if (offset >= body.length) {
            clearInterval(timer)
            res.end()
            return
          }
          res.write(body.subarray(offset, offset + step))
          offset += step
        }, 110)
        res.on('close', () => clearInterval(timer))
        return
      }
    }
    const target = new URL(url + (req.url.includes('?') ? req.url.slice(req.url.indexOf('?')) : ''), targetBase)
    fetch(target)
      .then(async (reply) => {
        const headers = {}
        for (const [k, v] of reply.headers.entries()) {
          if (['content-encoding', 'content-length', 'transfer-encoding', 'connection'].includes(k))
            continue
          headers[k] = v
        }
        res.writeHead(reply.status, headers)
        res.end(Buffer.from(await reply.arrayBuffer()))
      })
      .catch(() => {
        res.writeHead(502)
        res.end('proxy error')
      })
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const port = server.address().port
  const slowPage = await browser.newPage()
  let sawTimeout = false
  const started = Date.now()
  try {
    slowPage.on('console', (m) => {
      if ((m.text() || '').includes('加载超时')) sawTimeout = true
    })
    await slowPage.goto('http://127.0.0.1:' + port + '/', { waitUntil: 'domcontentloaded', timeout: 60000 })
    await slowPage.waitForFunction(
      () => window.bay?.state?.ready === true || document.querySelector('#loading')?.getAttribute('data-phase') === 'error',
      null,
      { timeout: 180000 },
    )
    const state = await slowPage.evaluate(() => ({
      ready: window.bay?.state?.ready === true,
      phase: document.querySelector('#loading')?.getAttribute('data-phase') || 'ready',
      title: document.querySelector('#loading .load-error strong')?.textContent || '',
    }))
    if (state.title.includes('加载超时')) sawTimeout = true
    return { ...state, sawTimeout, elapsedMs: Date.now() - started }
  } finally {
    await slowPage.close()
    server.close()
  }
}
