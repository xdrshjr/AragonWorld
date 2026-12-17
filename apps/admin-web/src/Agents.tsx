import { useEffect, useState } from 'react'
import Alert from 'antd/es/alert'
import Button from 'antd/es/button'
import Switch from 'antd/es/switch'
import InputNumber from 'antd/es/input-number'
import Table from 'antd/es/table'
import Tag from 'antd/es/tag'
import Space from 'antd/es/space'
import Statistic from 'antd/es/statistic'
import { request, send } from '../../../packages/protocol'

type Options = {
  models: boolean
  stopped: boolean
  paused: string[]
  hourly: number
  parallel: number
  inputPrice: number
  outputPrice: number
  dayCost: number
}
type Row = {
  driver: string
  driverMode?: string
  driverReason?: string | null
  room?: string
  running: boolean
  id: string
  name: string
  kind: string
  intent: string
  paused: boolean
  position: string
  connected: boolean
  last: number
  failures: number
}
type Stats = {
  local: boolean
  options: Options
  roster: Row[]
  calls: number
  cost: number
  failed: number
  tokens: number
  latency: number
}
function driverColor(mode?: string, driver?: string) {
  if (mode === 'model' || driver === 'DeepSeek') return 'blue'
  if (mode === 'error' || driver === '本地降级' || (driver && driver.includes('异常'))) return 'orange'
  return 'default'
}
const fields = {
  hourly: '每小时请求上限',
  parallel: '并发请求数',
  inputPrice: '输入元 / 百万 Token',
  outputPrice: '输出元 / 百万 Token',
  dayCost: '每日自动调用上限（元）',
}
export function Agents() {
  const [data, show] = useState<Stats>(),
    [draft, set] = useState<Options>(),
    [message, warn] = useState(''),
    [roomFilter, setRoomFilter] = useState(''),
    [busy, wait] = useState(false)
  useEffect(() => {
    const c = new AbortController()
    const load = () =>
      request<Stats>('admin/agents', { signal: c.signal })
        .then(show)
        .catch((e) => {
          if (!c.signal.aborted) warn(e.message)
        })
    load()
    const timer = setInterval(load, 4000)
    return () => {
      clearInterval(timer)
      c.abort()
    }
  }, [])
  const cfg = draft ?? data?.options
  if (!cfg || !data) return <article>{message || '读取运行状态…'}</article>
  async function update(next: Options) {
    wait(true)
    try {
      show(await send<Stats>('admin/agents', next, 'PUT'))
      set(undefined)
      warn('')
    } catch (e) {
      warn((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const { options } = data
  const rooms = Array.from(
    new Set(data.roster.map((r) => r.room).filter((room): room is string => !!room)),
  )
  return (
    <>
      <article>
        <h2>自动决策 · 最近一小时</h2>
        <Space size={30} wrap>
          {Object.entries({
            自动请求: data.calls,
            Token: data.tokens,
            失败: data.failed,
            '平均耗时（毫秒）': data.latency,
            '今日预估及预留（元）': data.cost.toFixed(4),
          }).map(([title, value]) => (
            <Statistic key={title} title={title} value={value} />
          ))}
        </Space>
      </article>
      <article>
        <h2>世界调度</h2>
        {data.local && (
          <Alert type="info" message="单机版仅使用本地自动调度，付费自动调用请在主分服后台配置。" />
        )}
        {message && <Alert type="error" message={message} />}
        <Space wrap size={16}>
          <Button
            danger
            loading={busy}
            onClick={() => update({ ...options, stopped: !options.stopped })}
          >
            {options.stopped ? '恢复世界托管' : '紧急停止托管'}
          </Button>
          <Button
            disabled={!options.models || busy}
            onClick={() => update({ ...options, models: false })}
          >
            暂停自动模型调用
          </Button>
          <Tag color={options.models ? 'blue' : 'green'}>
            {options.models ? 'DeepSeek 混合驱动' : '本地自主行动'}
          </Tag>
        </Space>
        <p>费用按北京时间零点重置。失败或缺少用量回执的请求保留预估额度。请按模型实际计价填写。</p>
        <Space wrap>
          {(Object.keys(fields) as (keyof typeof fields)[]).map((k) => (
            <label key={k}>
              {fields[k]}
              <br />
              <InputNumber
                value={cfg[k]}
                min={k === 'parallel' ? 1 : 0}
                max={k === 'hourly' ? 600 : k === 'parallel' ? 16 : 100000}
                onChange={(v) => set({ ...cfg, [k]: v ?? 0 })}
              />
            </label>
          ))}
          <label>
            自动调用{' '}
            <Switch
              disabled={data.local}
              checked={cfg.models && !data.local}
              onChange={(v) => set({ ...cfg, models: v })}
            />
          </label>
          <Button
            type="primary"
            loading={busy}
            onClick={() => update({ ...cfg, paused: options.paused, stopped: options.stopped })}
          >
            保存调度设置
          </Button>
        </Space>
      </article>
      <article>
        <h2>角色运行状态 · {data.roster.length}</h2>
        {!!rooms.length && (
          <Space wrap style={{ marginBottom: 8 }}>
            <Button size="small" type={roomFilter ? 'default' : 'primary'} onClick={() => setRoomFilter('')}>
              全部线路
            </Button>
            {rooms.map((room) => (
              <Button
                key={room}
                size="small"
                type={roomFilter === room ? 'primary' : 'default'}
                onClick={() => setRoomFilter(room)}
              >
                {room}
              </Button>
            ))}
          </Space>
        )}
        {roomFilter && (
          <Alert
            type="info"
            message={'当前按线路筛选：' + roomFilter}
            closable
            onClose={() => setRoomFilter('')}
          />
        )}
        <Table<Row>
          rowKey="id"
          pagination={{ pageSize: 12 }}
          scroll={{ x: 740 }}
          dataSource={roomFilter ? data.roster.filter((r) => r.room === roomFilter) : data.roster}
          columns={[
            {
              title: '角色',
              render: (_, r) => (
                <>
                  {r.name} · {r.id.slice(0, 6)}
                  {r.room ? ' · ' + r.room : ''}
                </>
              ),
            },
            {
              title: '控制者',
              render: (_, r) => (
                <Tag color={driverColor(r.driverMode, r.driver)}>
                  {r.kind}
                  {r.kind === '系统居民'
                    ? ' · ' + (r.driverMode === 'model' ? 'DeepSeek' : r.driver)
                    : ''}
                  {r.connected ? ' · 已连接' : ''}
                  {r.driverReason ? ' · ' + r.driverReason : ''}
                </Tag>
              ),
            },
            { title: '位置', dataIndex: 'position' },
            { title: '活动', dataIndex: 'intent' },
            { title: '最近经历', render: (_, r) => new Date(r.last * 1000).toLocaleTimeString() },
            { title: '连续失败', dataIndex: 'failures' },
            {
              title: '托管',
              render: (_, r) => (
                <Button
                  disabled={options.stopped || busy}
                  onClick={() =>
                    update({
                      ...options,
                      paused: options.paused.includes(r.id)
                        ? options.paused.filter((k) => k !== r.id)
                        : [...options.paused, r.id],
                    })
                  }
                >
                  {r.paused ? '恢复' : '暂停'}
                </Button>
              ),
            },
          ]}
        />
        {options.paused
          .filter((k) => !data.roster.some((r) => r.id === k))
          .map((k) => (
            <Button
              key={k}
              onClick={() =>
                update({ ...options, paused: options.paused.filter((id) => id !== k) })
              }
            >
              恢复离线角色 {k.slice(0, 8)}
            </Button>
          ))}
      </article>
    </>
  )
}
