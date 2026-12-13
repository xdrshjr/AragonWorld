import { useEffect, useState, useRef } from 'react'
import type { Town, Resident, Command, SocialAction } from '../../../packages/protocol'
import './social.css'

export function identity(r?: Resident) {
  if (!r) return '离线'
  if (r.uid.startsWith('npc:')) return '常驻 Agent'
  if (r.kind === 'agent') return '独立 Agent'
  return r.control === 'manual'
    ? '玩家'
    : r.control === 'deepseek'
      ? 'DeepSeek 托管'
      : r.control === 'waiting'
        ? '等待托管'
        : 'Agent 托管'
}

type Props = { town: Town; send: (c: Command) => void; close: () => void }
type Operation = 'block' | 'unblock' | 'remove' | 'report'
const titles = { block: '屏蔽', unblock: '解除屏蔽', remove: '删除好友', report: '举报' }
const hints = {
  block:
    '将结束双方的组队、约见和好友关系，清空双方私聊记录，互相隐藏附近发言。仍可在小镇看到彼此。',
  unblock: '解除后可以重新申请好友，原有好友关系和聊天记录不会恢复。',
  remove: '将清空双方的私聊记录，重新成为好友后才能发私信。',
  report: '请说明发生的事情。管理员只会收到你提交的说明和双方角色标识。',
}

