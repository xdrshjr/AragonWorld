import type { GLTF } from 'three/addons/loaders/GLTFLoader.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'

export type AssetEntry = { id: string; url: string; bytes?: number }
export type AssetProgress = {
  id: string
  loaded: number
  total: number
  bytesDone: number
  bytesTotal: number
}
export type AssetFailure = { id: string; url: string; reason: LoadError }
export type AssetLoader = {
  load(
    entries: AssetEntry[],
    onProgress: (progress: AssetProgress) => void,
  ): Promise<Record<string, GLTF>>
  register(entries: AssetEntry[]): void
  ensure(id: string): Promise<GLTF>
  get(id: string): GLTF | undefined
  loadedIds(): string[]
  cancel(): void
  dispose(): void
}

export class LoadError extends Error {
  kind: 'timeout' | 'network' | 'http' | 'parse' | 'aborted'
  status?: number
  url?: string
  cause?: unknown
  failed?: AssetFailure[]
  constructor(
    kind: LoadError['kind'],
    message: string,
    options: { status?: number; url?: string; cause?: unknown } = {},
  ) {
    super(message)
    this.name = 'LoadError'
    this.kind = kind
    this.status = options.status
    this.url = options.url
    this.cause = options.cause
  }
}

// 空闲超时：连续无新字节才会触发；慢速但持续有字节流动的下载不会被误杀。
export const FILE_IDLE_TIMEOUT_MS = 20000
// 单文件总时长硬上限，防止极端情况下无限挂起。
export const FILE_TOTAL_TIMEOUT_MS = 900000
export const FILE_RETRIES = 2

const readNumber = (value: unknown, fallback: number, minimum: number) => {
  const parsed = Number(value)
  return value !== undefined && value !== '' && Number.isFinite(parsed) && parsed >= minimum
    ? parsed
    : fallback
}

/** 默认空闲超时（允许 VITE_LOAD_TIMEOUT_MS 覆盖，单位毫秒）。 */
export const idleTimeoutMs = () =>
  readNumber(import.meta.env.VITE_LOAD_TIMEOUT_MS, FILE_IDLE_TIMEOUT_MS, 1)

const retriesDefault = () => readNumber(import.meta.env.VITE_LOAD_RETRIES, FILE_RETRIES, 0)

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

function toLoadError(error: unknown, url: string): LoadError {
  if (error instanceof LoadError) return error
  return new LoadError('network', messageOf(error), { url, cause: error })
}

function disposeGltf(gltf: GLTF) {
  gltf.scene.traverse((object) => {
    const mesh = object as {
      geometry?: { dispose(): void }
      material?: { dispose(): void } | { dispose(): void }[]
    }
    mesh.geometry?.dispose()
    if (Array.isArray(mesh.material)) mesh.material.forEach((m) => m.dispose())
    else mesh.material?.dispose()
  })
}

