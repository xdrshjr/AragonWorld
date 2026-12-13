// Continuous capture of the real WebGL client. Use a local guest-enabled world.
import { open } from './browser.mjs'
import { mkdirSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
const url = process.env.BAY_URL || 'http://127.0.0.1:8000/'
const { browser } = await open()
mkdirSync('.local/recordings', { recursive: true })
try {
  for (const [device, width, height] of [
    ['desktop', 1280, 800],
    ['phone', 390, 844],
  ]) {
    const viewport = { width, height }
    const context = await browser.newContext({
      viewport,
      hasTouch: device === 'phone',
      isMobile: device === 'phone',
      recordVideo: { dir: '.local/recordings', size: viewport },
    })
    const page = await context.newPage()
    const video = page.video()
    await page.goto(url)
    await page.waitForSelector('#enter')
    await page.click('#enter')
    await page.fill('#nickname', '晴天')
    await page.click('#join')
    await page.waitForSelector('#outing')
    await page.waitForTimeout(500)
    await page.click('#outing')
    await page.waitForTimeout(1200)
    await page.click('#meet')
    await page.evaluate(async () => {
      const { controls } = bay
      const camera = controls.object
      const offset = camera.position.clone().sub(controls.target)
      const start = Math.atan2(offset.x, offset.z),
        r = Math.hypot(offset.x, offset.z)
      const frames = [
        [0, 1, 0],
        [1800, 0.46, 0],
        [5100, 0.46, Math.PI * 1.2],
        [6900, 0.82, 2 * Math.PI - 0.24],
        [8200, 1.45, 2 * Math.PI - 0.24],
      ]
      const t = performance.now()
      for (let i = 1; i < frames.length; i++) {
        const [from, zoom, yaw] = frames[i - 1],
          [to, z, a] = frames[i]
        while (true) {
          const time = await new Promise(requestAnimationFrame)
          const u = Math.max(0, Math.min(1, (time - t - from) / (to - from)))
          const blend = u * u * (3 - 2 * u)
          const angle = start + yaw + (a - yaw) * blend
          camera.position.x = controls.target.x + r * Math.sin(angle)
          camera.position.z = controls.target.z + r * Math.cos(angle)
          bay.zoom((zoom + (z - zoom) * blend) / camera.zoom)
          controls.update()
          if (u === 1) break
        }
      }
    })
    await page.waitForSelector('#interact')
    await page.waitForTimeout(1300)
    await page.click('#interact')
    await page.getByText(/赴约成功/).waitFor()
    await page.waitForTimeout(1800)
    await context.close()
    execFileSync(
      'ffmpeg',
      [
        '-loglevel',
        'error',
        '-y',
        '-i',
        await video.path(),
        '-c:v',
        'libx264',
        '-crf',
        '18',
        '-pix_fmt',
        'yuv420p',
        '-movflags',
        '+faststart',
        'renders/outing-' + device + '.mp4',
      ],
      { windowsHide: true },
    )
    console.log('Recorded', device)
  }
} finally {
  await browser.close()
}
