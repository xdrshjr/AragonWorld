// 容量/排队/观战/线路路由 冒烟：起一个容量 1 的本地单线路服务，验证
// 满员排队、观战只读载荷、错线 4010 与 /api/rooms 名册。
// 用法：node checks/large.mjs
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import assert from 'node:assert/strict'

const port = 19200 + Math.floor(Math.random() * 500)
const base = 'http://127.0.0.1:' + port
const wsBase = 'ws://127.0.0.1:' + port
const dir = mkdtempSync(join(tmpdir(), 'bay-large-'))
const db = join(dir, 'large.sqlite3')

const server = spawn(
  'python',
  [
    '-m',
    'uvicorn',
    'backend.app:app',
    '--host',
    '127.0.0.1',
    '--port',
    String(port),
    '--ws-max-size',
    '4096',
  ],
  {
    env: {
      ...process.env,
      BAY_DB: db,
      DATABASE_URL: '',
      REDIS_URL: '',
      BAY_GUESTS: '0',
      BAY_ROOM: 'breeze',
      BAY_ROOMS: 'breeze:1',
      BAY_CAPACITY: '1',
      BAY_QUEUE_LIMIT: '4',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  },
)

let logs = ''
server.stdout.on('data', (d) => (logs += d))
server.stderr.on('data', (d) => (logs += d))

async function waitUp() {
  for (let i = 0; i < 200; i++) {
    try {
      const r = await fetch(base + '/api/health')
      if (r.ok) return
    } catch {}
    await new Promise((r) => setTimeout(r, 300))
  }
  throw new Error('server did not start:\n' + logs)
}

async function api(path, options = {}, cookie = '') {
  const res = await fetch(base + '/api/' + path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(cookie ? { Cookie: cookie } : {}),
      ...(options.headers || {}),
    },
  })
  const setCookie = res.headers.get('set-cookie')
  const body = await res.json().catch(() => null)
  return { status: res.status, body, cookie: setCookie ? setCookie.split(';')[0] : cookie }
}

function wsConnect(path) {
  const ws = new WebSocket(wsBase + path)
  const frames = []
  const waiters = new Set()
  ws.onmessage = ({ data }) => {
    frames.push(JSON.parse(data))
    for (const wake of [...waiters]) wake()
  }
  const next = (predicate, timeout = 8000) =>
    new Promise((resolve, reject) => {
      let settled = false
      const done = (value) => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        waiters.delete(check)
        resolve(value)
      }
      const check = () => {
        const index = frames.findIndex(predicate)
        if (index >= 0) done(frames.splice(index, 1)[0])
      }
      const timer = setTimeout(() => {
        waiters.delete(check)
        if (!settled) reject(new Error('waiting frame timeout'))
      }, timeout)
      waiters.add(check)
      check()
    })
  const open = () =>
    new Promise((resolve, reject) => {
      ws.onopen = resolve
      ws.onerror = () => reject(new Error('ws error'))
    })
  const closed = () =>
    new Promise((resolve) => {
      const prev = ws.onclose
      ws.onclose = (e) => {
        if (prev) prev(e)
        resolve(e.code)
      }
    })
  return { ws, frames, next, open, closed }
}

