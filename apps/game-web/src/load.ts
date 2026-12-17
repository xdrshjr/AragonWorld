import {
  endpoints,
  me,
  ResponseError,
  type Catalog,
  type Profile,
  type Session,
  type Stats,
} from '../../../packages/protocol'
import { loadWorld, readProfile } from './api'
import { createEngine, type Engine } from './engine'
import {
  LoadError,
  idleTimeoutMs,
  type AssetEntry,
  type AssetProgress,
} from './assets'

export type LoadPhase = 'boot' | 'town' | 'wardrobe' | 'interior' | 'ready' | 'error'
export type LoadFailure = {
  kind: 'timeout' | 'network' | 'http' | 'parse' | 'boot'
  title: string
  detail: string
  technical: string
  canResume: boolean
}
export type LoadSnapshot = {
  phase: LoadPhase
  label: string
  loaded: number
  total: number
  bytesDone: number
  bytesTotal: number
  elapsedMs: number
  slow: boolean
  account: Session | null
  error?: LoadFailure
}
export type LoadSession = {
  snapshot(): LoadSnapshot
  subscribe(listener: (snapshot: LoadSnapshot) => void): () => void
  start(): Promise<void>
  resume(): Promise<void>
  restart(): void
  dispose(): void
}
export type LoadReady = {
  engine: Engine
  catalog: Catalog
  profile: Profile
  record: Profile | null
  account: Session | null
}
export type LoadDeps = {
  sheet: string | null
  onStats: (stats: Stats) => void
  onFinished: () => void
  onReady: (ready: LoadReady) => void
}

export const TOTAL_ASSETS = 49
const STALL_TIMEOUT_MS = 25000
const SLOW_HINT_MS = 8000
const BOOT_TIMEOUT_MS = 10000

const IDLE_SNAPSHOT: LoadSnapshot = {
  phase: 'boot',
  label: '正在连接海风镇…',
  loaded: 0,
  total: TOTAL_ASSETS,
  bytesDone: 0,
  bytesTotal: 0,
  elapsedMs: 0,
  slow: false,
  account: null,
}
// 返回同一个对象引用，保证 useSyncExternalStore 的 getSnapshot 结果稳定。
export const idleSnapshot = (): LoadSnapshot => IDLE_SNAPSHOT

class BootError extends Error {
  path: string
  status?: number
  origin: unknown
  constructor(path: string, cause: unknown) {
    super('无法连接海风镇服务：GET /api/' + path)
    this.name = 'BootError'
    this.path = path
    this.status = cause instanceof ResponseError ? cause.status : undefined
    this.origin = cause
  }
}

const shortName = (url: string) => {
  const file = (url.split('?')[0].split('/').pop() ?? url)
    .replace(/\.[0-9a-f]{8}\.glb$/i, '')
    .replace(/\.glb$/i, '')
  return file
}