export function createAssetLoader(options: {
  signal: AbortSignal
  idleTimeoutMs?: number
  totalTimeoutMs?: number
  retries?: number
}): AssetLoader {
  const idleTimeout = options.idleTimeoutMs ?? idleTimeoutMs()
  const totalTimeout = options.totalTimeoutMs ?? FILE_TOTAL_TIMEOUT_MS
  const retries = options.retries ?? retriesDefault()
  const parser = new GLTFLoader()
  const models = new Map<string, GLTF>()
  const entries = new Map<string, AssetEntry>()
  const active = new Set<AbortController>()
  const bytes = new Map<string, number>()
  const totals = new Map<string, number>()
  const master = new AbortController()
  let disposed = false
  const relay = () => master.abort()
  if (options.signal.aborted) master.abort()
  else options.signal.addEventListener('abort', relay, { once: true })
  master.signal.addEventListener('abort', () => active.forEach((item) => item.abort()), {
    once: true,
  })

  const sumBytes = (map: Map<string, number>) => {
    let total = 0
    for (const value of map.values()) total += value
    return total
  }

  async function readBody(
    response: Response,
    onChunk: (received: number) => void,
  ): Promise<ArrayBuffer> {
    if (!response.body) {
      const buffer = await response.arrayBuffer()
      onChunk(buffer.byteLength)
      return buffer
    }
    const reader = response.body.getReader()
    const chunks: Uint8Array[] = []
    let received = 0
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      if (!value) continue
      chunks.push(value)
      received += value.byteLength
      onChunk(received)
    }
    const output = new Uint8Array(received)
    let offset = 0
    for (const chunk of chunks) {
      output.set(chunk, offset)
      offset += chunk.byteLength
    }
    return output.buffer
  }

  async function attemptLoad(
    entry: AssetEntry,
    onProgress: (progress: AssetProgress) => void,
  ): Promise<GLTF> {
    const controller = new AbortController()
    active.add(controller)
    const abortMaster = () => controller.abort()
    master.signal.addEventListener('abort', abortMaster, { once: true })
    let timedOut = false
    let idleTimer: ReturnType<typeof setTimeout> | undefined
    const idle = () => {
      clearTimeout(idleTimer)
      idleTimer = setTimeout(() => {
        timedOut = true
        controller.abort()
      }, idleTimeout)
    }
    const totalTimer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, totalTimeout)
    idle()
    const notify = (received: number) => {
      bytes.set(entry.id, received)
      onProgress({
        id: entry.id,
        loaded: models.size,
        total: entries.size,
        bytesDone: sumBytes(bytes),
        bytesTotal: sumBytes(totals),
      })
    }
    try {
      const response = await fetch(entry.url, { signal: controller.signal })
      if (!response.ok)
        throw new LoadError('http', `HTTP ${response.status}`, {
          status: response.status,
          url: entry.url,
        })
      const length = Number(response.headers.get('content-length'))
      if (Number.isFinite(length) && length > 0) totals.set(entry.id, length)
      else if (entry.bytes) totals.set(entry.id, entry.bytes)
      const buffer = await readBody(response, (received) => {
        idle()
        notify(received)
      })
      clearTimeout(idleTimer)
      try {
        return await parser.parseAsync(buffer, new URL('.', entry.url).href)
      } catch (error) {
        throw new LoadError('parse', '模型解析失败', { url: entry.url, cause: error })
      }
    } catch (error) {
      if (error instanceof LoadError) throw error
      if (timedOut) throw new LoadError('timeout', '加载超时', { url: entry.url })
      if (master.signal.aborted || controller.signal.aborted)
        throw new LoadError('aborted', '已取消加载', { url: entry.url })
      throw new LoadError('network', messageOf(error), { url: entry.url, cause: error })
    } finally {
      clearTimeout(idleTimer)
      clearTimeout(totalTimer)
      master.signal.removeEventListener('abort', abortMaster)
      active.delete(controller)
    }
  }

  async function loadOne(
    entry: AssetEntry,
    onProgress: (progress: AssetProgress) => void,
  ): Promise<GLTF> {
    let lastError: LoadError | undefined
    for (let attempt = 0; attempt <= retries; attempt++) {
      if (attempt > 0) await wait(attempt === 1 ? 500 : 1500)
      if (master.signal.aborted || disposed)
        throw new LoadError('aborted', '已取消加载', { url: entry.url })
      try {
        return await attemptLoad(entry, onProgress)
      } catch (error) {
        const failure = toLoadError(error, entry.url)
        if (failure.kind === 'aborted') throw failure
        lastError = failure
      }
    }
    throw lastError ?? new LoadError('network', '加载失败', { url: entry.url })
  }

  async function load(
    list: AssetEntry[],
    onProgress: (progress: AssetProgress) => void,
  ): Promise<Record<string, GLTF>> {
    for (const entry of list) entries.set(entry.id, entry)
    const missing = list.filter((entry) => !models.has(entry.id))
    const failures: AssetFailure[] = []
    await Promise.all(
      missing.map(async (entry) => {
        try {
          const gltf = await loadOne(entry, onProgress)
          if (disposed) {
            disposeGltf(gltf)
            throw new LoadError('aborted', '已取消加载', { url: entry.url })
          }
          models.set(entry.id, gltf)
          if (!bytes.has(entry.id)) bytes.set(entry.id, 0)
          onProgress({
            id: entry.id,
            loaded: models.size,
            total: entries.size,
            bytesDone: sumBytes(bytes),
            bytesTotal: sumBytes(totals),
          })
        } catch (error) {
          failures.push({ id: entry.id, url: entry.url, reason: toLoadError(error, entry.url) })
        }
      }),
    )
    if (failures.length) {
      const first = failures[0].reason
      first.failed = failures
      throw first
    }
    const result: Record<string, GLTF> = {}
    for (const entry of list) {
      const gltf = models.get(entry.id)
      if (gltf) result[entry.id] = gltf
    }
    return result
  }

  async function ensure(id: string): Promise<GLTF> {
    const existing = models.get(id)
    if (existing) return existing
    const entry = entries.get(id)
    if (!entry) throw new LoadError('network', '资源尚未登记：' + id)
    const result = await load([entry], () => {})
    return result[id]
  }

  function cancel() {
    for (const controller of active) controller.abort()
  }

  function dispose() {
    disposed = true
    master.abort()
    cancel()
    active.clear()
    options.signal.removeEventListener('abort', relay)
  }

  function register(list: AssetEntry[]) {
    for (const entry of list) entries.set(entry.id, entry)
  }

  return {
    load,
    register,
    ensure,
    get: (id: string) => models.get(id),
    loadedIds: () => [...models.keys()],
    cancel,
    dispose,
  }
}