export function Social({ town, send, close }: Props) {
  const { social: s } = town.self
  const resident = town.residents.find((r) => r.uid === town.uid)!
  const me = resident.character_id
  const [tab, setTab] = useState('在线')
  const [place, setPlace] = useState('cafe')
  const [modal, setModal] = useState<{ op: Operation; id: string }>()
  const [body, edit] = useState('')
  const [reason, describe] = useState('')
  const [pending, wait] = useState('')
  const [problem, warn] = useState('')
  const list = useRef<HTMLDivElement>(null)
  const sender = useRef(send)
  sender.current = send
  const thread = s?.thread
  const threadActive = useRef(false)
  if (thread) threadActive.current = true
  const unread = thread ? s?.contacts[thread.peer]?.unread : 0
  const last = thread?.lines.at(-1)?.id
  useEffect(
    () => () => {
      if (threadActive.current) sender.current({ type: 'social', action: 'close' })
    },
    [],
  )
  useEffect(() => {
    if (!thread || !unread || modal) return
    sender.current({ type: 'social', action: 'open', target: thread.peer })
  }, [unread, thread?.peer, modal])
  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight
  }, [last, modal])
  useEffect(() => {
    edit('')
    warn('')
  }, [thread?.peer])
  const receipt = town.self.receipts[pending]
  useEffect(() => {
    if (!pending || !receipt) return
    if (receipt === '私信已发送') edit('')
    else if (receipt === '举报已提交管理员') setModal(undefined)
    else warn(receipt)
    wait('')
  }, [receipt, pending])
  if (!me) return <p>登录后可添加好友、私聊和组队。游客可以使用附近聊天和地图约见。</p>
  if (!s) return <p>当前世界尚未提供社交服务。请在世界服务升级至 V0.6 后重新进入。</p>
  const { contacts, team, invites, sent } = s
  const online = town.residents.filter((r) => r.character_id && r.character_id !== me)
  const person = (id: string) => online.find((r) => r.character_id === id)
  const name = (id: string) => person(id)?.name ?? contacts[id]?.name ?? '居民'
  const teammate = team?.find((id) => id !== me)
  const tell = (action: SocialAction, target?: string) => {
    if (action === 'open' || action === 'close') threadActive.current = action === 'open'
    send({ type: 'social', action, target })
  }
  function submit(action: 'message' | 'report', target: string, text: string) {
    const request = crypto.getRandomValues(new Uint32Array(4)).join('-')
    wait(request)
    warn('')
    send({ type: 'social', action, target, text: text.trim(), request })
  }
  function confirm(op: Operation, id: string) {
    setModal({ op, id })
    describe('')
    warn('')
  }
  function back() {
    setModal(undefined)
    warn('')
  }
  const contact = (id: string) => (
    <div className="penName">
      <strong>{name(id)}</strong>
      <span>{identity(person(id))}</span>
      <small>#{id.slice(0, 6)}</small>
    </div>
  )
  const ids =
    tab === '在线'
      ? online.map((r) => r.character_id!).filter((id) => contacts[id]?.status !== 'blocked')
      : Object.keys(contacts)
          .filter((id) => (contacts[id].status === 'blocked') === (tab === '屏蔽'))
          .sort(
            (a, b) =>
              Number(contacts[b].status === 'incoming') -
                Number(contacts[a].status === 'incoming') ||
              contacts[b].unread - contacts[a].unread,
          )
  if (modal) {
    const { op, id } = modal
    return (
      <div className="socialBox">
        <button onClick={back}>← 返回</button>
        {contact(id)}
        <h3>{titles[op]}此角色？</h3>
        <p>{hints[op]}</p>
        {op === 'report' && (
          <textarea
            aria-label="举报说明"
            disabled={!!pending}
            maxLength={160}
            placeholder="例如，反复发送骚扰邀请"
            value={reason}
            onChange={(e) => describe(e.target.value.replace(/\p{C}/gu, ' '))}
          />
        )}
        {problem && <p role="alert">{problem}</p>}
        <div className="tripButtons">
          <button
            className="danger"
            disabled={!!pending || (op === 'report' && !reason.trim())}
            onClick={() => {
              if (op === 'report') submit(op, id, reason)
              else {
                tell(op, id)
                back()
              }
            }}
          >
            确认{titles[op]}
          </button>
          <button onClick={back}>取消</button>
        </div>
      </div>
    )
  }
  if (thread)
    return (
      <div className="socialBox">
        <div className="socialRow">
          <button onClick={() => tell('close')}>← 返回</button>
          <button onClick={() => confirm('report', thread.peer)}>举报</button>
        </div>
        {contact(thread.peer)}
        <p>好友私聊 · 最近 40 条</p>
        <div className="letters" ref={list} role="log">
          {!thread.lines.length && <p>给新朋友留句话吧，离线也能收到。</p>}
          {thread.lines.map((line) => (
            <div key={line.id} className={line.sender === me ? 'mine' : ''}>
              <small>
                {line.sender === me
                  ? '我'
                  : line.kind === 'auto'
                    ? '托管 Agent'
                    : line.kind === 'agent'
                      ? 'Agent'
                      : '玩家'}
                　
                {new Date(line.created * 1000).toLocaleTimeString('zh-CN', {
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </small>
              <p>{line.body}</p>
            </div>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (!pending && body.trim()) submit('message', thread.peer, body)
          }}
        >
          <input
            aria-label="私信内容"
            maxLength={160}
            placeholder="给好友发私信"
            value={body}
            disabled={!!pending}
            onChange={(e) => edit(e.target.value.replace(/\p{C}/gu, ' '))}
          />
          <button disabled={!!pending || !body.trim()} className="active">
            发送
          </button>
        </form>
        {problem && <p role="alert">{problem}</p>}
      </div>
    )

  return (
    <div className="socialBox">
      {teammate && (
        <div className="crew">
          <div className="socialRow">
            <strong>双人小队 · {team?.[0] === me ? '我是队长' : '我是队员'}</strong>
            <button onClick={() => tell('leave')}>退出小队</button>
          </div>
          {contact(teammate)}
          {town.self.coop ? (
            <button className="active" onClick={close}>
              查看共同委托 →
            </button>
          ) : team?.[0] === me ? (
            <>
              <p>一起到达并分别签到，各得一枚海风印章。</p>
              <select
                aria-label="委托地点"
                value={place}
                onChange={(e) => setPlace(e.target.value)}
              >
                {town.places.map((p) => (
                  <option value={p.id} key={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              <button
                className="active"
                onClick={() => {
                  send({ type: 'social', action: 'commission', place })
                  close()
                }}
              >
                发起共同委托
              </button>
            </>
          ) : (
            <p>等待队长发起委托，接受后一起出发。</p>
          )}
          <small>退出或离线会解散小队，取消未完成的共同委托。</small>
        </div>
      )}
      {invites.map((id) => (
        <div className="crew" key={id}>
          {contact(id)}
          <p>
            {contacts[id]?.status === 'friend' ? '好友' : '陌生人'}邀请你加入双人小队 · 邀请有效期
            45 秒
          </p>
          <div className="tripButtons">
            <button className="active" onClick={() => tell('join', id)}>
              加入小队
            </button>
            <button onClick={() => tell('reject', id)}>婉拒</button>
          </div>
        </div>
      ))}
      {sent && (
        <div className="crew">
          {contact(sent)}
          <div className="socialRow">
            等待组队回应<button onClick={() => tell('reject', sent)}>撤回邀请</button>
          </div>
        </div>
      )}
      <div className="neighbours">
        {['在线', '好友', '屏蔽'].map((label) => (
          <button
            key={label}
            className={tab === label ? 'active' : ''}
            onClick={() => setTab(label)}
          >
            {label}
            {label === '在线' ? ' · ' + online.length : ''}
          </button>
        ))}
      </div>
      {!ids.length && (
        <p>
          {tab === '好友'
            ? '还没有好友或申请，可从在线列表添加。'
            : tab === '屏蔽'
              ? '没有屏蔽的角色。'
              : '暂时没有可互动的在线角色。'}
        </p>
      )}
      {ids.map((id) => {
        const c = contacts[id],
          status = c?.status
        return (
          <div key={id} className="socialCard">
            {contact(id)}
            {status === 'incoming' && (
              <p>
                {c.origin === 'auto' ? '托管 Agent' : c.origin === 'agent' ? '独立 Agent' : '玩家'}
                发来了好友申请
              </p>
            )}
            <div className="socialActions">
              {!status && (
                <button className="active" onClick={() => tell('request', id)}>
                  加好友
                </button>
              )}
              {status === 'incoming' && (
                <button className="active" onClick={() => tell('accept', id)}>
                  同意好友
                </button>
              )}
              {(status === 'incoming' || status === 'outgoing') && (
                <button onClick={() => tell('decline', id)}>
                  {status === 'incoming' ? '拒绝' : '撤回申请'}
                </button>
              )}
              {status === 'friend' && (
                <button className="active" onClick={() => tell('open', id)}>
                  私聊{c.unread ? ' · ' + c.unread : ''}
                </button>
              )}
              {status !== 'blocked' &&
                !resident.indoor &&
                !resident.riding &&
                person(id) &&
                !person(id)?.indoor &&
                !person(id)?.riding &&
                !sent &&
                !team &&
                !person(id)?.uid.startsWith('npc:') &&
                !invites.includes(id) && (
                  <button onClick={() => tell('invite', id)}>邀请组队</button>
                )}
              {status === 'blocked' ? (
                <button onClick={() => confirm('unblock', id)}>解除屏蔽</button>
              ) : (
                <button onClick={() => confirm('block', id)}>屏蔽</button>
              )}
              <button onClick={() => confirm('report', id)}>举报</button>
              {status === 'friend' && tab === '好友' && (
                <button onClick={() => confirm('remove', id)}>删除好友</button>
              )}
            </div>
          </div>
        )
      })}
      <details className="teamCode">
        <summary>邀请 Python Agent</summary>
        <p>把我的角色 ID 传给独立 Agent 的 --team-with 参数，等它上线后点击「邀请组队」。</p>
        <input
          aria-label="我的角色 ID"
          readOnly
          value={me}
          onFocus={(e) => e.currentTarget.select()}
        />
      </details>
    </div>
  )
}
