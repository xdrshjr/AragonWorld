import { open } from './browser.mjs'
import assert from 'node:assert/strict'
const { browser, page, visit, errors } = await open(1280, 800)
async function enter(p) {
  await p.click('#enter')
  await p.click('#join')
  await p.waitForSelector('#outing')
}
try {
  await visit()
  await enter(page)
  await page.mouse.click(780, 525)
  await page.waitForSelector('#cancel', { timeout: 3500 })
  await page.click('#cancel')
  await page.click('[aria-label="海风与音效"]')
  const phone = await browser.newPage({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
  })
  phone.on('pageerror', (e) => errors.push(String(e)))
  await phone.goto(page.url())
  await enter(phone)
  await phone.tap('#daybook')
  assert.equal(await phone.locator('[data-npc]').count(), 6)
  await phone.screenshot({ path: 'checks/mobile-day.jpg' })
  await phone.tap('#deepseek')
  await phone.getByText(/登录后可委托/).waitFor()
  await phone.tap('#deepseek')
  await phone.touchscreen.tap(245, 485)
  await phone.waitForSelector('#cancel', { timeout: 4000 })
  await phone.tap('#cancel')
  await page.click('#outing')
  await page.selectOption('[aria-label="约见伙伴"]', { index: 1 })
  await page.click('#meet')
  await phone.getByRole('button', { name: '接受', exact: true }).tap()
  await page
    .getByText(/前往咖啡馆|等待伙伴|打招呼/)
    .first()
    .waitFor()
  await phone.click('#cancel')
  await page.waitForSelector('#cancel', { state: 'hidden' })
  await page.click('#chat')
  await page.fill('.trip input', 'WASD 一起出发')
  await page.press('.trip input', 'Enter')
  await phone.waitForFunction(() => [...bay.live.people.values()].some((p) => p.bubble))
  await page.click('#outing')
  await page.selectOption('[aria-label="约见伙伴"]', { index: 0 })
  await page.screenshot({ path: 'checks/route.jpg' })
  await page.click('#delegate')
  await page.waitForSelector('#cancel')
  await page.keyboard.press('a')
  await page.waitForFunction(() => bay.live.people.size === 2 && !document.querySelector('#cancel'))
  await phone.tap('#outing')
  await phone.screenshot({ path: 'checks/trip-phone.jpg' })
  await phone.tap('#meet')
  await page.waitForFunction(() => bay.live.people.size === 3)
  await page.waitForFunction(
    () => [...bay.live.people.values()].filter((p) => p.action === 'Wave').length === 2,
  )
  await page.screenshot({ path: 'checks/wave.jpg' })
  await phone.screenshot({ path: 'checks/greeting.jpg' })
  await phone.tap('#interact')
  await phone.getByText(/赴约成功/).waitFor()
  await page.waitForFunction(() => bay.live.people.size === 2)
  await phone.tap('#leave')
  await page.click('#outing')
  await page.click('#delegate')
  await page.getByText(/赴约成功/).waitFor({ timeout: 20000 })
  await page.click('#leave')
  assert.deepEqual(errors, [])
  console.log(
    'PASS touch navigation, nearby chat, takeover, two synchronized waves, interaction and delegated outing',
  )
} finally {
  await browser.close()
}
