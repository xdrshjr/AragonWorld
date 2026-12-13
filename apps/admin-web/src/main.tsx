import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Alert, Button, ConfigProvider, Input, Popconfirm, Spin, Table, Tag } from 'antd'
import {
  AppstoreOutlined,
  EnvironmentOutlined,
  TeamOutlined,
  RobotOutlined,
  HistoryOutlined,
  LogoutOutlined,
  ReloadOutlined,
  UserOutlined,
  GlobalOutlined,
  CloudOutlined,
  FlagOutlined,
  WalletOutlined,
} from '@ant-design/icons'
import {
  me,
  signIn,
  signOut,
  request,
  send,
  systemResident,
  type Overview,
  type User,
  type Account,
  type Catalog,
} from '../../../packages/protocol'
import './admin.css'
import { Npcs } from './Npcs'
import { Agents } from './Agents'
import { EconomyPanel } from './EconomyPanel'

const tabs = [
  ['概览', AppstoreOutlined],
  ['实时地图', EnvironmentOutlined],
  ['账号与角色', TeamOutlined],
  ['在线 Agent', RobotOutlined],
  ['操作记录', HistoryOutlined],
  ['小镇日程', EnvironmentOutlined],
  ['举报审核', FlagOutlined],
  ['经济与订单', WalletOutlined],
  ['全天托管', RobotOutlined],
  ['NPC 管理', TeamOutlined],
] as const
const date = (t: number) => new Date(t * 1000).toLocaleString('zh-CN', { hour12: false })
const brand = (
  <div className="brand">
    <svg viewBox="0 0 42 42" width="40">
      <rect width="42" height="42" rx="13" fill="#209581" />
      <circle cx="27" cy="13" r="6" fill="#ffc86b" />
      <path d="M7 21q7-7 14 0t14 0M7 29q7-7 14 0t14 0" stroke="white" fill="none" strokeWidth="3" />
    </svg>
    <div>
      海风镇<small>BREEZE BAY</small>
    </div>
  </div>
)

function Login({ done, reason }: { done: (u: User) => void; reason: string }) {
  const [error, setError] = useState(reason)
  const [busy, setBusy] = useState(false)
  return (
    <main className="login">
      <div className="scenery">
        {brand}
        <div>
          <small>BREEZE BAY　/　OPERATIONS</small>
          <h1>小镇管理中心</h1>
        </div>
      </div>
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          const data = new FormData(e.currentTarget)
          setBusy(true)
          setError('')
          try {
            const u = await signIn({
              username: String(data.get('username')),
              password: String(data.get('password')),
            })
            if (!u.admin) throw Error('该账号没有管理权限')
            done(u)
          } catch (e) {
            setError((e as Error).message)
          } finally {
            setBusy(false)
          }
        }}
      >
        <small>ADMIN CONSOLE</small>
        <h2>管理员登录</h2>
        <label>
          用户名
          <Input size="large" autoComplete="username" name="username" required />
        </label>
        <label>
          密码
          <Input.Password size="large" autoComplete="current-password" name="password" required />
        </label>
        {error && <Alert type="error" message={error} />}
        <Button loading={busy} size="large" htmlType="submit" type="primary" block>
          进入管理中心
        </Button>
      </form>
    </main>
  )
}

