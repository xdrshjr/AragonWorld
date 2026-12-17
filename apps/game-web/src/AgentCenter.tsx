import { useEffect, useState } from 'react'
import { request, send, type Town } from '../../../packages/protocol'
import { DriverBadge } from './Driver'
import './agency.css'

const caps = {
  explore: '自由探索',
  chat: '附近交流',
  meet: '约见',
  ride: '悬浮板',
  friends: '申请及接受好友',
  dm: '发送私信',
  work: '接单赚钱',
  buy: '购物与使用物品',
  trade: '好友买卖',
  visit: '邀请与做客',
}
type Policy = Record<keyof typeof caps, boolean> & {
  enabled: boolean
  persona: string
  wish: string
  daily: number
  reserve: number
}
type Report = {
  policy: Policy
  spent: number
  profile: {
    persona?: string
    wish?: string
    mood?: string
    reflection?: string
    habits?: Record<string, number>
  }
  state: { offline?: number }
}
type Memory = {
  id: string
  stamp: number
  text: string
  source: string
  pinned: boolean
  visibility: string
  peer: string
  kind?: string
}
type Bond = {
  peer: string
  name: string
  event: string
  change: number
  trust: number
  affinity: number
  count: number
  last: number
}
const time = (t: number) =>
  new Date(t * 1000).toLocaleString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
