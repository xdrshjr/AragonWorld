import Table from 'antd/es/table'
import Tag from 'antd/es/tag'
import type { Overview } from '../../../packages/protocol'

export function Life({
  data,
  date,
}: {
  data: Overview
  date: (time: number) => string
}) {
  return (
    <>
      <article>
        <h3>
          海风镇　{data.world.life?.time ?? '—'}　
          <Tag color={data.world.deepseek ? 'blue' : 'default'}>
            {data.world.deepseek ? 'DeepSeek 已配置' : 'DeepSeek 未配置'}
          </Tag>
        </h3>
        {data.world.life?.shops.map((s) => (
          <Tag key={s.id} color={s.open ? 'green' : 'default'}>
            {s.name} · {s.open ? '营业中' : '打烊'}　{s.hours}
          </Tag>
        ))}
        <Table
          rowKey="id"
          size="small"
          pagination={false}
          dataSource={data.world.life?.npcs ?? []}
          columns={[
            { title: '居民', dataIndex: 'name' },
            { title: '日程', dataIndex: 'status' },
            {
              title: '地点',
              render: (_, n) => (n.action === 'Walk' ? '前往' : '') + n.where,
            },
            { title: '坐标', render: (_, n) => n.x.toFixed(1) + ' / ' + n.z.toFixed(1) },
          ]}
        />
      </article>
      <article style={{ marginTop: 16 }}>
        <h3>近期居民对话与模型动作</h3>
        <Table
          rowKey="id"
          size="small"
          dataSource={data.events}
          columns={[
            { title: '时间', dataIndex: 'created', render: (v) => date(v / 1000) },
            {
              title: '角色',
              render: (_, e) => data.characters.find((c) => c.id === e.character)?.name ?? '—',
            },
            { title: '事件', dataIndex: 'event' },
            { title: '变化', dataIndex: 'detail' },
          ]}
        />
      </article>
    </>
  )
}
