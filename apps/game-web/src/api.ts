import {
  endpoints,
  request,
  send,
  type ServerEvent,
  type Profile,
  type Catalog,
  type Room,
} from '../../../packages/protocol'
import type { Engine } from './engine'
export const loadWorld = (signal: AbortSignal) => request<Catalog>('world', { signal })
export const readProfile = (signal: AbortSignal) => request<Profile | null>('profile', { signal })
export const saveProfile = (profile: Profile) => send<Profile>('profile', profile, 'PUT')
export const admission = (profile: Profile, account: boolean) =>
  account
    ? send<{ ticket: string; v: 2 }>('tickets', { kind: 'player' }).then((grant) => ({
        type: 'join',
        ticket: grant.ticket,
        v: grant.v,
      }))
    : Promise.resolve({ type: 'join', kind: 'player', ...profile })

export function connect(
  engine: Engine,
  join: Awaited<ReturnType<typeof admission>>,
  notify: (state: Room) => void,
) {
  const url = new URL('/ws/town', endpoints.ws)
  url.protocol = ['https:', 'wss:'].includes(url.protocol) ? 'wss:' : 'ws:'
  const ws = new WebSocket(url)
  const held = new Set()
  let uid = '',
    closed = false,
    total = -1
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
    if (!keys.includes(e.code) || e.metaKey || e.ctrlKey || e.altKey) return
    e.preventDefault()
    if (e.repeat) return
    if (e.type === 'keydown') held.add(e.code)
    else held.delete(e.code)
    input(e.type === 'keydown' && e.code === 'Space')
  }
  function blur() {
    held.clear()
    input()
  }
  function touch(code: string, down: boolean) {
    if (down) held.add(code)
    else held.delete(code)
    input(code === 'Space' && down)
  }
  const timer = setInterval(() => {
    if (held.size) input()
  }, 150)
  ws.onopen = () => ws.send(JSON.stringify(join))
  ws.onmessage = ({ data }) => {
    if (closed) return
    const msg: ServerEvent = JSON.parse(data)
    if (msg.type === 'welcome') {
      uid = msg.uid
      window.addEventListener('keydown', key)
      window.addEventListener('keyup', key)
      window.addEventListener('blur', blur)
    } else if (msg.type === 'state') {
      engine.live.sync(msg.residents, uid)
      if (total === -1) engine.home()
      if (total !== msg.residents.length) {
        total = msg.residents.length
        notify({ phase: 'online', total })
      }
    }
  }
  function close() {
    closed = true
    clearInterval(timer)
    window.removeEventListener('keydown', key)
    window.removeEventListener('keyup', key)
    window.removeEventListener('blur', blur)
    engine.live.clear()
    ws.close()
  }
  ws.onclose = (e) => {
    if (closed) return
    close()
    notify({
      phase: 'offline',
      error:
        e.code === 1008
          ? '角色已在线或入场凭证已失效'
          : e.code === 4001
            ? '登录已过期，请重新登录'
            : e.code === 1013
              ? '小镇已满，请稍后再试'
              : '连接已断开，请重新进入',
    })
  }
  return { close, touch }
}
