import type { ReactNode } from 'react'
import Button from 'antd/es/button'
import Popconfirm from 'antd/es/popconfirm'
import Table from 'antd/es/table'
import Tag from 'antd/es/tag'
import type { Overview } from '../../../packages/protocol'

export function Reports({
  data,
  review,
  identify,
  date,
}: {
  data: Overview
  review: (id: string, status: string) => void
  identify: (id: string) => ReactNode
  date: (time: number) => string
}) {
  return (
    <article>
      <h3>角色举报 · 待审核优先，最多 100 条</h3>
      <p>
        仅展示举报人提交的说明。审核结论会保留处理人和时间，如需停用账号，请到「账号与角色」操作。
      </p>
      <Table
        rowKey="id"
        scroll={{ x: 860 }}
        dataSource={data.reports ?? []}
        columns={[
          { title: '提交时间', dataIndex: 'created', render: date },
          {
            title: '举报人',
            dataIndex: 'reporter',
            render: (id: string) => identify(id),
          },
          {
            title: '被举报角色',
            render: (_, r) => (
              <>
                {identify(r.target)}
                <Tag>
                  {(
                    {
                      agent: '独立 Agent',
                      player: '玩家',
                      offline: '离线',
                      waiting: '等待托管',
                    } as Record<string, string>
                  )[r.kind] ?? 'Agent 托管'}
                </Tag>
              </>
            ),
          },
          {
            title: '说明',
            dataIndex: 'reason',
            width: '27%',
            render: (v) => <span style={{ overflowWrap: 'anywhere' }}>{v}</span>,
          },
          {
            title: '审核状态',
            render: (_, r) =>
              r.reviewed ? (
                <>
                  <Tag color="green">{r.status}</Tag>
                  {r.reviewer}
                  <br />
                  {date(r.reviewed)}
                </>
              ) : (
                <Tag color="gold">待审核</Tag>
              ),
          },
          {
            title: '操作',
            render: (_, r) =>
              !r.reviewed &&
              ['已处理', '未采纳'].map((status) => (
                <Popconfirm
                  key={status}
                  title={'确认将举报标为「' + status + '」？'}
                  okText="确定"
                  cancelText="取消"
                  onConfirm={() => review(r.id, status)}
                >
                  <Button>{status}</Button>
                </Popconfirm>
              )),
          },
        ]}
      />
    </article>
  )
}
