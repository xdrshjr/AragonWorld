import Table from 'antd/es/table'
import type { Overview } from '../../../packages/protocol'

export function Logs({
  data,
  date,
}: {
  data: Overview
  date: (time: number) => string
}) {
  return (
    <article>
      <h3>最近 50 条账号操作</h3>
      <Table
        rowKey="id"
        dataSource={data.logs}
        columns={[
          { title: '时间', dataIndex: 'created', render: date },
          { title: '操作人', dataIndex: 'actor' },
          { title: '账号', dataIndex: 'target' },
          {
            title: '操作',
            dataIndex: 'event',
            render: (v) => (v === 'disable' ? '停用' : '恢复'),
          },
        ]}
      />
    </article>
  )
}
