import { useState } from 'react'
import type { Command, Town } from '../../../packages/protocol'
import { DriverBadge } from './Driver'

type Props = { town: Town; busy: boolean; send: (c: Command) => void }

export function Delegate({ town, busy, send }: Props) {
  const [goal, setGoal] = useState('')
  const me = town.residents.find((p) => p.uid === town.uid)!
  const a = town.self
  if (!me.character_id)
    return <p>登录后可委托 DeepSeek 控制你的角色。离开小镇后点击「登录 / 注册」。</p>
  if (!town.deepseek)
    return (
      <p>
        {(town.deepseekReason || '当前实时服务器尚未配置 DeepSeek') +
          '。仍可使用「咖啡馆之约」里的内置助手。'}
      </p>
    )
  const autoOff = Boolean(town.ai && !town.ai.auto)
  if (busy)
    return (
      <>
        <p>{a.intent || '已有任务，请先结束当前任务'}</p>
        {a.plan.map((text, i) => (
          <p key={i}>
            {i + 1}　{text}
          </p>
        ))}
        <button className="active" onClick={() => send({ type: 'takeover' })}>
          停止并接管
        </button>
      </>
    )
  return (
    <form
      className="aiForm"
      onSubmit={(e) => {
        e.preventDefault()
        const text = goal.replace(/\p{Cc}/gu, ' ').trim()
        if (text) send({ type: 'think', text })
      }}
    >
      {autoOff && (
        <p>服务器已配置 DeepSeek；手动单次委托可用（自动规划未开启）。</p>
      )}
      <label htmlFor="goal">
        想让角色做什么？<small>deepseek-flash</small>
      </label>
      <textarea
        id="goal"
        value={goal}
        maxLength={80}
        rows={3}
        onChange={(e) => setGoal(e.target.value)}
        placeholder="例如，去最近的信箱取明信片，然后挥手"
      />
      {[
        '先取明信片，再约小橘去咖啡馆',
        '找到米娅，聊聊咖啡，然后挥手',
        '看看哪家店开着，帮我挑一家逛逛',
      ].map((item) => (
        <button type="button" key={item} onClick={() => setGoal(item)}>
          {item}
        </button>
      ))}
      <p>
        将目标、位置、营业时间和居民话题偏好发给
        DeepSeek。允许行走、互动、赴约、挥手及附近发言。请勿输入私人信息。
      </p>
      <button type="submit" id="think" className="active" disabled={!goal.trim()}>
        委托一次 · 最多 4 步
      </button>
      <p>每次委托调用一次模型，使用服务器额度。可随时接管。</p>
    </form>
  )
}

export function Daybook({ town, busy, send, focus }: { focus: string } & Props) {
  const me = town.residents.find((p) => p.uid === town.uid)!
  const { shops, npcs, time } = town.life
  const [key, select] = useState(focus || 'Mia')
  const [line, setLine] = useState('')
  const npc = npcs.find((p) => p.id === key) ?? npcs[0]
  const memory = town.self.memory[npc.id]
  const distance = (p: { x: number; z: number }) => Math.hypot(me.x - p.x, me.z - p.z)
  const range = distance(npc)
  return (
    <>
      <div className="shopList">
        {shops.map((s) => (
          <button
            key={s.id}
            disabled={busy}
            onClick={() => send({ type: 'navigate', place: s.id })}
          >
            <strong>{s.name}</strong>
            <time>{s.hours}</time>
            <span className={s.open ? 'opened' : ''}>{s.open ? '营业中' : '已打烊'} ›</span>
          </button>
        ))}
      </div>
      <p>镇上时间 {time} · 点选店铺导航，打烊后仍可在咖啡馆门外见面。</p>
      <div className="neighbours">
        {npcs.map((n) => (
          <button
            key={n.id}
            data-npc={n.id}
            className={npc.id === n.id ? 'active' : ''}
            onClick={() => select(n.id)}
          >
            {n.name}
          </button>
        ))}
      </div>
      <p>
        <strong>
          {npc.name} · {npc.profession}
        </strong>
        <DriverBadge npc={npc} />
        <br />
        {'　'}
        {npc.where} · {npc.status}
        {'　'}
        {!npc.indoor && range.toFixed(1) + ' 米'}
      </p>
      {me.character_id && !busy && range <= 4 && !npc.paused && !npc.indoor && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (line.trim()) {
              send({ type: 'say', npc: npc.id, text: line.trim() })
              setLine('')
            }
          }}
        >
          <input
            value={line}
            onChange={(e) => setLine(e.target.value)}
            placeholder={'在附近对' + npc.name + '说…'}
            maxLength={80}
          />
          <button className="active" disabled={!line.trim()}>
            说话
          </button>
        </form>
      )}
      {memory && (
        <div className="remember">
          <strong>第 {memory.count} 次交谈</strong>
          <p>{memory.line}</p>
          <button
            disabled={busy}
            onClick={() => send({ type: 'navigate', place: memory.suggestion })}
          >
            去{town.places.find((p) => p.id === memory.suggestion)?.name} →
          </button>
        </div>
      )}
      {!busy &&
        !npc.paused &&
        !npc.indoor &&
        (range > 2.6 ? (
          <button
            id="go-npc"
            className="active"
            onClick={() => send({ type: 'navigate', npc: npc.id })}
          >
            去找{npc.name}
          </button>
        ) : (
          <div className="tripButtons">
            <button
              id="talk-coffee"
              className="active"
              onClick={() => send({ type: 'talk', npc: npc.id, choice: 'coffee' })}
            >
              聊咖啡
            </button>
            <button
              id="talk-mail"
              onClick={() => send({ type: 'talk', npc: npc.id, choice: 'mail' })}
            >
              聊旅行
            </button>
          </div>
        ))}
    </>
  )
}
