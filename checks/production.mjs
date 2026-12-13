import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { mkdtempSync, unlinkSync, rmdirSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
const dir = mkdtempSync(join(tmpdir(), 'bay-test-'))
const db = join(dir, 'test.sqlite3')
const python = existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : 'python'
const server = spawn(python, ['preview.py', '--port', '0', '--no-browser', '--stop-on-eof'], {
  env: { ...process.env, BAY_DB: db, DATABASE_URL: '', REDIS_URL: '', BAY_GUESTS: '1' },
  stdio: ['pipe', 'pipe', 'inherit'],
  windowsHide: true,
})
const exit = once(server, 'exit')
const lines = createInterface({ input: server.stdout })
try {
  for await (const line of lines) {
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+\//)
    if (!url) continue
    process.env.BAY_URL = url[0]
    break
  }
  if (!process.env.BAY_URL) throw Error('Python failed to start')
  server.stdout.resume()
  for (let i = 0; i < 100; i++) {
    if (
      await fetch(process.env.BAY_URL + 'api/health')
        .then((r) => r.ok)
        .catch(() => false)
    )
      break
    await new Promise((r) => setTimeout(r, 100))
  }
  if (process.argv.includes('--live-agent')) await import('./agent-live.mjs')
  else if (process.argv.includes('--social')) await import('./social.mjs')
  else if (process.argv.includes('--economy')) await import('./economy.mjs')
  else if (process.argv.includes('--autonomy')) await import('./autonomy.mjs')
  else if (process.argv.includes('--home')) await import('./home.mjs')
  else {
    await import('./test.mjs')
    await import('./live.mjs')
    await import('./outing.mjs')
    await import('./social.mjs')
    await import('./economy.mjs')
    await import('./home.mjs')
    await import('./autonomy.mjs')
  }
} finally {
  server.stdin.end()
  await exit
  if (existsSync(db)) unlinkSync(db)
  rmdirSync(dir)
}