const pages = ['动态', '人设', '记忆', '关系', '授权']
const labels: Record<string, string> = {
  private: '仅自己',
  shared: '共同经历',
  personal: '信任的好友',
  public: '可公开',
}
function Entry({ row, base, refresh }: { row: Memory; base: string; refresh: () => void }) {
  const [v, set] = useState(row),
    [error, warn] = useState('')
  async function change(remove = false) {
    if (remove && !window.confirm('永久删除这段记忆和对应的生活报告记录？')) return
    try {
      await send(
        base + 'memories/' + row.id,
        remove ? {} : { text: v.text, visibility: v.visibility, pinned: v.pinned },
        remove ? 'DELETE' : 'PUT',
      )
      refresh()
    } catch (e) {
      warn(String(e))
    }
  }
  return (
    <details className="agentEntry">
      <summary>
        <small>
          {time(row.stamp)} · {labels[row.visibility]}
        </small>
        {row.pinned ? '★ ' : ''}
        {row.text.slice(0, 34)}
        {row.text.length > 34 ? '…' : ''}
      </summary>
      <p>
        {row.source} {row.peer && ' · ' + row.peer.slice(0, 8)}
      </p>
      <textarea
        aria-label="记忆内容"
        rows={3}
        maxLength={300}
        value={v.text}
        onChange={(e) => set({ ...v, text: e.target.value })}
      />
      <label>
        披露
        <select value={v.visibility} onChange={(e) => set({ ...v, visibility: e.target.value })}>
          {Object.entries(labels).map(([k, t]) => (
            <option key={k} value={k}>
              {t}
            </option>
          ))}
        </select>
      </label>
      <label>
        置顶
        <input
          type="checkbox"
          checked={v.pinned}
          onChange={(e) => set({ ...v, pinned: e.target.checked })}
        />
      </label>
      <button className="active" onClick={() => change()}>
        保存记忆
      </button>
      <button onClick={() => change(true)}>删除</button>
      {error}
    </details>
  )
}
export function AgentCenter({ town, id }: { town: Town; id: string }) {
  const base = 'characters/' + id + '/'
  const [tab, select] = useState(0),
    [info, show] = useState<Report>(),
    [policy, set] = useState<Policy>(),
    [rows, list] = useState<Memory[]>([]),
    [bonds, relate] = useState<Bond[]>([]),
    [message, notice] = useState(''),
    [term, search] = useState(''),
    [page, turn] = useState(0),
    [version, reset] = useState(0),
    [saving, wait] = useState(false)
  const agent = town.self.agency!
  const refresh = () => reset((v) => v + 1)
  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }
    const error = (e: Error) => {
      if (!controller.signal.aborted) notice(e.message)
    }
    const fetchAll = () => {
      request<Report>(base + 'agent', options)
        .then((data) => {
          show(data)
          set((old) => old ?? data.policy)
        })
        .catch(error)
      if (tab === 0 || tab === 2)
        request<Memory[]>(
          base +
            (tab === 0 ? 'life-report' : 'memories') +
            '?offset=' +
            page * 40 +
            '&q=' +
            encodeURIComponent(term),
          options,
        )
          .then(list)
          .catch(error)
      if (tab === 3)
        request<Bond[]>(base + 'relationships', options)
          .then(relate)
          .catch(error)
    }
    fetchAll()
    const timer = tab === 0 || tab === 3 ? setInterval(fetchAll, 5000) : undefined
    return () => {
      clearInterval(timer)
      controller.abort()
    }
  }, [base, tab, page, term, version])
  async function save(next: Policy) {
    wait(true)
    try {
      const result = await send<Report>(base + 'agent', next, 'PUT')
      set(result.policy)
      show(result)
      notice('已保存，世界将在下一次调度时应用设置。')
    } catch (e) {
      notice((e as Error).message)
    } finally {
      wait(false)
    }
  }
  if (!info || !policy) return <p>{message || '正在读取生活记录…'}</p>
  const profile = info.profile
  return (
    <section className="agentCenter">
      <div className="agentTabs">
        {pages.map((v, i) => (
          <button
            key={v}
            className={tab === i ? 'active' : ''}
            onClick={() => {
              select(i)
              turn(0)
              search('')
              list([])
              notice('')
            }}
          >
            {v}
          </button>
        ))}
      </div>
      {message && <p role="status">{message}</p>}
      {tab === 0 && (
        <>
          <div className="agentNow">
            <small>
              {agent.thinking
                ? '正在思考'
                : town.self.control === 'autonomous'
                  ? '自主生活'
                  : '当前状态'}{' '}
              · {profile.mood || '好奇'}
            </small>
            <strong>{agent.goal.goal || town.self.intent || '享受当下'}</strong>
            <p>{agent.goal.reason || town.self.intent || profile.wish}</p>
            <small>
              今日自动消费 {info.spent} / {info.policy.daily} 贝币
            </small>
            {town.self.ai && (
              <p className="agentDriver">
                <DriverBadge
                  npc={{
                    id: 'self',
                    driver: town.self.ai.label,
                    driverMode: town.self.ai.mode,
                    driverReason: town.self.ai.reason,
                  }}
                />
                {town.self.ai.reason && (
                  <small>当前由本地规则驱动：{town.self.ai.reason}</small>
                )}
              </p>
            )}
          </div>
          <button
            className="wide active"
            id="toggle-agency"
            disabled={saving}
            onClick={() => save({ ...policy, enabled: !policy.enabled })}
          >
            {policy.enabled ? '关闭全天托管' : '开启全天托管'}
          </button>
          <p>离开即交还，掉线等 60 秒。按移动键可随时接管。在「授权」设置消费和社交权限。</p>
          <small>
            自动模型启用时，人设、目标和相关记忆会用于 DeepSeek 规划。请勿填写敏感信息。
          </small>
          <h4>生活报告</h4>
          {info.state.offline ? <small>上次离开 · {time(info.state.offline)}</small> : null}
          {rows.map((v) => (
            <div className="agentEntry" key={v.id}>
              <small>
                {time(v.stamp)} · {v.kind}
                {info.state.offline && v.stamp >= info.state.offline ? ' · 离开后' : ''}
              </small>
              {v.text}
            </div>
          ))}
          {!rows.length && <p>小镇里发生的故事会记录在这里。</p>}
        </>
      )}
      {tab === 1 && (
        <>
          <p>写下出发时的想法，留空则由角色自行发展。</p>
          <label htmlFor="persona">初始人设</label>
          <textarea
            id="persona"
            rows={4}
            value={policy.persona}
            placeholder={profile.persona || '由角色自行选择'}
            maxLength={400}
            onChange={(e) => set({ ...policy, persona: e.target.value })}
          />
          <label htmlFor="wish">愿望</label>
          <textarea
            id="wish"
            rows={3}
            maxLength={240}
            value={policy.wish}
            placeholder={profile.wish}
            onChange={(e) => set({ ...policy, wish: e.target.value })}
          />
          <p>{profile.reflection}</p>
          {Object.entries(profile.habits ?? {}).map(([k, n]) => (
            <small key={k}>
              {[...town.places, ...town.life.shops].find((v) => v.id === k)?.name || k} · 到访 {n}{' '}
              次
            </small>
          ))}
        </>
      )}
      {tab === 2 && (
        <>
          <input
            type="search"
            placeholder="搜索人物、地点或经历"
            value={term}
            onChange={(e) => {
              search(e.target.value)
              turn(0)
            }}
          />
          <p>点开摘要查看细节或调整披露范围。仅自己的内容不会提供给对话生成。</p>
          {rows.map((v) => (
            <Entry key={v.id + version} row={v} base={base} refresh={refresh} />
          ))}
          {!rows.length && <p>暂无相关记忆</p>}
        </>
      )}
      {(tab === 0 || tab === 2) && (
        <div className="tripButtons">
          <button disabled={!page} onClick={() => turn(page - 1)}>
            上一页
          </button>
          <button disabled={rows.length < 40} onClick={() => turn(page + 1)}>
            下一页
          </button>
        </div>
      )}
      {tab === 3 && (
        <>
          <p>这是角色对他人的感受，双方可能不同。</p>
          {bonds
            .sort((a, b) => b.last - a.last)
            .map((v) => (
              <article className="agentEntry" key={v.peer}>
                <strong>
                  {v.name} · 相处 {v.count} 次
                </strong>
                <small>
                  信任 {v.trust}　好感 {v.affinity}　{v.change > 0 ? '+' : ''}
                  {v.change}
                </small>
                <progress value={v.trust} max={100} />
                <p>
                  {v.event} · {time(v.last)}
                </p>
              </article>
            ))}
          {!bonds.length && <p>与居民交谈后，来看看相处记录。</p>}
        </>
      )}
      {tab === 4 && (
        <>
          <p>可自行决定对象、价格和时机。开启好友买卖会允许售出背包物品。</p>
          {(Object.keys(caps) as (keyof typeof caps)[]).map((k) => (
            <label key={k}>
              {caps[k]}
              <input
                type="checkbox"
                checked={policy[k]}
                onChange={(e) => set({ ...policy, [k]: e.target.checked })}
              />
            </label>
          ))}
          {(['daily', 'reserve'] as const).map((k) => (
            <label key={k}>
              {k === 'daily' ? '每日消费额度' : '保留余额'}
              <input
                type="number"
                min={0}
                max={1000000}
                value={policy[k]}
                onChange={(e) => set({ ...policy, [k]: Number(e.target.value) })}
              />
            </label>
          ))}
          <small>单位为贝币。消费额度在北京时间零点重置，设为 0 禁止自动支出。</small>
        </>
      )}
      {(tab === 1 || tab === 4) && (
        <button className="wide active" disabled={saving} onClick={() => save(policy)}>
          保存设置
        </button>
      )}
    </section>
  )
}
