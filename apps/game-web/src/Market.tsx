import { useState, useEffect } from 'react'
import type { Command, Town, Order } from '../../../packages/protocol'
import { identity } from './Social'
import './market.css'

export function Shell() {
  return (
    <svg viewBox="0 0 36 32" width="24" height="22" aria-hidden="true">
      <path
        d="M10 27 2 14Q0 8 6 8Q6 3 12 4Q18 -2 24 4Q30 3 30 8Q36 8 34 14L26 27Q18 32 10 27Z"
        fill="#ffe8a1"
        stroke="#a36223"
        strokeWidth="2"
      />
      <path
        d="M7 11 14 24M12 7 16 23M18 5V23M24 7 20 23M29 11 22 24"
        stroke="#db943b"
        fill="none"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  )
}

type Props = { town: Town; send: (cmd: Command) => void; busy: boolean; shopOnly?: boolean }
export function Market({ town, send, busy, shopOnly }: Props) {
  const me = town.residents.find((r) => r.uid === town.uid)!
  const wallet = town.self.economy
  const [tab, select] = useState(shopOnly ? '商店' : wallet?.offer ? '背包' : '工作')
  const [draft, setDraft] = useState<Order>()
  const [quantity, amount] = useState(1)
  const [peer, choose] = useState('')
  const [price, quote] = useState('3')
  const [pending, wait] = useState('')
  const [feedback, show] = useState('')
  const reply = wallet?.reply
  useEffect(() => {
    show('')
  }, [wallet?.offer?.id])
  useEffect(() => {
    if (!pending || reply?.request !== pending) return
    wait('')
    show(reply.text)
    if (reply.ok) setDraft(undefined)
  }, [reply, pending])
  if (!me.character_id)
    return <p>登录后即可工作、领工资、买东西和交易。离开小镇后点击「登录 / 注册」。</p>
  if (!wallet) return <p>当前世界还没有开放经济系统，请在实时服务升级到 V0.7 后重新进入。</p>
  const {
    coins,
    bag,
    history,
    stock,
    goods,
    jobs,
    job,
    offer,
    energy,
    completed,
    limit,
    capacity,
  } = wallet
  const used = Object.values(bag).reduce((a, b) => a + b, 0)
  const shop = (id: string) => town.life.shops.find((s) => s.id === id)!
  const distance = (p: { x: number; z: number }) => Math.hypot(me.x - p.x, me.z - p.z)
  const close = (id: string) => distance(shop(id)) <= 1.45
  const friends = town.residents.filter(
    (r) =>
      r.character_id &&
      town.self.social?.contacts[r.character_id]?.status === 'friend' &&
      distance(r) <= 4 &&
      ['manual', 'autonomous'].includes(r.control) &&
      !r.hidden,
  )
  const target = friends.find((r) => r.character_id === peer) ?? (!peer ? friends[0] : undefined)
  const spec = job ? jobs[job.key] : undefined
  const dest = spec ? (job?.picked ? spec.end : spec.start) : ''
  const locked = !!pending || town.self.control !== 'manual'
  const item = draft?.item ?? ''
  const good = goods[item]
  function submit(order: Order) {
    if (locked) return
    const request = crypto.getRandomValues(new Uint32Array(4)).join('-')
    wait(request)
    show('')
    send({ type: 'economy', ...order, request })
  }
  function open(order?: Order) {
    setDraft(order)
    amount(1)
    choose('')
    quote(String(goods[order?.item ?? '']?.price ?? 3))
    show('')
  }
  function go(id: string) {
    show('')
    send({ type: 'navigate', place: id })
  }
  const route = (id: string) => (
    <button className="active" disabled={busy} onClick={() => go(id)}>
      {town.self.route.length && town.self.place === id ? '前往中…' : '前往' + shop(id).name + ' ›'}
    </button>
  )
  const partner =
    offer &&
    town.residents.find(
      (r) => r.character_id === (me.character_id === offer.seller ? offer.buyer : offer.seller),
    )
  const buying = draft?.action === 'buy'
  return (
    <div className="marketBox">
      <div className="purse">
        <div>
          <Shell />
          <strong id="coins">{coins}</strong> 贝币
        </div>
        <div>
          <strong id="energy">{energy}</strong> / 12 活力
        </div>
        <span className="energyBar">
          {Array.from({ length: 12 }, (_, i) => (
            <i key={i} className={i < energy ? 'full' : ''} />
          ))}
        </span>
      </div>
      <div className="marketTabs">
        {['工作', '商店', '背包', '账本'].map((t) => (
          <button
            key={t}
            className={tab === t ? 'active' : ''}
            disabled={!!pending}
            onClick={() => {
              open()
              select(t)
            }}
          >
            {t}
          </button>
        ))}
      </div>
      {town.self.control !== 'manual' && <p>请先接管角色，再操作资产。</p>}
      {feedback && (
        <p className="marketNote" role="status">
          {feedback}
        </p>
      )}
      {offer && (
        <div className="offer">
          <strong>
            {partner?.name} · {identity(partner ?? undefined)}
          </strong>
          <p>
            {me.character_id === offer.seller ? '等待对方购买' : '对方向你出售'}「
            {goods[offer.item].name}」× 1，共 {offer.price} 贝币
          </p>
          <small>45 秒内有效。离线或相距超过 4 米会自动取消。</small>
          <div className="marketLine">
            {me.character_id === offer.buyer && (
              <button
                className="active"
                disabled={locked || coins < offer.price || used >= capacity}
                onClick={() => submit({ action: 'accept', ref: offer.id })}
              >
                支付 {offer.price} 贝币
              </button>
            )}
            <button disabled={locked} onClick={() => submit({ action: 'withdraw', ref: offer.id })}>
              {me.character_id === offer.seller ? '撤回报价' : '拒绝交易'}
            </button>
          </div>
        </div>
      )}
      {draft && good ? (
        <div className="listing">
          <strong>
            {good.name} · {buying ? '确认购买' : '向好友出售一件'}
          </strong>
          {buying ? (
            <>
              <p>
                {shop(good.shop).name} · 单价 {good.price} 贝币 · 剩 {stock[item]}
              </p>
              <div className="marketLine">
                <button
                  aria-label="减少数量"
                  disabled={quantity <= 1}
                  onClick={() => amount(quantity - 1)}
                >
                  −
                </button>
                <strong>{quantity} 件</strong>
                <button
                  aria-label="增加数量"
                  disabled={
                    quantity >=
                    Math.min(10, stock[item], capacity - used, Math.floor(coins / good.price))
                  }
                  onClick={() => amount(quantity + 1)}
                >
                  ＋
                </button>
                共 {quantity * good.price} 贝币
              </div>
              <button
                id="confirm-purchase"
                className="active"
                disabled={
                  locked ||
                  !close(good.shop) ||
                  coins < quantity * good.price ||
                  quantity > stock[item] ||
                  quantity + used > capacity ||
                  (!good.kiosk && !shop(good.shop).open)
                }
                onClick={() => submit({ ...draft, quantity })}
              >
                确认购买
              </button>
            </>
          ) : (
            <>
              <p>请选择 4 米内的在线好友。报价不锁定物品。</p>
              <label>
                买家
                <select value={target?.character_id ?? ''} onChange={(e) => choose(e.target.value)}>
                  {!target && <option value="">暂无可交易的好友</option>}
                  {friends.map((r) => (
                    <option key={r.uid} value={r.character_id!}>
                      {r.name} · {identity(r)} · #{r.character_id!.slice(0, 6)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                贝币
                <input
                  type="number"
                  min={1}
                  max={99}
                  value={price}
                  onChange={(e) => quote(e.target.value)}
                />
              </label>
              <button
                className="active"
                disabled={
                  locked ||
                  !target ||
                  !!offer ||
                  !Number.isInteger(+price) ||
                  +price < 1 ||
                  +price > 99
                }
                onClick={() => submit({ ...draft, target: target!.character_id!, price: +price })}
              >
                发送报价
              </button>
            </>
          )}
          <button disabled={!!pending} onClick={() => open()}>
            取消
          </button>
        </div>
      ) : draft?.action === 'cancel' ? (
        <div className="listing">
          <p>取消这份工作会退回包裹，本单没有工资。</p>
          <button disabled={locked} onClick={() => submit(draft)}>
            确认取消
          </button>
          <button onClick={() => open()}>继续工作</button>
        </div>
      ) : (
        <>
          {tab === '工作' && (
            <>
              <div className="marketLine">
                <strong>海风配送站</strong>
                <small>
                  今日完成 {completed} / {limit}
                </small>
              </div>
              {job && spec ? (
                <div className="listing">
                  <div className="marketLine">
                    <strong>{spec.title}</strong>
                    <b>+{spec.pay + (energy ? 2 : 0)} 贝币</b>
                  </div>
                  <p>
                    {job.picked ? '② 送达' : '① 取件'} · {shop(dest).name}门口　
                    {distance(shop(dest)).toFixed(1)} 米
                  </p>
                  {close(dest) ? (
                    <button
                      id="job-step"
                      className="active"
                      disabled={locked || busy}
                      onClick={() =>
                        submit({ action: job.picked ? 'deliver' : 'pickup', ref: job.id })
                      }
                    >
                      {job.picked ? '交付并领薪' : '领取包裹'}
                    </button>
                  ) : (
                    route(dest)
                  )}
                  <button disabled={locked} onClick={() => open({ action: 'cancel', ref: job.id })}>
                    取消工作
                  </button>
                </div>
              ) : (
                Object.entries(jobs).map(([key, j]) => (
                  <div key={key} className="listing">
                    <div className="marketLine">
                      <strong>{j.title}</strong>
                      <b>+{j.pay} 贝币</b>
                    </div>
                    <div className="marketLine">
                      <span>
                        {shop(j.start).name} → {shop(j.end).name}
                      </span>
                      <button
                        className="active"
                        id={'work-' + key}
                        disabled={locked || completed >= limit}
                        onClick={() => submit({ action: 'start', item: key })}
                      >
                        接单
                      </button>
                    </div>
                  </div>
                ))
              )}
              <small>全天可取送，工作进度自动保存。有活力时每单消耗 1 点，额外获得 2 贝币。</small>
            </>
          )}
          {tab === '商店' && (
            <>
              <small>全镇共享库存，每天 00:00 补货。邮局外的自助柜全天开放。</small>
              {Object.entries(goods).map(([id, g]) => {
                const s = shop(g.shop),
                  available = s.open || g.kiosk
                return (
                  <div key={id} className="listing" data-good={id}>
                    <div className="marketLine">
                      <strong>{g.name}</strong>
                      <b>{g.price} 贝币</b>
                    </div>
                    <small>
                      {g.kiosk ? '邮局自助柜' : s.name} · 库存 {stock[id]} · 活力 +{g.energy}
                    </small>
                    <div className="marketLine">
                      <span>{available ? distance(s).toFixed(1) + ' 米' : s.hours}</span>
                      {!available ? (
                        <span>已打烊</span>
                      ) : !stock[id] ? (
                        <span>已售罄</span>
                      ) : !close(s.id) ? (
                        route(s.id)
                      ) : (
                        <button
                          className="active"
                          disabled={locked || coins < g.price || used >= capacity}
                          onClick={() => open({ action: 'buy', item: id })}
                        >
                          {coins < g.price ? '余额不足' : used >= capacity ? '背包已满' : '购买'}
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </>
          )}
          {tab === '背包' && (
            <>
              <div className="marketLine">
                <strong>随身物品</strong>
                <small>
                  {used} / {capacity} 件
                </small>
              </div>
              {!used && <p>背包空空的。完成配送赚取贝币，再去商店挑点东西吧。</p>}
              {Object.entries(bag).map(([id, n]) => (
                <div key={id} className="listing">
                  <div className="marketLine">
                    <strong>
                      {goods[id].name} × {n}
                    </strong>
                    <small>活力 +{goods[id].energy}</small>
                  </div>
                  <div className="marketLine">
                    <button
                      className="active"
                      disabled={locked || goods[id].energy + energy > 12}
                      onClick={() => submit({ action: 'use', item: id })}
                    >
                      使用一件
                    </button>
                    <button
                      disabled={locked || !!offer}
                      onClick={() => open({ action: 'offer', item: id })}
                    >
                      卖给好友
                    </button>
                  </div>
                </div>
              ))}
              <small>每次配送消耗 1 点活力，额外获得 2 贝币。活力为零时仍可工作。</small>
            </>
          )}
          {tab === '账本' && (
            <>
              <small>最近 12 条记录 · 展开可查看完整订单号</small>
              {!history.length && <p>还没有收支记录。</p>}
              {history.map((h) => (
                <details key={h.id} className="listing">
                  <summary>
                    {h.ok ? '' : '未完成 · '}
                    {h.result}
                  </summary>
                  <small>
                    {new Date(h.created * 1000).toLocaleString('zh-CN')} · 余额 {h.balance}
                  </small>
                  <code>{h.order_id}</code>
                </details>
              ))}
            </>
          )}
        </>
      )}
    </div>
  )
}
