import { useState, useEffect } from 'react'
import Table from 'antd/es/table'
import Input from 'antd/es/input'
import Tag from 'antd/es/tag'
import Alert from 'antd/es/alert'
import Spin from 'antd/es/spin'
import { request, type Overview, type MarketSummary } from '../../../packages/protocol'

export function EconomyPanel({ data }: { data: Overview }) {
  const [summary, setSummary] = useState<MarketSummary>()
  const [order, search] = useState('')
  const [error, show] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    request<MarketSummary>('admin/economy?order=' + encodeURIComponent(order), {
      signal: controller.signal,
    })
      .then((r) => {
        setSummary(r)
        show('')
      })
      .catch((e) => {
        if (!controller.signal.aborted) show(e.message)
      })
    return () => controller.abort()
  }, [order, data])
  if (error) return <Alert type="error" message={error} />
  if (!summary) return <Spin />
  const { stock, stats, goods, entries, coins, richest, holders } = summary
  const sum = (action: string, kind: string) =>
    stats
      .filter((s) => s.action === action && s.kind === kind && s.ok)
      .reduce((n, s) => n + s.amount, 0)
  return (
    <>
      <div className="metrics">
        <article>
          流通贝币 · {holders} 个钱包<strong>{coins.toLocaleString()}</strong>
        </article>
        <article>
          最高余额占比<strong>{coins ? ((richest * 100) / coins).toFixed(1) + '%' : '—'}</strong>
        </article>
        <article>
          今日工资 · 玩家 / 独立 / 托管
          <strong>
            {sum('deliver', 'player')} / {sum('deliver', 'agent')} / {sum('deliver', 'auto')}
          </strong>
        </article>
        <article>
          今日消费 · 玩家 / 独立 / 托管
          <strong>
            {-sum('buy', 'player')} / {-sum('buy', 'agent')} / {-sum('buy', 'auto')}
          </strong>
        </article>
      </div>
      <article>
        <h3>全镇库存 · 小镇时间 00:00 补货</h3>
        {Object.entries(goods).map(([key, g]) => (
          <Tag key={key} color={stock[key] ? 'green' : 'orange'}>
            {g.name}　{g.price} 贝币　余 {stock[key]} / {g.supply}
          </Tag>
        ))}
        <p>
          今日未完成 {stats.reduce((n, s) => n + (s.ok ? 0 : s.total), 0)} 笔 ·
          统计按操作时的连接类型区分，好友交易不计入商店消费。
        </p>
      </article>
      <article style={{ marginTop: 16 }}>
        <div className="row">
          <h3>最近 80 笔流水</h3>
          <Input.Search
            placeholder="输入完整订单号"
            style={{ width: 320 }}
            allowClear
            onSearch={(v) => search(v.trim())}
          />
        </div>
        <Table
          rowKey="id"
          size="small"
          scroll={{ x: 900 }}
          dataSource={entries}
          columns={[
            { title: '时间', render: (_, r) => new Date(r.created * 1000).toLocaleString('zh-CN') },
            {
              title: '角色',
              render: (_, r) => (
                <>
                  {data.characters.find((c) => c.id === r.character)?.name} ·{' '}
                  {r.character.slice(0, 6)}
                  <br />
                  <Tag>
                    {r.kind === 'auto' ? '全天托管' : r.kind === 'agent' ? '独立 Agent' : '玩家'}
                  </Tag>
                </>
              ),
            },
            {
              title: '结果',
              render: (_, r) => (
                <>
                  <Tag color={r.ok ? 'green' : 'orange'}>{r.ok ? '成功' : '未完成'}</Tag>
                  {r.result}
                </>
              ),
            },
            { title: '收支', dataIndex: 'amount' },
            { title: '余额', dataIndex: 'balance' },
            {
              title: '物品变化',
              render: (_, r) =>
                r.item ? goods[r.item]?.name + ' ' + (r.quantity > 0 ? '+' : '') + r.quantity : '—',
            },
            { title: '活力变化', dataIndex: 'energy' },
            {
              title: '订单号',
              render: (_, r) => (
                <code style={{ userSelect: 'all', fontSize: 11 }}>{r.order_id}</code>
              ),
            },
          ]}
        />
      </article>
    </>
  )
}
