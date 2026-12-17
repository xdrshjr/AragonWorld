// 8.4：线上 5 次连续访问验收（无缓存上下文 + CDP 记录网络）。
// 用法：BAY_URL=https://aragonworld.online node checks/online.mjs
import fs from 'node:fs'
import { chromium } from 'playwright-core'

const base = (process.env.BAY_URL || 'https://aragonworld.online').replace(/\/$/, '')

function browserPath() {
  const cache = process.env.LOCALAPPDATA + '/ms-playwright'
  const exists = fs.existsSync(cache)
  const alts = exists
    ? fs
        .readdirSync(cache)
        .filter((n) => /^chromium-\d+$/.test(n))
        .reverse()
        .map((n) => cache + '/' + n + '/chrome-win64/chrome.exe')
    : []
  return [
    process.env.CHROME,
    chromium.executablePath(),
    ...alts,
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  ].find((v) => v && fs.existsSync(v))
}

const browser = await chromium.launch({
  executablePath: browserPath(),
  headless: true,
  args: ['--enable-gpu', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
})
const results = []
for (let round = 1; round <= 5; round += 1) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  const cdp = await context.newCDPSession(page)
  await cdp.send('Network.enable')
  const failed = []
  let jsGzip = 0
  let jsCount = 0
  let bytes = 0
  cdp.on('Network.loadingFailed', (e) => failed.push(e.errorText))
  cdp.on('Network.responseReceived', (e) => {
    if (e.response.url.endsWith('.js')) {
      jsCount += 1
      const headers = e.response.headers || {}
      if (/gzip|br/i.test(headers['content-encoding'] || headers['Content-Encoding'] || ''))
        jsGzip += 1
    }
  })
  cdp.on('Network.loadingFinished', (e) => {
    bytes += e.encodedDataLength || 0
  })
  const started = Date.now()
  let readyMs = null
  let loadedMs = null
  let phaseError = null
  try {
    await page.goto(base + '/', { waitUntil: 'domcontentloaded', timeout: 60000 })
    await page.waitForFunction(
      () =>
        window.bay?.state?.ready === true ||
        document.querySelector('#loading')?.getAttribute('data-phase') === 'error',
      null,
      { timeout: 1800000 },
    )
    readyMs = Date.now() - started
    const state = await page.evaluate(() => ({
      ready: window.bay?.state?.ready,
      loaded: window.bay?.state?.loaded,
      phase: document.querySelector('#loading')?.getAttribute('data-phase') || null,
      title: document.querySelector('#loading .load-error strong')?.textContent || '',
    }))
    if (state.phase === 'error') phaseError = state.title
    if (state.ready) {
      await page.waitForFunction(() => window.bay.state.loaded === 49, null, {
        timeout: 300000,
      })
      loadedMs = Date.now() - started
    }
  } catch (error) {
    phaseError = String(error).slice(0, 120)
  }
  results.push({ round, readyMs, loadedMs, phaseError, jsFiles: jsCount, jsGzip, bytes, failed: failed.slice(0, 10) })
  await context.close()
}
await browser.close()
fs.writeFileSync('checks/online-results.json', JSON.stringify(results, null, 2))
for (const row of results) console.log(JSON.stringify(row))
const ok = results.filter((r) => r.readyMs !== null && !r.phaseError && r.loadedMs !== null)
console.log(`online: ${ok.length}/5 成功进入（硬标准 5/5）`)
if (ok.length !== 5) process.exitCode = 1
