import Table from 'antd/es/table'
import Tag from 'antd/es/tag'
import type { Overview } from '../../../packages/protocol'

export type Residents = Overview['world']['residents']

export type RoomRows = Residents[number] & { room?: string }

export function Presence({ rows }: { rows: RoomRows[] }) {
  return (
    <article>
      <h3>在线居民 · {rows.length}</h3>
      <Table
        size="small"
        locale={{ emptyText: '暂时没有在线居民' }}
        rowKey="uid"
        dataSource={rows}
        pagination={{ pageSize: 8, hideOnSinglePage: true }}
        columns={[
          {
            title: '角色',
            dataIndex: 'name',
            render: (name: string, r) => (
              <div className="person">
                <strong>{name}</strong>
                <span>
                  {r.kind === 'agent' ? 'Agent' : '玩家'} · {r.id} {r.riding ? '· 悬浮板 ' : ''}
                  {r.control === 'deepseek'
                    ? '· DeepSeek'
                    : r.kind === 'player' && r.control !== 'manual'
                      ? '· 托管'
                      : ''}{' '}
                  {r.intent}
                </span>
              </div>
            ),
          },
          { title: '线路', dataIndex: 'room', render: (v?: string) => v || '—' },
          { title: '动作', dataIndex: 'action', render: (v) => <Tag color="cyan">{v}</Tag> },
          { title: '坐标 X / Z', render: (_, r) => r.x.toFixed(1) + ' / ' + r.z.toFixed(1) },
        ]}
      />
    </article>
  )
}