type Residents = Overview['world']['residents']
function MapView({ people, catalog }: { people: Residents; catalog: Catalog | null }) {
  const houses = ['#728fb4', '#dfa777', '#de8662', '#bd6357', '#399781']
  return (
    <article className="world">
      <div className="row">
        <h3>海风商业街</h3>
        <div className="legend">
          <i /> 玩家　
          <i className="agent" /> Agent
        </div>
      </div>
      <svg viewBox="-34 -27 68 54" role="img" aria-label="海风镇实时地图">
        <rect x="-34" y="-27" width="68" height="54" fill="#bce2e3" />
        <rect x="-30" y="-25" width="60" height="50" rx="1.4" fill="#f3e4cc" />
        <rect x="-30" y="-25" width="60" height="10" rx="1" fill="#abce98" />
        <rect
          x="-25"
          y="0"
          width="50"
          height="20"
          rx="3"
          fill="none"
          stroke="#91a0a4"
          strokeWidth="6"
        />
        <rect
          x="-25"
          y="0"
          width="50"
          height="20"
          rx="3"
          fill="none"
          stroke="white"
          strokeWidth=".14"
          strokeDasharray="1 1"
        />
        {[-20, 10].map((x) => (
          <rect key={x} x={x} y="5" width="10" height="10" fill="#b5d498" rx="1" />
        ))}
        {catalog?.map.instances
          .filter((v) => ['oak', 'pine', 'palm'].includes(v.id))
          .map((v, i) => (
            <circle
              key={i}
              cx={v.position[0]}
              cy={v.position[2]}
              r={v.scale * 0.9}
              fill={v.id === 'oak' ? '#71a673' : '#559473'}
            />
          ))}
        {catalog?.map.instances
          .filter((v) => catalog.manifest.assets[v.id].type === 'buildings')
          .map((v, i) => (
            <g key={v.id} transform={'translate(' + v.position[0] + ' ' + v.position[2] + ')'}>
              <rect x="-4" y="-3.4" width="8" height="7" rx=".8" fill={houses[i]} />
              <text y=".5" textAnchor="middle" fill="#fff" fontSize="1.4">
                {catalog.manifest.assets[v.id].label.slice(2)}
              </text>
            </g>
          ))}
        {people.map((p, index) => (
          <g key={p.uid} transform={'translate(' + p.x + ' ' + p.z + ')'}>
            <circle
              fill={p.kind === 'agent' ? '#ee8b30' : '#087d70'}
              stroke="white"
              strokeWidth=".28"
              r=".82"
            />
            <text
              textAnchor="middle"
              y={index % 2 ? 2.6 : -1.4}
              fill="#153b40"
              fontSize="1.55"
              paintOrder="stroke"
              stroke="white"
              strokeWidth=".45"
            >
              {p.name}
            </text>
          </g>
        ))}
      </svg>
    </article>
  )
}