export function describeLoadFailure(
  error: unknown,
  context: { url?: string; loaded: number; total: number; label?: string },
): LoadFailure {
  const loaded = context.loaded
  const total = context.total
  const name = context.label ?? (context.url ? shortName(context.url) : '模型资源')
  if (error instanceof BootError) {
    const reason =
      error.status && error.status > 0
        ? 'HTTP ' + error.status
        : error.status === 0
          ? '请求超时'
          : '网络中断'
    const origin =
      error.origin instanceof Error ? error.origin.message : String(error.origin)
    return {
      kind: 'boot',
      title: '无法连接服务器',
      detail: `无法连接海风镇服务（GET /api/${error.path} 失败：${reason}）。`,
      technical: origin,
      canResume: true,
    }
  }
  if (error instanceof LoadError) {
    const origin =
      error.cause instanceof Error ? error.cause.message : String(error.cause ?? '')
    if (error.kind === 'timeout')
      return {
        kind: 'timeout',
        title: '加载超时',
        detail: `超过 ${Math.round(idleTimeoutMs() / 1000)} 秒没有收到「${name}」的模型数据（已加载 ${loaded} / ${total}）。`,
        technical: origin || error.message,
        canResume: true,
      }
    if (error.kind === 'http') {
      const status = error.status ?? 0
      const target = context.url ?? error.url ?? name
      if (status === 404)
        return {
          kind: 'http',
          title: '资源缺失',
          detail: `找不到资源 ${target}（HTTP 404），可能是发布了旧版本页面。`,
          technical: 'HTTP 404',
          canResume: true,
        }
      if (status >= 500)
        return {
          kind: 'http',
          title: '服务器暂时不可用',
          detail: `服务器返回 HTTP ${status}（资源：${target}）。请稍后重试。`,
          technical: 'HTTP ' + status,
          canResume: true,
        }
      return {
        kind: 'http',
        title: '资源加载失败',
        detail: `服务器返回 HTTP ${status}（资源：${target}）。`,
        technical: 'HTTP ' + status,
        canResume: true,
      }
    }
    if (error.kind === 'parse')
      return {
        kind: 'parse',
        title: '资源解析失败',
        detail: `模型文件内容不完整（${name}）。`,
        technical: origin || error.message,
        canResume: true,
      }
    return {
      kind: 'network',
      title: '网络连接中断，加载未完成',
      detail: `浏览器与服务器的连接被中断（可能是网络波动或代理断开了大文件传输）。已完成 ${loaded} / ${total}，可点击重试从断点继续。`,
      technical: (origin || error.message) + (error.url ? ' · ' + error.url : ''),
      canResume: true,
    }
  }
  return {
    kind: 'network',
    title: '网络连接中断，加载未完成',
    detail: `浏览器与服务器的连接被中断（可能是网络波动或代理断开了大文件传输）。已完成 ${loaded} / ${total}，可点击重试从断点继续。`,
    technical: error instanceof Error ? error.message : String(error),
    canResume: true,
  }
}

const assetUrl = (file: string) => new URL('/' + file, endpoints.assets).href

