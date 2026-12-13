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
  manifest: { assets: Record<string, Asset>; wardrobe: string }
  map: { instances: Instance[] }
}
export type Stats = { fps: number; triangles: number; calls: number; loaded: number }
export type Room = { phase: 'offline' | 'connecting' | 'online'; total?: number; error?: string }
export type Resident = Profile & {
  character_id: string | null
  uid: string
  kind: 'player' | 'agent'
  x: number
  y: number
  z: number
  yaw: number
  action: string
}
export type ServerEvent =
  | { type: 'welcome'; uid: string; v: 2 }
  | { type: 'state'; residents: Resident[]; v: 2 }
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
  accounts: Account[]
  characters: { id: string; name: string; owner: string }[]
  world: { at: number | null; residents: Omit<Resident, 'style'>[] }
  logs: { id: string; created: number; actor: string; target: string; event: string }[]
}
export type Credentials = { username: string; password: string }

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
export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(new URL('/api/' + path, endpoints.api), {
    credentials: 'include',
    ...options,
    headers: {
      ...options.headers,
      'X-Bay-Client': import.meta.env.MODE === 'admin' ? 'admin' : 'game',
    },
  })
  const body = await response.json().catch(() => null)
  if (!response.ok)
    throw new Error(typeof body?.detail === 'string' ? body.detail : '服务暂时不可用')
  return body
}
export const send = <T>(path: string, body: unknown = {}, method = 'POST') =>
  request<T>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
export const me = (signal?: AbortSignal) => request<Session>('auth/me', { signal })
export const signIn = (data: Credentials, register = false) =>
  send<User>('auth/' + (register ? 'register' : 'login'), data)
export const signOut = () => send('auth/logout')