function Presence({ rows }: { rows: Residents }) {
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
          { title: '动作', dataIndex: 'action', render: (v) => <Tag color="cyan">{v}</Tag> },
          { title: '坐标 X / Z', render: (_, r) => r.x.toFixed(1) + ' / ' + r.z.toFixed(1) },
        ]}
      />
    </article>
  )
}
function Dashboard({ user, exit }: { user: User; exit: () => void }) {
  const [tab, setTab] = useState(0),
    [data, setData] = useState<Overview | null>(null),
    [error, setError] = useState('')
  const [catalog, setCatalog] = useState<Catalog | null>(null),
    [filter, setFilter] = useState('')
  async function refresh() {
    try {
      setData(await request<Overview>('admin/overview'))
      setError('')
    } catch (e) {
      setError((e as Error).message)
      setData(null)
    }
  }
  useEffect(() => {
    request<Catalog>('world')
      .then(setCatalog)
      .catch(() => setError('地图加载失败'))
    refresh()
    const timer = setInterval(refresh, 2500)
    return () => clearInterval(timer)
  }, [])
  const rows = [
      ...(data?.world.residents ?? []),
      ...(data?.world.life?.npcs ?? []).filter((n) => !n.paused).map(systemResident),
    ],
    agents = rows.filter(
      (r) => r.kind === 'agent' || ['deepseek', 'remote', 'autonomous'].includes(r.control),
    )
  async function toggle(u: Account) {
    try {
      await send('admin/accounts/' + u.id, { disabled: !u.disabled }, 'PUT')
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  async function review(id: string, status: string) {
    try {
      await send('admin/reports/' + id, { status }, 'PUT')
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  function identify(id: string) {
    const character = data?.characters.find((c) => c.id === id)
    const account = data?.accounts.find((a) => a.id === character?.owner)
    return (
      <div>
        {character?.name ?? '—'} · #{id.slice(0, 6)}
        <br />
        <small>{account?.username}</small>
      </div>
    )
  }
  return (
    <div className="layout">
      <aside>
        {brand}
        <nav>
          {tabs.map(([title, Icon], i) => (
            <button key={title} onClick={() => setTab(i)} className={tab === i ? 'active' : ''}>
              <Icon />
              {title}
            </button>
          ))}
        </nav>
        <button onClick={exit}>
          <LogoutOutlined />
          退出登录
        </button>
      </aside>
      <main className="board">
        <header>
          <div>
            <small>管理中心　 /　 V0.9.1</small>
            <h1>{tabs[tab][0]}</h1>
          </div>
          <div className="row">
            <Tag color={data?.world.at ? 'green' : 'gold'}>
              {data?.world.at ? '世界运行中' : '等待世界服务'}
            </Tag>
            <Button aria-label="刷新" icon={<ReloadOutlined />} onClick={refresh} />
            <strong>{user.username}</strong>
          </div>
        </header>
        {error && <Alert type="error" message={error} />}
        {!data && !error && <Spin />}
        {data && (
          <>
            {tab === 0 && (
              <div className="metrics">
                {[
                  [<GlobalOutlined />, '当前在线', rows.length],
                  [<RobotOutlined />, '在线 Agent', agents.length],
                  [<UserOutlined />, '注册账号', data.accounts.length],
                  [<CloudOutlined />, '角色总数', data.characters.length],
                ].map(([icon, title, total], i) => (
                  <article key={i}>
                    <div className="row">
                      {title}
                      {icon}
                    </div>
                    <strong>{total}</strong>
                  </article>
                ))}
              </div>
            )}
            {tab < 2 && (
              <div className={tab === 0 ? 'overview' : 'single'}>
                <MapView people={rows} catalog={catalog} />
                <Presence rows={rows} />
              </div>
            )}
            {tab === 2 && (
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
                  dataSource={data.accounts.filter((r) =>
                    r.username.includes(filter.toLowerCase()),
                  )}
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
            )}
            {tab === 3 && <Presence rows={agents} />}
            {tab === 5 && (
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
                        render: (_, e) =>
                          data.characters.find((c) => c.id === e.character)?.name ?? '—',
                      },
                      { title: '事件', dataIndex: 'event' },
                      { title: '变化', dataIndex: 'detail' },
                    ]}
                  />
                </article>
              </>
            )}
            {tab === 6 && (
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
                    { title: '举报人', dataIndex: 'reporter', render: identify },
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
            )}
            {tab === 8 && <Agents />}
            {tab === 9 && <Npcs settings={() => setTab(8)} />}
            {tab === 7 && <EconomyPanel data={data} />}
            {tab === 4 && (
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
            )}
            <footer>
              世界快照　{data.world.at ? date(data.world.at) : '暂无数据'}　·　每 2.5 秒刷新
            </footer>
          </>
        )}
      </main>
    </div>
  )
}
function App() {
  const [user, setUser] = useState<User | null>(null),
    [reason, setReason] = useState(''),
    [ready, start] = useState(false)
  useEffect(() => {
    me()
      .then((s) => {
        if (s.user?.admin) setUser(s.user)
        else if (s.user) setReason('当前账号没有管理权限')
      })
      .catch(() => setReason('API 连接失败'))
      .finally(() => start(true))
  }, [])
  if (!ready) return <Spin fullscreen />
  return user ? (
    <Dashboard
      user={user}
      exit={async () => {
        await signOut()
        setUser(null)
        setReason('')
      }}
    />
  ) : (
    <Login done={setUser} reason={reason} />
  )
}
createRoot(document.getElementById('root')!).render(
  <ConfigProvider
    theme={{
      token: {
        colorPrimary: '#117d71',
        borderRadius: 9,
        fontFamily: 'Microsoft YaHei,system-ui,sans-serif',
      },
    }}
  >
    <App />
  </ConfigProvider>,
)
