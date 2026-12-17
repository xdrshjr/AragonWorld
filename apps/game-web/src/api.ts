import {
  endpoints,
  systemResident,
  ResponseError,
  request,
  send,
  type ServerEvent,
  type Profile,
  type Catalog,
  type Room,
  type Place,
  type Command,
  type SocialView,
  type Economy,
  type HomeView,
  type Activity,
  type RoomInfo,
} from '../../../packages/protocol'
import type { Engine } from './engine'
export const loadWorld = (signal: AbortSignal) =>
  request<Catalog>('world', { signal, timeout: 10000 })
export const readProfile = (signal: AbortSignal) =>
  request<Profile | null>('profile', { signal, timeout: 10000 })
export const saveProfile = (profile: Profile) => send<Profile>('profile', profile, 'PUT')
export const TICKET_TIMEOUT_MS = 30000
export const TICKET_ATTEMPTS = 6
export const RETRY_FIRST_DELAY_MS = 400
export const RETRY_MAX_DELAY_MS = 4000

export type RoomsView = {
  rooms: RoomInfo[]
  recommended: string
  queue: { size: number; limit: number }
  shardFallback: boolean
}
export type TicketGrant = { ticket: string; v: 2; room?: string; spectate?: boolean }
export type QueuedAdmission = {
  queued: true
  queueId: string
  position: number
  size?: number
  limit?: number
}
export type JoinPayload = {
  type: 'join'
  ticket?: string
  v?: 2
  room?: string
  spectate?: boolean
  kind?: 'player'
  name?: string
  id?: string
  style?: Profile['style']
}
let primaryRoom = ''
let shardFallback = true
// 观战帧的 self 是精简只读载荷（无 messages/route 等数组），补齐为 Activity 形状供渲染复用。
function spectatorActivity(self: Activity): Activity {
  return {
    ...self,
    coop: self.coop ?? false,
    signed: self.signed ?? false,
    route: self.route ?? [],
    place: self.place ?? null,
    control: self.control ?? 'manual',
    memory: self.memory ?? {},
    plan: self.plan ?? [],
    intent: self.intent || '观战中',
    notice: self.notice ?? '',
    sequence: self.sequence ?? 0,
    meeting: self.meeting ?? false,
    ready: self.ready ?? false,
    invitation: self.invitation ?? null,
    task: self.task ?? null,
    paused: self.paused ?? false,
    stamps: self.stamps ?? 0,
    last_award: self.last_award ?? null,
    receipts: self.receipts ?? {},
    messages: self.messages ?? [],
    history: self.history ?? [],
  }
}
export const rooms = async () => {
  const view = await request<RoomsView>('rooms', { timeout: 10000 })
  primaryRoom = view.rooms.find((r) => r.wsPath === '/ws/town')?.room || view.recommended
  shardFallback = view.shardFallback
  return view
}
export const roomPath = (room?: string) =>
  !room || room === primaryRoom ? '/ws/town' : '/ws/town/' + encodeURIComponent(room)

export const admission = async (
  profile: Profile,
  account: boolean,
  room?: string,
  spectate = false,
): Promise<JoinPayload | QueuedAdmission> => {
  if (!account && !spectate)
    return { type: 'join', kind: 'player', ...profile, room }
  const body: Record<string, unknown> = { kind: 'player' }
  if (room) body.room = room
  if (spectate) body.spectate = true
  const grant = await request<TicketGrant | QueuedAdmission>('tickets', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    timeout: TICKET_TIMEOUT_MS,
  })
  if ('queued' in grant)
    return {
      queued: true,
      queueId: grant.queueId,
      position: grant.position,
      size: grant.size,
      limit: grant.limit,
    }
  return {
    type: 'join',
    ticket: grant.ticket,
    v: grant.v,
    room: grant.room,
    spectate: grant.spectate,
  }
}