export function createLoadSession(canvas: HTMLCanvasElement, deps: LoadDeps): LoadSession {
  const listeners = new Set<(snapshot: LoadSnapshot) => void>()
  const stallTimeout = () => Math.max(STALL_TIMEOUT_MS, idleTimeoutMs() + 5000)
  let phase: LoadPhase = 'boot'
  let label = '正在连接海风镇…'
  let loaded = 0
  const total = TOTAL_ASSETS
  let bytesDone = 0
  let bytesTotal = 0
  let startedAt = 0
  let lastProgressAt = 0
  let slow = false
  let failure: LoadFailure | undefined
  let current: LoadSnapshot = idleSnapshot()
  let engine: Engine | null = null
  let catalog: Catalog | null = null
  let record: Profile | null | undefined
  let account: Session | undefined
  let profileFailed = false
  let accountFailed = false
  let mounted = false
  let restLoaded = false
  let avatarMounted = false
  let interiorDone = false
  let interiorActive = false
  let interior: Promise<void> | null = null
  let apiController: AbortController | null = null
  let watchdogTimer: ReturnType<typeof setInterval> | null = null
  let emitPending = false
  let busy = false
  let disposed = false
  let watchdogTripped = false
  let startedAtFirst = false
  let lastAssetId = ''
  let lastUrl = ''

  const labelFor = (urlOrId: string) => {
    const assets = catalog?.manifest.assets ?? {}
    if (assets[urlOrId]) return assets[urlOrId].label
    for (const [id, asset] of Object.entries(assets)) {
      if (urlOrId === id) return asset.label
      if (urlOrId.endsWith(asset.url ?? asset.file) || urlOrId.endsWith(asset.file))
        return asset.label
    }
    const manifest = catalog?.manifest
    if (manifest) {
      const wardrobe = manifest.wardrobe_url ?? manifest.wardrobe
      if (wardrobe && urlOrId.endsWith(wardrobe)) return '角色换装素材'
      const harbor = manifest.interior?.harbor
      if (harbor && (urlOrId.endsWith(harbor.url ?? '') || urlOrId.endsWith(harbor.file)))
        return '住宅室内'
    }
    return undefined
  }

  const urlForAsset = (id: string) => {
    const asset = catalog?.manifest.assets[id]
    if (!asset) return ''
    return assetUrl(asset.url ?? asset.file)
  }

  function buildSnapshot(): LoadSnapshot {
    return {
      phase,
      label,
      loaded,
      total,
      bytesDone,
      bytesTotal,
      elapsedMs: startedAt ? Math.round(performance.now() - startedAt) : 0,
      slow,
      account: account ?? null,
      ...(failure ? { error: failure } : {}),
    }
  }

  function emit() {
    emitPending = false
    current = buildSnapshot()
    for (const listener of listeners) listener(current)
  }

  function schedule() {
    if (emitPending || disposed) return
    emitPending = true
    const run = () => {
      if (emitPending) emit()
    }
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(run)
    else setTimeout(run, 16)
  }

  function flush() {
    if (disposed) return
    emitPending = false
    emit()
  }

  function fail(error: unknown) {
    phase = 'error'
    slow = false
    const url = error instanceof LoadError ? error.url : lastUrl || undefined
    const name = url ? labelFor(url) : lastAssetId ? labelFor(lastAssetId) : undefined
    failure = describeLoadFailure(error, { url, loaded, total, label: name })
    flush()
  }

  function onAssetProgress(progress: AssetProgress) {
    const now = performance.now()
    if (progress.bytesDone > bytesDone || progress.loaded > loaded) lastProgressAt = now
    if (progress.id) {
      lastAssetId = progress.id
      lastUrl = urlForAsset(progress.id) || lastUrl
    }
    bytesDone = Math.max(bytesDone, progress.bytesDone)
    bytesTotal = Math.max(bytesTotal, progress.bytesTotal)
    loaded = Math.max(loaded, progress.loaded)
    if (slow) slow = false
    schedule()
  }

  function stopWatchdog() {
    if (watchdogTimer) clearInterval(watchdogTimer)
    watchdogTimer = null
  }

  function tick() {
    if (disposed) return
    if (!busy && !interiorActive) return
    if (phase === 'error') return
    const idle = performance.now() - lastProgressAt
    const nextSlow = idle > SLOW_HINT_MS
    if (nextSlow !== slow) slow = nextSlow
    if (idle > stallTimeout() && !watchdogTripped) {
      watchdogTripped = true
      apiController?.abort()
      engine?.cancel()
    }
    schedule()
  }

  function startWatchdog() {
    if (watchdogTimer) return
    watchdogTimer = setInterval(tick, 1000)
  }

  async function bootStage(): Promise<void> {
    phase = 'boot'
    label = '正在连接海风镇…'
    failure = undefined
    flush()
    const controller = new AbortController()
    apiController = controller
    const signal = controller.signal
    const worldTask = (async () => {
      if (catalog) return
      try {
        catalog = await loadWorld(signal)
      } catch (error) {
        if (disposed || signal.aborted) throw error
        throw new BootError('world', error)
      }
    })()
    const profileTask = (async () => {
      if (record !== undefined && !profileFailed) return
      try {
        record = await readProfile(signal)
        profileFailed = false
      } catch (error) {
        if (disposed || signal.aborted) throw error
        record = null
        profileFailed = true
      }
    })()
    const accountTask = (async () => {
      if (account !== undefined && !accountFailed) return
      try {
        account = await me(signal, BOOT_TIMEOUT_MS)
        accountFailed = false
      } catch (error) {
        if (disposed || signal.aborted) throw error
        account = undefined
        accountFailed = true
      }
      if (!disposed) flush()
    })()
    const results = await Promise.allSettled([worldTask, profileTask, accountTask])
    const rejected = results.find(
      (result): result is PromiseRejectedResult => result.status === 'rejected',
    )
    if (rejected) throw rejected.reason
  }

  function assetEntries(data: Catalog): AssetEntry[] {
    return Object.values(data.manifest.assets).map((asset) => ({
      id: asset.id,
      url: assetUrl(asset.url ?? asset.file),
    }))
  }

  async function loadInterior(activeEngine: Engine): Promise<void> {
    if (disposed) return
    if (interior) return interior
    if (interiorDone) return
    interiorActive = true
    phase = 'interior'
    label = '正在后台装载住宅室内'
    lastProgressAt = performance.now()
    flush()
    const task = activeEngine
      .ensureInterior((progress) => onAssetProgress(progress))
      .then(() => {
        interiorActive = false
        if (disposed) return
        interiorDone = true
        loaded = Math.max(loaded, Object.keys(activeEngine.files).length)
        phase = 'ready'
        label = '已进入海风镇'
        flush()
      })
      .catch((error) => {
        interiorActive = false
        if (disposed) return
        if (watchdogTripped) fail(new LoadError('timeout', '加载停滞超时', { url: lastUrl }))
        else fail(error)
      })
      .finally(() => {
        interior = null
        startWatchdog()
        if (!interiorActive && !busy) stopWatchdog()
      })
    interior = task
    return task
  }

  async function advance(): Promise<void> {
    if (disposed || busy) return
    busy = true
    watchdogTripped = false
    failure = undefined
    if (!startedAtFirst) {
      startedAt = performance.now()
      startedAtFirst = true
    }
    lastProgressAt = performance.now()
    slow = false
    startWatchdog()
    try {
      await bootStage()
      if (disposed) return
      const data = catalog!
      if (!engine) {
        engine = createEngine(canvas, data, {
          sheet: deps.sheet,
          stats: deps.onStats,
          finished: () => {
            engine?.selectClip('Idle')
            deps.onFinished()
          },
        })
      }
      const active = engine
      loaded = Math.max(loaded, Object.keys(active.files).length)
      const entries = assetEntries(data)
      const used = new Set(data.map.instances.map((item) => item.id))
      const visible = entries.filter((entry) => used.has(entry.id))
      const rest = entries.filter((entry) => !used.has(entry.id))
      if (!mounted) {
        phase = 'town'
        label = '正在装载海风镇——建筑与街景'
        flush()
        await active.loadStage('town', visible, onAssetProgress)
        if (disposed) return
        active.mountWorld()
        mounted = true
      }
      if (!restLoaded) {
        await active.loadStage('town', rest, onAssetProgress)
        if (disposed) return
        restLoaded = true
      }
      if (!avatarMounted) {
        phase = 'wardrobe'
        label = '正在准备角色换装素材'
        flush()
        const manifest = data.manifest
        await active.loadStage(
          'wardrobe',
          [{ id: 'Wardrobe', url: assetUrl(manifest.wardrobe_url ?? manifest.wardrobe) }],
          onAssetProgress,
        )
        if (disposed) return
        active.mountAvatar()
        avatarMounted = true
      }
      loaded = Math.max(loaded, Object.keys(active.files).length)
      phase = 'ready'
      label = '已进入海风镇'
      slow = false
      flush()
      const start = record ?? { name: '旅行者', id: 'Leo', style: data.styles.presets.Leo }
      deps.onReady({
        engine: active,
        catalog: data,
        profile: start,
        record: record ?? null,
        account: account ?? null,
      })
      if (!interiorDone) void loadInterior(active)
    } catch (error) {
      if (disposed) return
      if (watchdogTripped) fail(new LoadError('timeout', '加载停滞超时', { url: lastUrl }))
      else fail(error)
    } finally {
      busy = false
      if (!interiorActive) stopWatchdog()
    }
  }

  function teardown() {
    apiController?.abort()
    apiController = null
    stopWatchdog()
    engine?.dispose()
    engine = null
    interior = null
    interiorActive = false
  }

  function resume(): Promise<void> {
    if (disposed || busy) return Promise.resolve()
    if (avatarMounted && engine) {
      if (!interiorDone) {
        watchdogTripped = false
        slow = false
        return loadInterior(engine)
      }
      return Promise.resolve()
    }
    return advance()
  }

  function restart() {
    if (disposed) return
    teardown()
    phase = 'boot'
    label = '正在连接海风镇…'
    loaded = 0
    bytesDone = 0
    bytesTotal = 0
    slow = false
    failure = undefined
    startedAt = 0
    startedAtFirst = false
    catalog = null
    record = undefined
    account = undefined
    profileFailed = false
    accountFailed = false
    mounted = false
    restLoaded = false
    avatarMounted = false
    interiorDone = false
    watchdogTripped = false
    lastAssetId = ''
    lastUrl = ''
    flush()
    void advance()
  }

  function dispose() {
    if (disposed) return
    disposed = true
    stopWatchdog()
    apiController?.abort()
    engine?.dispose()
    engine = null
    listeners.clear()
  }

  return {
    snapshot: () => current,
    subscribe: (listener) => {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    start: () => {
      if (startedAtFirst) return Promise.resolve()
      return advance()
    },
    resume,
    restart,
    dispose,
  }
}
