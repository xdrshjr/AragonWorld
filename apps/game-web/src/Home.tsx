import { useState } from 'react'
import type { Town, Command, Placement } from '../../../packages/protocol'
import { identity } from './Social'
import './home.css'

const names: Record<string, string> = {
  sofa: '珊瑚沙发',
  bed: '海盐床',
  table: '茶几',
  shelf: '书架',
  plant: '绿植',
  lamp: '落地灯',
  pouf: '圆凳',
  desk: '书桌',
}
const palette: Record<string, string> = {
  sofa: '#de6946',
  bed: '#408b94',
  table: '#c4884a',
  shelf: '#965940',
  plant: '#599448',
  lamp: '#e3942e',
  pouf: '#faba47',
  desk: '#986c4f',
}
type Props = { town: Town; send: (cmd: Command) => void; close: () => void }

function Decor({ town, send }: Props) {
  const home = town.self.home!
  const layout = home.layout!,
    sizes = home.sizes!
  const [item, choose] = useState('sofa')
  const [pending, update] = useState<{ revision: number; point: Placement } | null>(null)
  const draft = pending?.revision === home.revision ? pending.point : null
  const set = (point: Placement | null) => update(point && { revision: home.revision, point })
  const [x, z, turn] = draft ?? layout[item] ?? [0, 1, 0]
  const [w, d] = sizes[item]
  const rect = (id: string, [u, v, r]: Placement, active: boolean) => {
    const [a, b] = sizes[id]
    return (
      <g key={id} transform={'translate(' + u + ' ' + v + ') rotate(' + -r * 90 + ')'}>
        <rect
          x={-a / 2}
          y={-b / 2}
          width={a}
          height={b}
          rx=".12"
          fill={palette[id]}
          stroke={active ? '#0a3e43' : '#fff8da'}
          strokeWidth={active ? 0.1 : 0.042}
        />
        <path d="M-.15 0L0 .185L.15 0" stroke="white" strokeWidth=".065" fill="none" />
      </g>
    )
  }
  return (
    <div className="decor">
      <label>
        家具
        <select
          aria-label="选择家具"
          value={item}
          onChange={(e) => {
            choose(e.target.value)
            set(null)
          }}
        >
          {Object.keys(names).map((k) => (
            <option key={k} value={k}>
              {names[k]} {layout[k] ? '' : '· 已收纳'}
            </option>
          ))}
        </select>
      </label>
      <small>在平面图上点选新位置。箭头朝向正面，底部是入口。</small>
      <svg
        viewBox="-5 -4 10 8"
        aria-label="住宅平面图"
        onClick={(e) => {
          const svg = e.currentTarget
          const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(
            svg.getScreenCTM()!.inverse(),
          )
          set([
            Math.max(-5, Math.min(5, Math.round(pt.x * 2) / 2)),
            Math.max(-4, Math.min(4, Math.round(pt.y * 2) / 2)),
            turn,
          ])
        }}
      >
        <defs>
          <pattern id="tiles" width=".5" height=".5" patternUnits="userSpaceOnUse">
            <path d="M.5 0H0V.5" stroke="#c9b992" strokeWidth=".025" fill="none" />
          </pattern>
        </defs>
        <rect x="-5" y="-4" width="10" height="8" fill="url(#tiles)" />
        <rect x="-1.6" y="2.5" width="3.2" height="1.5" rx=".15" fill="#80b69d" />
        {Object.entries(layout)
          .filter(([k]) => k !== item)
          .map(([k, p]) => rect(k, p, false))}
        {rect(item, [x, z, turn], true)}
        {town.residents
          .filter((r) => !r.hidden)
          .map((r) => (
            <circle
              key={r.uid}
              cx={r.x}
              cy={r.z}
              r=".24"
              fill={r.uid === town.uid ? '#0b5148' : '#425b91'}
              stroke="white"
              strokeWidth=".05"
            />
          ))}
      </svg>
      <div className="homeRow">
        <small>
          {w} × {d} 米 · {turn * 90}°
        </small>
        <button onClick={() => set([x, z, (turn + 1) % 4])}>旋转</button>
        <button
          disabled={!layout[item]}
          onClick={() => {
            send({ type: 'home', action: 'stow', item, revision: home.revision })
          }}
        >
          收纳
        </button>
      </div>
      <button
        className="active wide"
        onClick={() => {
          send({ type: 'home', action: 'move', item, x, z, turn, revision: home.revision })
        }}
      >
        保存布置
      </button>
    </div>
  )
}