export const pollQueue = async (
  queueId: string,
  update: (state: { position?: number; size?: number }) => void,
  stop: () => boolean,
): Promise<TicketGrant | null> => {
  for (let i = 0; i < 900 && !stop(); i++) {
    await new Promise((r) => setTimeout(r, 2000))
    if (stop()) return null
    try {
      const res = await request<
        | { state: 'queued'; position: number; size: number }
        | { state: 'ready'; room: string; ticket: TicketGrant }
      >('queue/' + encodeURIComponent(queueId), { timeout: 10000 })
      if (res.state === 'ready') return res.ticket
      update({ position: res.position, size: res.size })
    } catch (e) {
      if (e instanceof ResponseError && e.status === 404) return null
    }
  }
  return null
}

export function connect(
  engine: Engine,
  join: JoinPayload,
  character: string | undefined,
  notify: (state: Room) => void,
) {
  let currentRoom = join.room
  let spectate = !!join.spectate
  let reshards = 0
  let rejection: { reason?: string; room?: string; rooms?: RoomInfo[] } | undefined
  let ws: WebSocket
  let pending: Command | undefined
  let social: SocialView | undefined
  let economy: Economy | undefined
  let home: HomeView | undefined
  let unconfirmed: Extract<Command, { type: 'economy' }> | undefined
  let retryTimer: number | undefined, fetching: AbortController | undefined
  let attempt = 0,
    lastFrame = performance.now(),
    resent = false
  const held = new Set()
  let uid = '',
    closed = false,
    initial = true,
    places: Place[] = [],
    last = 0,
    sequence = -1
  const socketUrl = (room?: string) => {
    const url = new URL(roomPath(room), endpoints.ws)
    url.protocol = ['https:', 'wss:'].includes(url.protocol) ? 'wss:' : 'ws:'
    return url
  }
  function command(data: Command) {
    if (data.type === 'economy' && data.action !== 'offer' && data.action !== 'withdraw')
      unconfirmed = data
    if (data.type === 'interact' && data.task) {
      data = { ...data, request: 'claim-' + data.task }
      pending = data
      resent = true
    }
    if (data.type === 'cancel' || data.type === 'takeover') pending = undefined
    if (uid && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(data))
  }
  const unbind = engine.point((x, z) => command({ type: 'navigate', x, z }))
  const keys = [
    'KeyW',
    'KeyS',
    'KeyA',
    'KeyD',
    'ArrowUp',
    'ArrowDown',
    'ArrowLeft',
    'ArrowRight',
    'ShiftLeft',
    'ShiftRight',
    'Space',
  ]
  function input(wave = false) {
    if (!uid || ws.readyState !== WebSocket.OPEN) return
    const a = engine.controls.getAzimuthalAngle()
    const dx =
      Number(held.has('KeyD') || held.has('ArrowRight')) -
      Number(held.has('KeyA') || held.has('ArrowLeft'))
    const dz =
      Number(held.has('KeyS') || held.has('ArrowDown')) -
      Number(held.has('KeyW') || held.has('ArrowUp'))
    const n = Math.max(1, Math.hypot(dx, dz))
    const clamp = (v: number) => Math.max(-1, Math.min(v / n, 1))
    ws.send(
      JSON.stringify({
        type: 'input',
        x: clamp(dx * Math.cos(a) + dz * Math.sin(a)),
        z: clamp(dz * Math.cos(a) - dx * Math.sin(a)),
        run: held.has('ShiftLeft') || held.has('ShiftRight'),
        wave,
      }),
    )
  }
  function key(e: KeyboardEvent) {
    if (
      e.target instanceof HTMLInputElement ||
      e.target instanceof HTMLSelectElement ||
      e.target instanceof HTMLTextAreaElement
    )
      return
    if (!keys.includes(e.code) || e.metaKey || e.ctrlKey || e.altKey) return
    e.preventDefault()
    if (e.repeat) return
    if (e.type === 'keydown') held.add(e.code)
    else held.delete(e.code)
    input(e.type === 'keydown' && e.code === 'Space')
  }
  function blur(e: Event) {
    if (
      e.type === 'focusin' &&
      !(
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLSelectElement ||
        e.target instanceof HTMLTextAreaElement
      )
    )
      return
    if (!held.size) return
    held.clear()
    input()
  }
  function touch(code: string, down: boolean) {
    if (down) held.add(code)
    else held.delete(code)
    input(code === 'Space' && down)
  }
  const timer = setInterval(() => {
    if (!closed && performance.now() - lastFrame > 6000 && ws.readyState < WebSocket.CLOSING) {
      ws.onclose = null
      ws.close()
      disconnected(1006)
      return
    }
    if (held.size) input()
  }, 150)
  function start(message: JoinPayload) {
    ws = new WebSocket(socketUrl(message.room))
    lastFrame = performance.now()
    rejection = undefined
    ws.onopen = () => {
      if (!closed) ws.send(JSON.stringify(message))
    }
    ws.onmessage = ({ data }) => {
      if (closed) return
      lastFrame = performance.now()
      const msg: ServerEvent = JSON.parse(data)
      if (msg.type === 'rejected') {
        rejection = { reason: msg.reason, room: msg.room, rooms: msg.rooms }
        return
      }
      if (msg.type === 'spectate') return
      if (msg.type === 'welcome') {
        social = undefined
        economy = undefined
        home = undefined
        uid = msg.uid ?? ''
        places = msg.places ?? []
        spectate = !!msg.spectator || spectate
        if (msg.room) currentRoom = msg.room
        if (!spectate) {
          window.addEventListener('keydown', key)
          window.addEventListener('keyup', key)
          window.addEventListener('blur', blur)
          window.addEventListener('focusin', blur)
        }
      } else if (msg.type === 'state') {
        if (msg.spectate) msg.self = spectatorActivity(msg.self)
        if (msg.self.home) home = msg.self.home
        else msg.self.home = home
        if (msg.self.social) social = msg.self.social
        else msg.self.social = social
        if (msg.self.economy) economy = msg.self.economy
        else msg.self.economy = economy
        if (unconfirmed && economy) {
          if (economy.reply?.request === unconfirmed.request) unconfirmed = undefined
          else if (attempt > 0) ws.send(JSON.stringify(unconfirmed))
        }
        if (attempt > 0 && !msg.self.notice) {
          msg.self.notice =
            pending?.task && pending.task === msg.self.last_award?.task
              ? '重连成功，海风印章已到账'
              : '已重新连接海风镇'
        }
        if (initial && uid) character = msg.residents.find((r) => r.uid === uid)?.character_id ?? undefined
        attempt = 0
        if (pending) {
          if (msg.self.receipts[pending.request!] || msg.self.task !== pending.task)
            pending = undefined
          else if (msg.self.ready && !resent) {
            resent = true
            ws.send(JSON.stringify(pending))
          }
        }
        const changed = engine.room(home)
        if (changed) engine.live.clear()
        engine.live.sync(
          msg.residents.filter((p) => !p.hidden),
          uid,
          msg.self,
        )
        engine.citizens(msg.life.npcs, msg.life.time, msg.self.messages)
        if (initial || changed) {
          engine.home()
          initial = false
        }
        if (performance.now() - last > 150 || sequence !== msg.self.sequence) {
          last = performance.now()
          sequence = msg.self.sequence
          notify({
            phase: 'online',
            total: msg.residents.filter((r) => !r.uid.startsWith('npc:')).length,
            room: currentRoom,
            spectate: msg.spectate || spectate,
            town: {
              uid,
              places,
              residents: [
                ...msg.residents,
                ...(!spectate
                  ? msg.life.npcs
                      .filter(
                        (n) => !n.paused && !msg.residents.some((p) => p.uid === 'npc:' + n.id),
                      )
                      .map((n) => ({
                        ...systemResident(n),
                        hidden: !!home?.owner || !!n.indoor,
                        style: engine.presets[n.id],
                      }))
                  : []),
              ],
              self: msg.self,
              life: msg.life,
              deepseek: msg.deepseek,
              deepseekReason: msg.deepseekReason ?? null,
              ai: msg.ai,
              room: currentRoom,
              spectate: msg.spectate,
            },
          })
        }
      }
    }
    ws.onclose = (e) => disconnected(e.code)
  }
  function reset() {
    held.clear()
    initial = true
    sequence = -1
    uid = ''
    resent = false
    window.removeEventListener('keydown', key)
    window.removeEventListener('keyup', key)
    window.removeEventListener('blur', blur)
    window.removeEventListener('focusin', blur)
  }
  function close() {
    closed = true
    reset()
    clearInterval(timer)
    window.clearTimeout(retryTimer)
    fetching?.abort()
    unbind()
    engine.live.clear()
    if (engine.room()) engine.home()
    engine.citizens([])
    ws.onclose = ws.onmessage = ws.onopen = null
    if (ws.readyState === WebSocket.OPEN) {
      const departing = ws
      departing.send(JSON.stringify({ type: 'depart' }))
      window.setTimeout(() => departing.close(1000, 'leave'), 1500)
    } else ws.close(1000, 'leave')
  }
  function offline(error: string) {
    close()
    notify({ phase: 'offline', error })
  }
  function disconnected(code: number) {
    if (closed) return
    if (code === 4001) return offline('登录已过期，请重新登录')
    if (code === 4011) return offline('无法观战：观战凭证无效或已过期')
    if (code === 1008 && !attempt) return offline('角色已在线或入场凭证已失效')
    if (code === 1013 && rejection?.reason === 'room_full' && shardFallback && reshards < 2) {
      reshards += 1
      notify({ phase: 'reconnecting', attempt: 0 })
      void reshardRetry()
      return
    }
    if (code === 4010 && rejection?.room) {
      currentRoom = rejection.room
      retry()
      return
    }
    if (!character && !spectate)
      return offline(code === 1013 ? '小镇已满，请稍后再试' : '游客连接已断开，请重新进入')
    ws.onclose = ws.onmessage = ws.onopen = null
    reset()
    retry()
  }
  async function fetchTicket(room?: string, signal?: AbortSignal) {
    return request<TicketGrant | QueuedAdmission>('tickets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        kind: 'player',
        character_id: character,
        ...(room ? { room } : {}),
        ...(spectate ? { spectate: true } : {}),
      }),
      signal,
      timeout: TICKET_TIMEOUT_MS,
    })
  }
  async function reshardRetry() {
    try {
      const view = await rooms()
      const next = view.rooms.find(
        (r) => r.status === 'open' && r.room !== currentRoom,
      )
      if (next) {
        currentRoom = next.room
        await retryWithRoom(next.room)
      } else retry()
    } catch {
      retry()
    }
  }
  async function retryWithRoom(room?: string) {
    if (closed) return
    const controller = new AbortController()
    fetching = controller
    try {
      const grant = await fetchTicket(room ?? currentRoom, controller.signal)
      if (closed) return
      if ('queued' in grant) {
        offline('线路已满，请稍后重新进入或选择排队')
        return
      }
      if (grant.room) currentRoom = grant.room
      start({
        type: 'join',
        ticket: grant.ticket,
        v: grant.v,
        room: currentRoom,
        spectate: grant.spectate || spectate,
      })
    } catch (error) {
      if (closed) return
      if (error instanceof ResponseError && [401, 403, 404].includes(error.status)) {
        offline('角色或登录已失效，请重新登录')
      } else retry()
    } finally {
      fetching = undefined
    }
  }
  function retry() {
    if (closed) return
    if (++attempt > TICKET_ATTEMPTS) {
      offline('重连超时，请重新进入小镇恢复进度')
      return
    }
    notify({ phase: 'reconnecting', attempt })
    retryTimer = window.setTimeout(
      () => void retryWithRoom(),
      Math.min(RETRY_FIRST_DELAY_MS * 2 ** (attempt - 1), RETRY_MAX_DELAY_MS),
    )
  }
  start(join)
  return { close, touch, command }
}
