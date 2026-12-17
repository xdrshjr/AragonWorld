export interface Style {
  head: number
  hair: number
  eyes: number
  mouth: number
  top: number
  bottom: number
  shoe: number
  extra: number
  skin: string
  hairColor: string
  cloth: string
}
export type Profile = { id: string; name: string; style: Style }
export type Styles = {
  presets: Record<string, Style>
  skins: string[]
  colors: Record<string, string[]>
}
export type Asset = {
  id: string
  label: string
  file: string
  size: number[]
  type: string
  triangles: number
  hash?: string
  url?: string
}
export type Instance = {
  id: string
  position: [number, number, number]
  yaw: number
  scale: number
  walkRadius?: number
}
export type Catalog = {
  styles: Styles
  manifest: {
    assets: Record<string, Asset>
    wardrobe: string
    wardrobe_url?: string
    fingerprint?: string
    interior?: { harbor?: { file: string; hash?: string; url?: string } }
  }
  map: { instances: Instance[] }
}
export type Stats = { fps: number; triangles: number; calls: number; loaded: number }
export type Place = {
  id: string
  name: string
  kind: 'cafe' | 'bench' | 'mailbox'
  x: number
  z: number
}
export type Message = { id: string; uid: string; name: string; text: string; bubble: boolean }
export type DriverMode =
  | 'model'
  | 'rules'
  | 'paused'
  | 'manual'
  | 'thinking'
  | 'error'
  | 'idle'
export type AgentAi = {
  mode: DriverMode
  label: string
  reason: string | null
  model: string
  configured: boolean
  global: { enabled: boolean; reason: string | null; hourly: number }
}
export type TownAi = {
  model: string
  configured: boolean
  auto: boolean
  hourly: number
  blocked: string | null
}
export type RoomInfo = {
  room: string
  online: number
  capacity: number
  status: 'open' | 'full' | 'offline' | 'unconfigured'
  wsPath: string
  updated?: number | null
  deepseek?: boolean
  driver?: { model: number; rules: number }
  driverModes?: Record<string, number>
}
export type Queued = {
  queued: true
  queueId: string
  position: number
  size?: number
  limit?: number
}
export type Citizen = {
  profession?: string
  driver?: string
  driverMode?: DriverMode
  driverReason?: string | null
  paused?: boolean
  indoor?: boolean
  riding?: boolean
  id: string
  name: string
  x: number
  y: number
  z: number
  status: string
  where: string
  action: string
  yaw: number
}
export type Life = {
  time: string
  npcs: Citizen[]
  shops: { id: string; name: string; x: number; z: number; hours: string; open: boolean }[]
}
export type Contact = {
  name: string
  status: 'friend' | 'incoming' | 'outgoing' | 'blocked'
  unread: number
  origin: 'agent' | 'player' | 'auto' | null
}
export type SocialView = {
  contacts: Record<string, Contact>
  invites: string[]
  sent: string | null
  team: [string, string] | null
  thread: {
    peer: string
    lines: {
      id: number
      sender: string
      kind: 'agent' | 'player' | 'auto'
      created: number
      body: string
    }[]
  } | null
}
export type SocialAction =
  | 'request'
  | 'accept'
  | 'decline'
  | 'remove'
  | 'block'
  | 'unblock'
  | 'message'
  | 'open'
  | 'close'
  | 'report'
  | 'invite'
  | 'join'
  | 'reject'
  | 'leave'
  | 'commission'
export type Offer = {
  id: string
  seller: string
  buyer: string
  item: string
  price: number
  expires: number
  kind: string
}
export type Goods = Record<
  string,
  { name: string; shop: string; price: number; energy: number; supply: number; kiosk?: boolean }
