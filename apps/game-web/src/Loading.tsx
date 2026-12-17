import type { LoadSnapshot } from './load'
import { Newcomer } from './Newcomer'

const megabytes = (bytes: number) => (bytes / (1024 * 1024)).toFixed(1)

export function Loading({
  snapshot,
  onRetry,
  onRestart,
  onLogin,
  onRegister,
}: {
  snapshot: LoadSnapshot
  onRetry: () => void
  onRestart: () => void
  onLogin: () => void
  onRegister: () => void
}) {
  const percent = snapshot.total ? Math.min(100, (snapshot.loaded / snapshot.total) * 100) : 0
  const seconds = Math.round(snapshot.elapsedMs / 1000)
  const showBytes = snapshot.bytesTotal > 0
  return (
    <div
      className="glass"
      id="loading"
      data-phase={snapshot.phase}
      data-loaded={snapshot.loaded}
      data-total={snapshot.total}
    >
      <span className="loading-label">{snapshot.label}</span>
      <div
        className="progress"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={snapshot.total}
        aria-valuenow={snapshot.loaded}
      >
        <i style={{ width: `${percent}%` }} />
      </div>
      <small>
        {snapshot.loaded} / {snapshot.total}
        {showBytes
          ? ` · ${megabytes(snapshot.bytesDone)} MB / ${megabytes(snapshot.bytesTotal)} MB`
          : ''}
        · 已用 {seconds}s
      </small>
      {snapshot.slow && <small className="slow">网络较慢，仍在继续加载…</small>}
      {snapshot.error && (
        <div role="alert" className="load-error">
          <strong>{snapshot.error.title}</strong>
          <p>{snapshot.error.detail}</p>
          <button id="retry" className="active" onClick={onRetry}>
            重试（从断点继续）
          </button>
          <button id="restart" onClick={onRestart} className="plain">
            重新开始
          </button>
          <details>
            <summary>技术详情</summary>
            <code>{snapshot.error.technical}</code>
          </details>
        </div>
      )}
      <Newcomer
        id="newcomer"
        account={snapshot.account}
        onLogin={onLogin}
        onRegister={onRegister}
      />
    </div>
  )
}
