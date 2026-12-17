import { useEffect, useRef, useState } from 'react'
import Alert from 'antd/es/alert'
import Button from 'antd/es/button'
import Checkbox from 'antd/es/checkbox'
import Drawer from 'antd/es/drawer'
import Input from 'antd/es/input'
import InputNumber from 'antd/es/input-number'
import Select from 'antd/es/select'
import Space from 'antd/es/space'
import Switch from 'antd/es/switch'
import Tag from 'antd/es/tag'
import Timeline from 'antd/es/timeline'
import { request, send } from '../../../packages/protocol'
import './npcs.css'

const caps = {
  model: 'DeepSeek 决策',
  explore: '探索',
  chat: '聊天',
  friends: '交友',
  dm: '私信',
  meet: '约见',
  work: '工作',
  buy: '购物与使用',
  trade: '好友交易',
  visit: '串门与邀请',
  ride: '悬浮板',
}
type Cap = keyof typeof caps
const keys = Object.keys(caps) as Cap[]
type Policy = Record<Cap, boolean> & {
  profession: string
  workplace: string
  persona: string
  wish: string
  daily: number
  reserve: number
  revision: number
}
type Decision = {
  stamp: number
  goal: string
  reason: string
  text: string
  source: string
  ok: boolean
}
type Row = {
  id: string
  name: string
  policy: Policy
  applied: boolean
  paused: boolean
  spent: number
  calls: number
  cost: number
  lastCall: number | null
  lastSuccess: number | null
  history?: Decision[]
  runtime: {
    driver?: string
    driverMode?: string
    driverReason?: string | null
    running?: boolean
    fallback?: string
    goal?: string
    intent?: string
    coins?: number
    friends?: number
    position?: string
    last?: number
    failures?: number
  }
}
type RoomRow = {
  room: string
  online: number
  capacity: number
  status: string
  deepseek?: boolean
  driver?: { model: number; rules: number }
}
type Data = {
  rows: Row[]
  rooms?: RoomRow[]
  local: boolean
  models: boolean
  ready: boolean
  stopped: boolean
  professions: Record<
    string,
    { name: string; title: string; start: string; end: string; pay: number }
  >
  places: Record<string, string>
}
const stamp = (t?: number | null) =>
  t
    ? new Date(t * 1000).toLocaleString('zh-CN', {
        month: 'numeric',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
      })
    : '暂无'
const path = 'admin/npcs'

