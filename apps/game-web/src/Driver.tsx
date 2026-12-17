import type { Citizen } from '../../../packages/protocol'

const labels: Record<string, string> = {
  model: '模型 · DeepSeek',
  rules: '本地规则',
  paused: '已暂停',
  manual: '手动',
  thinking: '思考中',
  error: '调度异常',
  idle: '未绑定',
}

type Badge = Pick<Citizen, 'id' | 'driver' | 'driverMode' | 'driverReason'>

export function DriverBadge({ npc }: { npc: Badge }) {
  const mode = npc.driverMode ?? 'rules'
  const label = labels[mode] ?? npc.driver ?? '本地规则'
  const reason = npc.driverReason ?? null
  return (
    <span className={'driverBadge driver-' + mode} data-driver={npc.id} data-driver-mode={mode}>
      {label}
      {mode === 'rules' && reason && <small title={reason}>{reason}</small>}
    </span>
  )
}