export function Home(props: Props) {
  const { town, send, close } = props
  const { residents, self: a } = town
  const h = a.home
  const [tab, select] = useState('布置')
  const me = residents.find((p) => p.uid === town.uid)!
  const person = (id: string) => residents.find((p) => p.character_id === id)
  const label = (id: string) => {
    const p = person(id)
    return (p?.name ?? '居民') + ' · ' + identity(p) + ' #' + id.slice(0, 6)
  }
  if (!me.character_id) return <p>登录后即可拥有住宅、邀请好友和使用悬浮板。</p>
  if (!h) return <p>当前世界尚未开放住宅，请在更新实时服务后重新入场。</p>
  const ready = a.control === 'manual' && !a.meeting
  const dist = Math.hypot(me.x - h.door[0], me.z - h.door[1])
  const guests = Object.keys(a.social?.contacts ?? {}).filter(
    (k) =>
      a.social!.contacts[k].status === 'friend' &&
      person(k) &&
      ['manual', 'autonomous'].includes(person(k)?.control ?? '') &&
      !person(k)?.indoor &&
      !h.sent.includes(k),
  )
  const exit = (
    <button className="wide" onClick={() => send({ type: 'home', action: 'exit' })}>
      回到街区
    </button>
  )
  const dismiss = (target: string, text: string) => (
    <button onClick={() => send({ type: 'home', action: 'dismiss', target })}>{text}</button>
  )
  return (
    <div className="homeBox">
      {h.owner ? (
        <>
          {h.owner === me.character_id ? (
            <>
              <div className="neighbours">
                <button className={tab === '布置' ? 'active' : ''} onClick={() => select('布置')}>
                  布置
                </button>
                <button className={tab === '访客' ? 'active' : ''} onClick={() => select('访客')}>
                  访客 · {h.visitors.length}
                </button>
                <button onClick={close}>看房间</button>
              </div>
              {tab === '布置' ? (
                <Decor {...props} />
              ) : (
                <>
                  <p>可邀请 3 位在线好友。屋主离开时，访客会一起返回街区。</p>
                  {h.visitors.map((k) => (
                    <div className="homeRow" key={k}>
                      {label(k)} {dismiss(k, '送客')}
                    </div>
                  ))}
                  {h.sent.map((k) => (
                    <div className="homeRow" key={k}>
                      {label(k)} {dismiss(k, '撤回')}
                    </div>
                  ))}
                  {guests.map((k) => (
                    <div className="homeRow" key={k}>
                      {label(k)}{' '}
                      <button
                        className="active"
                        onClick={() => send({ type: 'home', action: 'invite', target: k })}
                      >
                        邀请做客
                      </button>
                    </div>
                  ))}
                  {!guests.length && !h.visitors.length && !h.sent.length && (
                    <p>暂无可邀请的好友。到「社交」添加在线居民吧。</p>
                  )}
                </>
              )}
            </>
          ) : (
            <p>正在拜访 {label(h.owner)}。可以走动、挥手和聊天，家具由屋主布置。</p>
          )}
          {exit}
        </>
      ) : (
        <>
          {h.invited && (
            <div className="homeTicket">
              <strong>{label(h.invited)}</strong>
              <p>邀请你来家里做客。请在 90 秒内到达住宅入口并确认。</p>
              {dist <= 1.35 && (
                <button
                  className="active"
                  disabled={!ready || !!a.route.length}
                  onClick={() => send({ type: 'home', action: 'enter', target: h.invited! })}
                >
                  进屋做客
                </button>
              )}
              {dismiss(h.invited, '婉拒')}
            </div>
          )}
          <div className="homeTicket">
            <div className="homeRow">
              <strong>海湾公寓</strong>
              <span>{dist.toFixed(1)} 米</span>
            </div>
            <p>街区西侧，花店旁的住宅。每个角色都有自己的房间。</p>
            {dist > 1.35 ? (
              <button
                className="active wide"
                disabled={!ready || !!a.route.length}
                onClick={() => send({ type: 'home', action: 'go' })}
              >
                {a.route.length ? '正在赶路…' : '前往住宅入口'}
              </button>
            ) : (
              <button
                className="active wide"
                disabled={!ready || !!a.route.length}
                onClick={() => send({ type: 'home', action: 'enter' })}
              >
                进入我的家
              </button>
            )}
          </div>
          <div className="boardTicket">
            <strong>潮汐悬浮板</strong>
            <p>移动和自动导航都能提速。进入住宅会自动收起。</p>
            <button
              className="wide"
              disabled={!ready || (!me.riding && !!a.route.length)}
              onClick={() => send({ type: 'home', action: me.riding ? 'park' : 'ride' })}
            >
              {me.riding ? '收起悬浮板' : '使用悬浮板'}
            </button>
          </div>
        </>
      )}
      {a.notice && (
        <p className="homeNote" role="status">
          {a.notice}
        </p>
      )}
    </div>
  )
}