export function Npcs({ settings }: { settings: () => void }) {
  const [data, setData] = useState<Data>(),
    [error, warn] = useState(''),
    [busy, setBusy] = useState(false)
  const [id, open] = useState(''),
    [draft, edit] = useState<Policy>(),
    [history, show] = useState<Decision[]>([])
  const [selected, select] = useState<string[]>([]),
    [cap, setCap] = useState<Cap>('model')
  const cursor = useRef(0)
  async function load(key: string) {
    const seq = ++cursor.current
    try {
      const [next, detail] = await Promise.all([
        request<Data>(path),
        key ? request<Row>(path + '/' + key) : undefined,
      ])
      if (seq === cursor.current) {
        setData(next)
        show(detail?.history ?? [])
      }
    } catch (e) {
      if (seq === cursor.current) warn((e as Error).message)
    }
  }
  useEffect(() => {
    load(id)
    const t = setInterval(() => load(id), 2000)
    return () => {
      clearInterval(t)
      cursor.current++
    }
  }, [id])
  async function apply(action: string, ids: string[], changes?: Partial<Record<Cap, boolean>>) {
    setBusy(true)
    warn('')
    try {
      if (action === 'save') {
        await send(path + '/' + id, draft, 'PUT')
        open('')
      } else await send(path + '/control', { action, ids, changes: changes ?? {} })
      await load(action === 'save' ? '' : id)
    } catch (e) {
      warn((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  if (!data) return <article>{error || '正在连接世界服务…'}</article>
  const { rows, professions, places } = data,
    all = rows.map((r) => r.id)
  const running = rows.filter((r) => r.runtime.running).length
  const current = rows.find((r) => r.id === id)
  const job = draft && professions[draft.profession]
  const message = error && <Alert type="error" message={error} closable onClose={() => warn('')} />
  return (
    <section className="npc-board">
      <article>
        <div className="row">
          <h3>
            常驻居民　{running} / {rows.length} 运行中
          </h3>
          <Space wrap>
            <Button disabled={busy} onClick={() => apply('pause', all)}>
              全部暂停
            </Button>
            <Button disabled={busy || data.stopped} onClick={() => apply('resume', all)}>
              全部恢复
            </Button>
            <Button type="primary" onClick={settings}>
              模型与费用
            </Button>
          </Space>
        </div>
        <Alert
          type={data.stopped || !data.models || !data.ready ? 'warning' : 'success'}
          showIcon
          message={
            data.stopped
              ? '全镇托管已停止，请在世界调度中恢复。'
              : data.local
                ? '单机版由本地规则持续调度。请在主分服管理后台设置 DeepSeek 费用。'
                : !data.models
                  ? '当前使用本地规则。需要 DeepSeek 时，请在「模型与费用」设置单价、每日上限并开启自动调用。'
                  : !data.ready
                    ? '实时服务或模型配置未就绪，请检查服务器。'
                    : '已启用混合驱动，居民卡片显示当前实际决策来源。'
          }
        />
        {message}
        {!!data.rooms?.length && (
          <div className="npc-rooms">
            <b>按线容量</b>
            <Space wrap>
              {data.rooms.map((r) => (
                <Tag
                  key={r.room}
                  color={
                    r.status === 'open'
                      ? 'green'
                      : r.status === 'full'
                        ? 'orange'
                        : 'default'
                  }
                >
                  {r.room} · 在线 {r.online}/{r.capacity} · {r.status}
                  {r.driver ? ' · 模型 ' + r.driver.model + '/规则 ' + r.driver.rules : ''}
                </Tag>
              ))}
            </Space>
          </div>
        )}
        <div className="npc-tools">
          <Checkbox
            checked={selected.length === all.length}
            indeterminate={!!selected.length && selected.length < all.length}
            onChange={(e) => select(e.target.checked ? all : [])}
          >
            全选 · 已选 {selected.length}
          </Checkbox>
          <Select
            value={cap}
            aria-label="批量能力"
            onChange={setCap}
            options={keys.map((k) => ({ value: k, label: caps[k] }))}
          />
          <Button
            disabled={busy || !selected.length}
            onClick={() => apply('permissions', selected, { [cap]: true })}
          >
            批量授权
          </Button>
          <Button
            disabled={busy || !selected.length}
            onClick={() => apply('permissions', selected, { [cap]: false })}
          >
            撤销授权
          </Button>
        </div>
      </article>
      <div className="npc-grid">
        {rows.map((r) => {
          const m = r.runtime
          return (
            <article key={r.id} data-citizen={r.id}>
              <div className="row">
                <Checkbox
                  checked={selected.includes(r.id)}
                  onChange={(e) =>
                    select(
                      e.target.checked ? [...selected, r.id] : selected.filter((k) => k !== r.id),
                    )
                  }
                >
                  <b>{r.name}</b>　{professions[r.policy.profession].name}
                </Checkbox>
                <Tag
                  title={m.driverReason || undefined}
                  color={
                    m.driverMode === 'model' || m.driver === 'DeepSeek'
                      ? 'blue'
                      : !m.driver ||
                          m.driver.includes('异常') ||
                          m.driver === '本地降级' ||
                          m.driverMode === 'error'
                        ? 'orange'
                        : m.running
                          ? 'green'
                          : 'default'
                  }
                >
                  {!m.driver
                    ? '等待服务'
                    : !r.applied && m.driver !== '调度异常'
                      ? '同步中'
                      : m.driver}
                </Tag>
              </div>
              <div className="npc-focus">
                <b>
                  {m.running
                    ? m.goal || m.intent || '自主活动'
                    : m.driver
                      ? '等待恢复'
                      : '暂无实时数据'}
                </b>
                <small>
                  {m.running && m.goal ? m.intent + ' · ' : '位置　'}
                  {m.position || '—'}
                </small>
              </div>
              <dl>
                {Object.entries({
                  资产与关系: (m.coins ?? '—') + ' 贝币　·　' + (m.friends ?? '—') + ' 位好友',
                  今日已花: r.spent + ' / ' + r.policy.daily + ' 贝币',
                  最近活动: stamp(m.last),
                  最近请求: stamp(r.lastCall),
                  最近成功: stamp(r.lastSuccess),
                  '近 1 小时请求': r.calls + ' 次　·　今日 ¥' + r.cost.toFixed(4),
                }).map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              <small>
                {(m.driverReason ? m.driverReason + ' · ' : '') +
                  (m.fallback ||
                    ((m.failures ?? 0) > 0 ? '行动受阻，正在调整计划' : '每 2 秒同步一次'))}
              </small>
              <div className="npc-tools">
                <Button
                  type="primary"
                  onClick={() => {
                    open(r.id)
                    edit(r.policy)
                    show([])
                  }}
                >
                  配置与记录
                </Button>
                <Button disabled={busy || !m.running} onClick={() => apply('replan', [r.id])}>
                  重新规划
                </Button>
                <Button
                  disabled={busy || data.stopped}
                  onClick={() => apply(r.paused ? 'resume' : 'pause', [r.id])}
                >
                  {r.paused ? '恢复' : '暂停'}
                </Button>
              </div>
            </article>
          )
        })}
      </div>
      <Drawer
        open={!!id}
        title={current?.name + ' · 居民档案'}
        width={510}
        onClose={() => open('')}
        extra={
          <Button type="primary" loading={busy} onClick={() => apply('save', [id])}>
            保存配置
          </Button>
        }
      >
        {message}
        {draft && job && (
          <div className="npc-edit">
            <label>
              人设
              <Input.TextArea
                value={draft.persona}
                maxLength={400}
                rows={3}
                placeholder="留空保留居民自己的性格"
                onChange={(e) => edit({ ...draft, persona: e.target.value })}
              />
            </label>
            <label>
              长期愿望
              <Input.TextArea
                value={draft.wish}
                maxLength={240}
                rows={2}
                placeholder="留空由居民自主形成"
                onChange={(e) => edit({ ...draft, wish: e.target.value })}
              />
            </label>
            <div className="npc-pair">
              <label>
                职业
                <Select
                  value={draft.profession}
                  options={Object.entries(professions).map(([value, p]) => ({
                    value,
                    label: p.name,
                  }))}
                  onChange={(profession) =>
                    edit({ ...draft, profession, workplace: professions[profession].start })
                  }
                />
              </label>
              <label>
                工作地点
                <Select
                  value={draft.workplace}
                  options={Object.entries(places)
                    .filter(([v]) => v !== job.end)
                    .map(([value, label]) => ({ value, label }))}
                  onChange={(workplace) => edit({ ...draft, workplace })}
                />
              </label>
            </div>
            <small>
              {job.title} · 基础工资 {job.pay} 贝币
            </small>
            <div className="npc-pair">
              {(['daily', 'reserve'] as const).map((k) => (
                <label key={k}>
                  {k === 'daily' ? '每日消费上限' : '最低保留余额'}（贝币）
                  <InputNumber
                    min={0}
                    max={1000000}
                    precision={0}
                    value={draft[k]}
                    onChange={(v) => edit({ ...draft, [k]: v ?? 0 })}
                  />
                </label>
              ))}
            </div>
            <h3>自主能力</h3>
            <div className="npc-pair">
              {keys.map((k) => (
                <div key={k}>
                  <Switch
                    size="small"
                    checked={draft[k]}
                    onChange={(v) => edit({ ...draft, [k]: v })}
                  />
                  　{caps[k]}
                </div>
              ))}
            </div>
            <h3>最近决策</h3>
            {history.length ? (
              <Timeline
                items={history.map((h) => ({
                  color: h.ok ? 'green' : 'orange',
                  children: (
                    <>
                      <b>{h.goal}</b>　<Tag>{h.source}</Tag>
                      <p>{h.reason}</p>
                      <div>{h.text}</div>
                      <small>{stamp(h.stamp)}</small>
                    </>
                  ),
                }))}
              />
            ) : (
              <small>等待第一条完成记录</small>
            )}
          </div>
        )}
      </Drawer>
    </section>
  )
}