>
export type Entry = {
  id: number
  order_id: string
  character: string
  kind: string
  action: string
  created: number
  ok: boolean
  result: string
  amount: number
  balance: number
  item: string | null
  quantity: number
  energy: number
}
export type Economy = {
  bag: Record<string, number>
  coins: number
  energy: number
  limit: number
  completed: number
  capacity: number
  job: { key: string; id: string; picked: boolean } | null
  jobs: Record<string, { title: string; start: string; end: string; pay: number }>
  goods: Goods
  stock: Record<string, number>
  offer: Offer | null
  history: Entry[]
  reply: { request: string; ok: boolean; text: string } | null
}
export type MarketSummary = {
  holders: number
  coins: number
  richest: number
  goods: Goods
  stock: Record<string, number>
  stats: { kind: string; action: string; ok: boolean; total: number; amount: number }[]
  entries: Entry[]
}
export type Order = {
  action:
    | 'start'
    | 'pickup'
    | 'deliver'
    | 'cancel'
    | 'buy'
    | 'use'
    | 'offer'
    | 'withdraw'
    | 'accept'
  item?: string
  ref?: string
  target?: string
  quantity?: number
  price?: number
}
export type Placement = [number, number, number]
export type HomeView = {
  owner: string | null
  invited: string | null
  door: [number, number]
  sent: string[]
  visitors: string[]
  revision: number
  layout: Record<string, Placement> | null
  sizes: Record<string, [number, number]> | null
}
export type HomeAction = {
  type: 'home'
  action: 'enter' | 'go' | 'exit' | 'ride' | 'park' | 'invite' | 'dismiss' | 'move' | 'stow'
  target?: string
  item?: string
  x?: number
  z?: number
  turn?: number
  revision?: number
  request?: string
  task?: never
}
export type Activity = {
  home?: HomeView
  economy?: Economy
  social?: SocialView
  ai?: AgentAi
  coop: boolean
  signed: boolean
  route: [number, number][]
  place: string | null
  control: 'manual' | 'helper' | 'waiting' | 'remote' | 'deepseek' | 'autonomous'
  agency?: {
    enabled: boolean
    paused: boolean
    thinking: boolean
    epoch: number
    goal: { goal?: string; reason?: string }
  }
  memory: Record<string, { count: number; line: string; choice: string; suggestion: string }>
  plan: string[]
  intent: string
  notice: string
  sequence: number
  meeting: boolean
  ready: boolean
  invitation: string | null
  task: string | null
  paused: boolean
  stamps: number
  last_award: { task: string; place: string; created: number } | null
  receipts: Record<string, string>
  messages: Message[]
  history: { at: number; text: string }[]
}
export type Town = {
  uid: string
  places: Place[]
  residents: Resident[]
  self: Activity
  life: Life
  deepseek: boolean
  deepseekReason?: string | null
  ai?: TownAi
  room?: string
  capacity?: number
  spectate?: boolean
}
export type Command =
  | HomeAction
  | (Order & { type: 'economy'; request: string; task?: never })
  | {
      type: 'social'
      action: SocialAction
      target?: string
      text?: string
      place?: string
      request?: string
      task?: never
    }
  | {
      type:
        | 'navigate'
        | 'interact'
        | 'cancel'
        | 'takeover'
        | 'handoff'
        | 'allow'
        | 'delegate'
        | 'meet'
        | 'say'
        | 'emote'
        | 'think'
        | 'talk'
        | 'counter'
      npc?: string
      choice?: 'coffee' | 'mail'
      place?: string
      partner?: string
      x?: number
      z?: number
      text?: string
      task?: string
      request?: string
    }
