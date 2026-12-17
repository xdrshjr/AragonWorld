import { useState, useEffect, useRef } from 'react'
import type { Town, Command, Place } from '../../../packages/protocol'
import { soundscape } from './sound'
import './adventure.css'
import { Daybook, Delegate } from './Daily'
import { DriverBadge } from './Driver'
import { Social, identity } from './Social'
import { Market, Shell } from './Market'
import { AgentCenter } from './AgentCenter'
import { Home } from './Home'

const actions = { cafe: '领取拿铁', bench: '歇一会儿', mailbox: '查看信箱' }
type Send = (command: Command) => void

function StreetMap({
  town,
  select,
  selected,
}: {
  town: Town
  select: (id: string) => void
  selected: string
}) {
  const me = town.residents.find((r) => r.uid === town.uid)!
  return (
    <svg className="street" viewBox="-30 -25 60 50" aria-label="海风镇地图">
      <rect x="-30" y="-25" width="60" height="50" rx="3" fill="#b7dfc0" />
      <path
        d="M-30 0 H30 M-30 20 H30 M-25 0V20 M25 0V20"
        fill="none"
        stroke="#fff8e5"
        strokeWidth="6"
      />
      {[-20, -10, 0, 10, 20].map((x, i) => (
        <g key={x}>
          <rect
            x={x - 4.2}
            y="-15"
            width="8.4"
            height="7"
            rx="1"
            fill={i === 2 ? '#bc5c35' : '#578a78'}
          />
          <text x={x} y="-10.6" textAnchor="middle" fontSize="2.25" fill="white">
            {['民宅', '花店', '咖啡馆', '邮局', '集市'][i]}
          </text>
        </g>
      ))}
      {[-5, 15].map((x) => (
        <path
          key={x}
          d={'M' + x + ' -3v6 m0 14v6'}
          stroke="#a9bfb3"
          strokeWidth="2.6"
          strokeDasharray=".5 .45"
        />
      ))}
      <text x="0" y="13" fill="#487768" fontSize="2.5" textAnchor="middle">
        海风广场
      </text>
      {town.places.map((p) => (
        <g key={p.id} onClick={() => select(p.id)} style={{ cursor: 'pointer' }}>
          <circle cx={p.x} cy={p.z} r="2.1" fill={p.id === selected ? '#ee843e' : '#fffdf2'} />
          <text
            x={p.x}
            y={p.z + 0.8}
            fontSize="2.35"
            fill={p.id === selected ? 'white' : '#38695a'}
            textAnchor="middle"
          >
            {p.kind === 'cafe' ? '约' : p.kind === 'bench' ? '椅' : '信'}
          </text>
        </g>
      ))}
      <polyline
        points={[[me.x, me.z], ...town.self.route].map((p) => p.join(',')).join(' ')}
        fill="none"
        stroke="#0a625d"
        strokeWidth=".6"
        strokeDasharray="1 .45"
      />
      {town.life.npcs.map((p) => (
        <circle
          key={p.id}
          cx={p.x}
          cy={p.z}
          r=".68"
          fill="#7257a5"
          stroke="white"
          strokeWidth=".22"
          pointerEvents="none"
        />
      ))}
      {town.residents
        .filter((r) => !r.hidden)
        .map((r) => (
          <circle
            key={r.uid}
            cx={r.x}
            cy={r.z}
            r="1"
            stroke="white"
            strokeWidth=".35"
            fill={r.uid === town.uid ? '#035f65' : '#b56591'}
            pointerEvents="none"
          />
        ))}
    </svg>
  )
}