try {
  await waitUp()
  const suffix = randomUUID().slice(0, 8)
  const a = await api('auth/register', {
    method: 'POST',
    body: JSON.stringify({ username: 'pa_' + suffix, password: 'password1234' }),
  })
  assert.equal(a.status, 201)
  const b = await api('auth/register', {
    method: 'POST',
    body: JSON.stringify({ username: 'pb_' + suffix, password: 'password1234' }),
  })
  assert.equal(b.status, 201)

  const rooms = await api('rooms', {}, a.cookie)
  assert.equal(rooms.status, 200)
  assert.equal(rooms.body.rooms[0].room, 'breeze')
  assert.equal(rooms.body.rooms[0].capacity, 1)
  assert.equal(rooms.body.shardFallback, true)

  // 错线路由：/ws/town/shard-2 到本进程（breeze）→ rejected:wrong_room + 4010
  const wrong = wsConnect('/ws/town/shard-2')
  await wrong.open()
  wrong.ws.send(JSON.stringify({ type: 'join', v: 2, ticket: 'x'.repeat(40) }))
  const rejected = await wrong.next((f) => f.type === 'rejected')
  assert.equal(rejected.reason, 'wrong_room')
  assert.equal(rejected.room, 'breeze')
  assert.equal(await wrong.closed(), 4010)

  // 玩家 A 入场占满唯一容量
  const grantA = await api(
    'tickets',
    { method: 'POST', body: JSON.stringify({ kind: 'player' }) },
    a.cookie,
  )
  assert.equal(grantA.status, 200)
  assert.equal(grantA.body.room, 'breeze')
  const player = wsConnect('/ws/town')
  await player.open()
  player.ws.send(JSON.stringify({ type: 'join', v: 2, ticket: grantA.body.ticket }))
  const welcome = await player.next((f) => f.type === 'welcome')
  assert.equal(welcome.room, 'breeze')
  assert.equal(welcome.capacity, 1)
  const stateA = await player.next((f) => f.type === 'state')
  assert.equal(stateA.room, undefined)
  assert.equal(stateA.life !== undefined, true)
  assert.ok(stateA.ai && stateA.ai.model)

  // 等心跳把在线快照写入（1 秒一次），玩家 B 取票应被分配排队 202
  let queued = null
  for (let i = 0; i < 20; i++) {
    await new Promise((r) => setTimeout(r, 400))
    const res = await api(
      'tickets',
      { method: 'POST', body: JSON.stringify({ kind: 'player' }) },
      b.cookie,
    )
    if (res.status === 202) {
      queued = res
      break
    }
  }
  assert.ok(queued, 'second player should be queued when room is full')
  assert.equal(queued.body.queued, true)
  assert.ok(queued.body.queueId)
  assert.equal(queued.body.position, 1)

  const poll = await api('queue/' + queued.body.queueId, {}, b.cookie)
  assert.equal(poll.status, 200)
  assert.equal(poll.body.state, 'queued')
  const leave = await api('queue/' + queued.body.queueId, { method: 'DELETE' }, b.cookie)
  assert.equal(leave.status, 200)
  assert.equal(leave.body.ok, true)

  // 观战：不占容量、只读载荷、非 depart 命令回一次 spectate:readonly
  const watch = await api(
    'tickets',
    { method: 'POST', body: JSON.stringify({ kind: 'player', spectate: true }) },
    b.cookie,
  )
  assert.equal(watch.status, 200)
  assert.equal(watch.body.spectate, true)
  assert.equal(watch.body.room, 'breeze')
  const spectator = wsConnect('/ws/town')
  await spectator.open()
  spectator.ws.send(
    JSON.stringify({ type: 'join', v: 2, ticket: watch.body.ticket, spectate: true }),
  )
  const wWelcome = await spectator.next((f) => f.type === 'welcome')
  assert.equal(wWelcome.spectator, true)
  const wState = await spectator.next((f) => f.type === 'state')
  assert.equal(wState.spectate, true)
  assert.equal(wState.self.social, undefined)
  assert.equal(wState.self.economy, undefined)
  assert.equal(wState.self.home, undefined)
  assert.equal(wState.self.agency, undefined)
  spectator.ws.send(JSON.stringify({ type: 'input', x: 1, z: 0 }))
  const prompt = await spectator.next((f) => f.type === 'spectate')
  assert.equal(prompt.readonly, true)
  const store = await api('admin/overview', {}, a.cookie)
  assert.ok(store.status === 401 || store.status === 403)
  spectator.ws.send(JSON.stringify({ type: 'depart' }))
  assert.equal(await spectator.closed(), 1000)

  // 观战者不占容量：/api/rooms 仍是 1 在线
  const after = await api('rooms', {}, a.cookie)
  assert.equal(after.body.rooms[0].online, 1)
  assert.equal(after.body.rooms[0].status, 'full')

  player.ws.send(JSON.stringify({ type: 'depart' }))
  await player.closed()
  console.log('large: 名册/错线4010/满员排队/观战只读 全部通过')
} catch (error) {
  console.error('large FAILED:', error)
  console.error(logs.slice(-3000))
  process.exitCode = 1
} finally {
  server.kill()
  try {
    rmSync(dir, { recursive: true, force: true })
  } catch {}
}