export type Room = {
  phase: 'offline' | 'connecting' | 'online' | 'reconnecting'
  attempt?: number
  total?: number
  error?: string
  town?: Town
  room?: string
  capacity?: number
  spectate?: boolean
  queue?: { queueId: string; position: number; size?: number; limit?: number }
}
export type Resident = Profile & {
  hidden: boolean
  indoor: boolean
  riding: boolean
  character_id: string | null
  uid: string
  kind: 'player' | 'agent'
  x: number
  y: number
  z: number
  yaw: number
  action: string
  control: Activity['control']
  intent: string
}
export function systemResident(n: Citizen): Omit<Resident, 'style'> {
  return {
    ...n,
    uid: 'npc:' + n.id,
    character_id: n.id,
    kind: 'agent',
    hidden: !!n.indoor,
    indoor: !!n.indoor,
    riding: !!n.riding,
    control: 'autonomous',
    intent: [n.profession, n.driver, n.status].filter(Boolean).join(' · '),
  }
}
export type ServerEvent =
  | {
      type: 'welcome'
      uid?: string
      v: 2
      places: Place[]
      spectator?: boolean
      room?: string
      capacity?: number
      online?: number
      spectate?: boolean
    }
  | {
      type: 'state'
      residents: Resident[]
      v: 2
      self: Activity
      life: Life
      deepseek: boolean
      deepseekReason?: string | null
      ai?: TownAi
      spectate?: boolean
    }
  | { type: 'spectate'; readonly: true }
  | {
      type: 'rejected'
      reason: 'room_full' | 'wrong_room' | 'spectate_denied'
      room?: string
      rooms?: RoomInfo[]
    }
export type Account = {
  id: string
  username: string
  admin: boolean
  created: number
  disabled: boolean
}
export type User = Account & {
  active: string
  characters: { character_id: string; profile: Profile }[]
}
export type Session = { user: User | null; guests: boolean }
export type Overview = {
  reports: {
    id: string
    reporter: string
    target: string
    kind: string
    created: number
    reason: string
    status: string
    reviewer: string | null
    reviewed: number | null
  }[]
  accounts: Account[]
  characters: { id: string; name: string; owner: string }[]
  world: {
    at: number | null
    residents: Omit<Resident, 'style'>[]
    life?: Life
    deepseek?: boolean
    rooms?: RoomInfo[]
    snapshots?: Record<string, unknown>
  }
  events: { id: string; character: string; created: number; event: string; detail: string }[]
  logs: { id: string; created: number; actor: string; target: string; event: string }[]
}
export type Credentials = { username: string; password: string }
export type Registration = Credentials & { character_name?: string }

declare global {
  interface Window {
    BAY_CONFIG?: { api?: string; ws?: string; assets?: string }
  }
}
const runtime = window.BAY_CONFIG || {}
export const endpoints = {
  api: runtime.api || import.meta.env.VITE_API_URL || location.origin,
  ws: runtime.ws || import.meta.env.VITE_WS_URL || location.origin,
  assets: runtime.assets || import.meta.env.VITE_ASSET_URL || location.origin,
}
export class ResponseError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}
export async function request<T>(
  path: string,
  options: RequestInit & { timeout?: number } = {},
): Promise<T> {
  const { timeout = 15000, signal: external, ...init } = options
  const controller = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeout)
  const forward = () => controller.abort()
  if (external) {
    if (external.aborted) controller.abort()
    else external.addEventListener('abort', forward, { once: true })
  }
  try {
    const response = await fetch(new URL('/api/' + path, endpoints.api), {
      credentials: 'include',
      ...init,
      signal: controller.signal,
      headers: {
        ...init.headers,
        'X-Bay-Client': import.meta.env.MODE === 'admin' ? 'admin' : 'game',
      },
    })
    const body = await response.json().catch(() => null)
    if (!response.ok)
      throw new ResponseError(
        response.status,
        typeof body?.detail === 'string' ? body.detail : '服务暂时不可用',
      )
    return body
  } catch (error) {
    if (timedOut) throw new ResponseError(0, '请求超时')
    throw error
  } finally {
    clearTimeout(timer)
    external?.removeEventListener('abort', forward)
  }
}
export const send = <T>(path: string, body: unknown = {}, method = 'POST') =>
  request<T>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
export const AUTH_TIMEOUT = 60000
export const me = (signal?: AbortSignal, timeout?: number) =>
  request<Session>('auth/me', { signal, timeout })
export const signIn = (data: Registration, register = false) =>
  request<User>('auth/' + (register ? 'register' : 'login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    timeout: AUTH_TIMEOUT,
  })
export const signOut = () => send('auth/logout')