export function Adventure({ town, send }: { town: Town; send: Send }) {
  const { self: a, uid, residents, places } = town
  const me = residents.find((r) => r.uid === uid)!
  const indoor = me.indoor
  const remembered = () => {
    try {
      return localStorage.getItem('bay.guide.v1') === '1'
    } catch {
      return true
    }
  }
  const [guideDone, setGuideDone] = useState(remembered)
  const [panel, setPanel] = useState(guideDone ? '' : 'guide'),
    [place, select] = useState('cafe'),
    [partner, choose] = useState('')
  const [chat, setChat] = useState(''),
    [audio, setAudio] = useState<ReturnType<typeof soundscape>>()
  const [notice, show] = useState('')
  const [focus, selectNpc] = useState('')
  const firstRender = useRef(true)
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false
      return
    }
    setPanel((p) => (p === 'agency' ? p : ''))
  }, [indoor])
  function finishGuide() {
    setGuideDone(true)
    try {
      localStorage.setItem('bay.guide.v1', '1')
    } catch {}
    setPanel('')
  }
  const { time, npcs, shops } = town.life
  const hour = Number(time.slice(0, 2))
  useEffect(() => () => audio?.close(), [audio])
  useEffect(() => {
    audio?.update(me, a.sequence, a.notice)
  }, [audio, me, a.sequence, a.notice])
  useEffect(() => {
    show(a.notice)
    const timeout = setTimeout(() => show(''), 4200)
    return () => clearTimeout(timeout)
  }, [a.sequence])
  const dist = (p: Place) => Math.hypot(me.x - p.x, me.z - p.z)
  const near = !indoor && !me.riding ? places.find((p) => dist(p) <= 1.45) : undefined
  const selected = places.find((p) => p.id === place)!
  const contact = residents.find((p) => p.uid === a.invitation && p.uid !== uid)
  const assigned = a.control !== 'manual'
  const alerts =
    (a.social?.invites.length ?? 0) +
    Object.values(a.social?.contacts ?? {}).reduce(
      (n, c) => n + c.unread + Number(c.status === 'incoming'),
      0,
    )
  const busy = !!a.route.length || a.meeting || assigned
  const partners = residents.filter(
    (r) =>
      r.uid !== uid &&
      !r.hidden &&
      !r.riding &&
      ['manual', 'remote', 'autonomous'].includes(r.control) &&
      (!r.character_id || a.social?.contacts[r.character_id]?.status !== 'blocked'),
  )
  const unavailable = !!partner && !partners.some((r) => r.uid === partner)
  function dispatch(command: Command) {
    send(command)
    setPanel('')
  }
  function toggle(tab: string) {
    setPanel(panel === tab ? '' : tab)
  }
  const note = notice && notice !== a.intent
  const current = places.find((p) => p.id === a.place)
  const interaction = a.ready ? current : !a.meeting && !busy ? near : undefined
  const counter =
    !indoor && !me.riding && !busy && shops.find((p) => Math.hypot(me.x - p.x, me.z - p.z) <= 1.45)
  const neighbour =
    !busy &&
    !indoor &&
    !me.riding &&
    [...npcs]
      .sort((p, q) => Math.hypot(me.x - p.x, me.z - p.z) - Math.hypot(me.x - q.x, me.z - q.z))
      .find((p) => Math.hypot(me.x - p.x, me.z - p.z) < 2.55)
  const panelProps = { town, busy, send: dispatch }
  return (
    <>
      <section className="journey">
        {indoor ? (
          <div className="glass daybar">
            <strong className="roomTitle">
              海湾公寓 · {a.home?.owner === me.character_id ? '我的家' : '做客中'}
            </strong>
            <button id="exit-home" onClick={() => send({ type: 'home', action: 'exit' })}>
              回到街区
            </button>
          </div>
        ) : (
          <div className="glass daybar">
            <button
              id="daybook"
              aria-expanded={panel === 'day'}
              onClick={() => {
                selectNpc('')
                toggle('day')
              }}
            >
              <span>{hour >= 6 && hour < 18 ? '☀' : '☾'}</span>
              {time} 日程
            </button>
            <button
              id="market"
              aria-expanded={panel === 'market' || panel === 'shop'}
              onClick={() => (panel === 'shop' ? setPanel('') : toggle('market'))}
            >
              <Shell /> 背包 {a.economy?.coins ?? ''}
              {a.economy?.offer && <sup>!</sup>}
            </button>
            <button id="deepseek" onClick={() => toggle('ai')}>
              ✦　DeepSeek
            </button>
            <button id="guide" aria-label="新手指引" onClick={() => toggle('guide')}>
              ?{!guideDone && <sup>!</sup>}
            </button>
          </div>
        )}
        <div className="glass shortcuts">
          {!indoor && (
            <button
              id="outing"
              className={panel === 'map' ? 'active' : ''}
              onClick={() => toggle('map')}
            >
              {me.character_id ? '地图' : busy ? '路线地图' : '咖啡馆之约'}
            </button>
          )}
          {me.character_id && (
            <button
              id="housing"
              className={panel === 'home' ? 'active' : ''}
              onClick={() => toggle('home')}
            >
              {indoor && a.home?.owner === me.character_id ? '布置与访客' : '住宅'}
              {a.home?.invited && <sup>!</sup>}
            </button>
          )}
          <button onClick={() => toggle('journal')}>手记</button>
          <button
            id="social"
            className={panel === 'social' ? 'active' : ''}
            onClick={() => toggle('social')}
          >
            社交{alerts > 0 && <sup>{alerts > 9 ? '9+' : alerts}</sup>}
          </button>
          <button id="chat" onClick={() => toggle('chat')}>
            附近
          </button>
          <button
            aria-label="海风与音效"
            aria-pressed={!!audio}
            onClick={() => setAudio(audio ? undefined : soundscape())}
          >
            {audio ? '静音' : '音效'}
          </button>
        </div>
        {a.agency && me.character_id && (
          <div className="agentBar glass">
            <button
              id="agent-center"
              className={panel === 'agency' ? 'active' : ''}
              onClick={() => toggle('agency')}
            >
              ✦ Agent 中心
            </button>
            <span>
              {a.agency.paused
                ? '暂停中'
                : a.control === 'autonomous'
                  ? '观察中'
                  : a.agency.enabled
                    ? '亲自操作'
                    : '未托管'}
            </span>
            {a.control === 'autonomous' ? (
              <button id="take-control" onClick={() => send({ type: 'takeover' })}>
                立即接管
              </button>
            ) : a.agency.enabled && !a.agency.paused ? (
              <button id="give-control" onClick={() => send({ type: 'handoff' })}>
                交还 Agent
              </button>
            ) : null}
          </div>
        )}
        {panel && (
          <div className="glass trip">
            <div className="tripTitle">
              <strong>
                {
                  {
                    day: '今日营业与居民',
                    agency: 'Agent 中心',
                    ai: 'DeepSeek · 角色托管',
                    map: '海风镇 · 相约地点',
                    journal: '我的手记',
                    chat: '附近聊天 · 10 米内',
                    social: '海风镇 · 社交',
                    market: '工作与背包',
                    shop: '工作与背包',
                    home: indoor ? '海湾公寓' : '住宅与出行',
                    guide: '新手指引 · 三步上手',
                  }[panel]
                }
              </strong>
              <button aria-label="收起" onClick={() => setPanel('')}>
                ×
              </button>
            </div>
            {panel === 'agency' && me.character_id && (
              <AgentCenter key={me.character_id} town={town} id={me.character_id} />
            )}
            {panel === 'guide' && (
              <>
                <ol id="guide-steps" className="guideSteps">
                  <li>
                    <b>1 · 四处走走</b>
                    <p>WASD / 方向键移动，Shift 奔跑，空格挥手；点击地面可自动走过去。</p>
                    <button onClick={() => setPanel('map')}>打开地图与约见</button>
                  </li>
                  <li>
                    <b>2 · 帮居民干活</b>
                    <p>打开「背包」接一张配送单，送到邮局即可赚贝币。</p>
                    <button onClick={() => setPanel('market')}>打开背包与工作</button>
                  </li>
                  <li>
                    <b>3 · 认识大家</b>
                    <p>「社交」加好友、组队；「附近」可以和 10 米内的居民说话。</p>
                    <button onClick={() => setPanel('social')}>打开社交</button>
                  </li>
                </ol>
                <p>仍以游客身份游玩？注册并登录后可保存角色、背包与手记。</p>
                <button id="guide-done" className="active" onClick={finishGuide}>
                  我知道了
                </button>
              </>
            )}
            {panel === 'day' && <Daybook {...panelProps} focus={focus} />}
            {panel === 'home' && <Home town={town} send={send} close={() => setPanel('')} />}
            {(panel === 'market' || panel === 'shop') && (
              <Market town={town} send={send} busy={busy} shopOnly={panel === 'shop'} />
            )}
            {panel === 'social' && <Social town={town} send={send} close={() => setPanel('')} />}
            {panel === 'ai' && <Delegate {...panelProps} />}
            {panel === 'map' && (
              <>
                <StreetMap
                  town={town}
                  selected={busy && a.place ? a.place : place}
                  select={select}
                />
                <div className="driverRoster">
                  {town.life.npcs.map((n) => (
                    <span key={n.id}>
                      {n.name}
                      <DriverBadge npc={n} />
                    </span>
                  ))}
                </div>
                {busy ? (
                  <p>绿点是你，虚线是你的路线。{a.intent} </p>
                ) : (
                  <>
                    <label>
                      地点
                      <select
                        aria-label="约见地点"
                        value={place}
                        onChange={(e) => select(e.target.value)}
                      >
                        {places.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}　{dist(p).toFixed(1)} 米
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      伙伴
                      <select
                        aria-label="约见伙伴"
                        value={partner}
                        onChange={(e) => choose(e.target.value)}
                      >
                        <option value="">小橘 · 向导 Agent</option>
                        {partners.map((r) => (
                          <option key={r.uid} value={r.uid}>
                            {r.name} ·{' '}
                            {r.kind === 'agent' || r.control === 'remote' ? 'Agent' : '玩家'}
                          </option>
                        ))}
                        {unavailable && <option value={partner}>伙伴暂不可用</option>}
                      </select>
                    </label>
                    <p>
                      绿点是你。会合挥手后点击「
                      {selected.kind === 'cafe' && !shops.find((p) => p.id === 'cafe')?.open
                        ? '门廊会合'
                        : actions[selected.kind]}
                      」。快捷托管会自动赴约，不调用模型。
                    </p>
                    {me.riding && <p>请先收起悬浮板再赴约。</p>}
                    <div className="tripButtons">
                      <button
                        id="meet"
                        disabled={me.riding || unavailable}
                        className="active"
                        onClick={() =>
                          dispatch({ type: 'meet', place, partner: partner || undefined })
                        }
                      >
                        一起赴约
                      </button>
                      <button
                        id="delegate"
                        disabled={me.riding || unavailable}
                        onClick={() =>
                          dispatch({ type: 'delegate', place, partner: partner || undefined })
                        }
                      >
                        快捷托管
                      </button>
                    </div>
                    <button id="navigate" onClick={() => dispatch({ type: 'navigate', place })}>
                      只导航到{selected.name} →
                    </button>
                  </>
                )}
              </>
            )}
            {panel === 'journal' && (
              <>
                <div className="stamp-book">
                  <strong>海风印章</strong>
                  <span id="stamps">{a.stamps} 枚</span>
                  <div>
                    {a.last_award
                      ? '最近一次 · ' +
                        (places.find((p) => p.id === a.last_award?.place)?.name ?? '海风镇')
                      : '每次成功赴约可收集一枚'}
                  </div>
                </div>
                {me.character_id ? (
                  <p>保留此角色最近 24 条记录。</p>
                ) : (
                  <p>游客手记离开后清空，登录后可保存。</p>
                )}
                {me.character_id && !busy && !indoor && !me.riding && (
                  <details>
                    <summary>接入自己的 Python Agent</summary>
                    <p>
                      授权同账号下的「{me.name}
                      」连接，允许自动行走、约见、对话、挥手与互动。接管后授权失效。
                    </p>
                    <button id="allow" onClick={() => dispatch({ type: 'allow' })}>
                      授权此角色
                    </button>
                  </details>
                )}
                {[...a.history].reverse().map((event, i) => (
                  <p key={i}>
                    <time>
                      {new Date(event.at * 1000).toLocaleTimeString('zh-CN', {
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </time>
                    　{event.text}
                  </p>
                ))}
              </>
            )}
            {panel === 'chat' && (
              <>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    const line = chat.replace(/\p{Cc}/gu, ' ').trim()
                    if (line) {
                      send({ type: 'say', text: line })
                      setChat('')
                    }
                  }}
                >
                  <input
                    autoFocus
                    maxLength={80}
                    placeholder="和附近的人说句话"
                    value={chat}
                    onChange={(e) => setChat(e.target.value)}
                  />
                  <button className="active">发送</button>
                </form>
                {!busy && <button onClick={() => dispatch({ type: 'emote' })}>挥手问好</button>}
                {[...a.messages].reverse().map((m) => (
                  <p key={m.id}>
                    <strong>{m.name}</strong>　{m.text}
                  </p>
                ))}
              </>
            )}
          </div>
        )}
      </section>
      <div className="mission">
        {!panel && me.riding && (
          <button
            id="park"
            className="glass neighborPrompt"
            onClick={() => send({ type: 'home', action: 'park' })}
          >
            收起悬浮板
          </button>
        )}
        {a.control === 'autonomous' && !panel && (
          <div className="glass progress">
            <strong>{a.intent || a.agency?.goal.goal || '自在活动'}</strong>
          </div>
        )}
        {note && (
          <div className="toast" role="status">
            {notice}
          </div>
        )}
        {!panel && neighbour && !interaction && !counter && (
          <button
            className="glass neighborPrompt"
            onClick={() => {
              selectNpc(neighbour.id)
              setPanel('day')
            }}
          >
            与{neighbour.name}聊天
          </button>
        )}
        {!panel && counter && (
          <div className="glass progress">
            <strong>
              {counter.name} · {counter.open ? '营业中' : '已打烊'}
            </strong>
            {a.economy && (counter.open || counter.id === 'post') && (
              <button onClick={() => setPanel('shop')}>
                {counter.id === 'post' ? '自助柜' : '商店'}
              </button>
            )}
            {counter.open ? (
              <button
                id="counter"
                className="active"
                onClick={() => dispatch({ type: 'counter', place: counter.id })}
              >
                {counter.id === 'cafe' ? '领取拿铁' : '到店互动'}
              </button>
            ) : (
              <time>{counter.hours}</time>
            )}
          </div>
        )}
        {a.control !== 'autonomous' && (busy || (interaction && !counter)) && (
          <div className="glass progress">
            <div>
              <strong>
                {contact && !assigned
                  ? identity(contact) +
                    ' · ' +
                    contact.name +
                    (a.coop ? ' 邀你共同签到 · ' : ' 邀你去') +
                    current?.name
                  : assigned
                    ? (a.control === 'deepseek'
                        ? '✦ '
                        : a.control === 'helper'
                          ? '向导 · '
                          : 'Agent · ') + (a.intent || '托管中')
                    : a.intent || interaction?.name}
              </strong>
              {assigned && (
                <small>
                  {a.control === 'deepseek'
                    ? a.plan.join(' → ') || '正在向模型请求计划'
                    : a.control === 'helper'
                      ? '行走 · 问候 · 互动'
                      : '行走 · 约见 · 对话 · 挥手 · 互动'}
                </small>
              )}
            </div>
            {contact && !assigned && (
              <button
                className="active"
                onClick={() => dispatch({ type: 'meet', partner: contact.uid, place: current?.id })}
              >
                接受
              </button>
            )}
            {interaction && !assigned && !a.signed && (
              <button
                className="active"
                id="interact"
                onClick={() =>
                  dispatch({ type: 'interact', place: interaction.id, task: a.task ?? undefined })
                }
              >
                {a.coop
                  ? '共同签到'
                  : interaction.kind === 'cafe' && !shops.find((p) => p.id === 'cafe')?.open
                    ? '门廊会合'
                    : actions[interaction.kind]}
              </button>
            )}
            {busy && (
              <button
                id="cancel"
                onClick={() => dispatch({ type: assigned ? 'takeover' : 'cancel' })}
              >
                {assigned ? '立即接管' : contact ? '婉拒' : '取消'}
              </button>
            )}
          </div>
        )}
      </div>
    </>
  )
}
