import Button from 'antd/es/button'
import Input from 'antd/es/input'
import Popconfirm from 'antd/es/popconfirm'
import Table from 'antd/es/table'
import Tag from 'antd/es/tag'
import type { Account, Overview } from '../../../packages/protocol'

export function Accounts({
  data,
  filter,
  setFilter,
  toggle,
  date,
}: {
  data: Overview
  filter: string
  setFilter: (value: string) => void
  toggle: (account: Account) => void
  date: (time: number) => string
}) {
  return (
    <article>
      <div className="row">
        <h3>账号列表</h3>
        <Input.Search
          style={{ width: 220 }}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="搜索用户名"
        />
      </div>
      <Table
        rowKey="id"
        scroll={{ x: 660 }}
        dataSource={data.accounts.filter((r) => r.username.includes(filter.toLowerCase()))}
        columns={[
          { title: '用户名', dataIndex: 'username' },
          {
            title: '角色',
            render: (_, r) =>
              data.characters
                .filter((a) => a.owner === r.id)
                .map((a) => a.name)
                .join('、'),
          },
          { title: '注册时间', dataIndex: 'created', render: date },
          {
            title: '状态',
            render: (_, r) => (
              <Tag color={r.disabled ? 'red' : 'green'}>
                {r.admin ? '管理员' : r.disabled ? '已停用' : '正常'}
              </Tag>
            ),
          },
          {
            title: '操作',
            render: (_, r) =>
              !r.admin && (
                <Popconfirm
                  title={r.disabled ? '恢复账号？' : '停用账号并断开其连接？'}
                  okText="确定"
                  cancelText="取消"
                  onConfirm={() => toggle(r)}
                >
                  <Button danger={!r.disabled}>{r.disabled ? '恢复' : '停用'}</Button>
                </Popconfirm>
              ),
          },
        ]}
      />
    </article>
  )
}
