import { Suspense, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import Alert from 'antd/es/alert'
import Button from 'antd/es/button'
import ConfigProvider from 'antd/es/config-provider'
import Input from 'antd/es/input'
import Spin from 'antd/es/spin'
import Tag from 'antd/es/tag'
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
  ResponseError,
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
import { Presence, type Residents } from './Presence'
import { TabErrorBoundary, lazyWithRetry } from './lazy'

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

// 页签级懒加载：每个页签拆成独立 chunk，首屏不请求；失败自动重试 1 次并可在页签内重试。
const LazyAccounts = lazyWithRetry(
  () => import('./Accounts').then((m) => ({ default: m.Accounts })),
  'Accounts',
)
const LazyLogs = lazyWithRetry(
  () => import('./Logs').then((m) => ({ default: m.Logs })),
  'Logs',
)
const LazyLife = lazyWithRetry(
  () => import('./Life').then((m) => ({ default: m.Life })),
  'Life',
)
const LazyReports = lazyWithRetry(
  () => import('./Reports').then((m) => ({ default: m.Reports })),
  'Reports',
)
const LazyEconomy = lazyWithRetry(
  () => import('./EconomyPanel').then((m) => ({ default: m.EconomyPanel })),
  'EconomyPanel',
)
const LazyAgents = lazyWithRetry(
  () => import('./Agents').then((m) => ({ default: m.Agents })),
  'Agents',
)
const LazyNpcs = lazyWithRetry(
  () => import('./Npcs').then((m) => ({ default: m.Npcs })),
  'Npcs',
)
const pending = (
  <div style={{ padding: 40, textAlign: 'center' }}>
    <Spin />
  </div>
)

function Login({ done, reason }: { done: (u: User) => void; reason: string }) {
  const [error, setError] = useState(reason)
  const [busy, setBusy] = useState(false)
  const [waited, setWaited] = useState(0)
  // 同步互斥锁：连续回车时 state 尚未刷新，单靠 busy 挡不住重复提交。
  const lock = useRef(false)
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
          if (lock.current) return
          lock.current = true
          const data = new FormData(e.currentTarget)
          setBusy(true)
          setError('')
          setWaited(0)
          const started = Date.now()
          const timer = window.setInterval(
            () => setWaited(Math.floor((Date.now() - started) / 1000)),
            500,
          )
          try {
            const u = await signIn({
              username: String(data.get('username')),
              password: String(data.get('password')),
            })
            if (!u.admin) throw Error('该账号没有管理权限')
            done(u)
          } catch (e) {
            const message =
              e instanceof ResponseError && e.status === 0
                ? '请求超时：服务器响应较慢，请重试'
                : (e as Error).message
            setError(message)
          } finally {
            window.clearInterval(timer)
            setWaited(0)
            lock.current = false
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
        {busy && (
          <p className="login-status" role="status" aria-live="polite">
            正在登录…{' '}
            {waited >= 3 ? `已等待 ${waited} 秒，服务器响应较慢，请稍候` : '请稍候'}
          </p>
        )}
        <Button loading={busy} size="large" htmlType="submit" type="primary" block>
          {busy ? '登录中…' : '进入管理中心'}
        </Button>
      </form>
    </main>
  )
}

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

function RoomPicker({
  rooms,
  value,
  onChange,
}: {
  rooms: NonNullable<Overview['world']['rooms']>
  value: string
  onChange: (room: string) => void
}) {
  if (!rooms.length) return null
  return (
    <div className="room-picker">
      <Button size="small" type={value ? 'default' : 'primary'} onClick={() => onChange('')}>
        全部线路
      </Button>
      {rooms.map((r) => (
        <Button
          key={r.room}
          size="small"
          type={value === r.room ? 'primary' : 'default'}
          onClick={() => onChange(r.room)}
        >
          {r.room} · {r.online}/{r.capacity}
          {r.status === 'full' ? ' · 满' : r.status === 'offline' ? ' · 离线' : ''}
        </Button>
      ))}
    </div>
  )
}

function Dashboard({ user, exit }: { user: User; exit: () => void }) {
  const [tab, setTab] = useState(0),
    [data, setData] = useState<Overview | null>(null),
    [error, setError] = useState('')
  const [catalog, setCatalog] = useState<Catalog | null>(null),
    [filter, setFilter] = useState(''),
    [roomFilter, setRoomFilter] = useState('')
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
  const roomList = data?.world.rooms ?? []
  const snapshots = (data?.world.snapshots ?? {}) as Record<
    string,
    {
      at?: number | null
      residents?: Overview['world']['residents']
      life?: Overview['world']['life']
    }
  >
  const activeSnapshot = roomFilter ? snapshots[roomFilter] : undefined
  const baseResidents = activeSnapshot
    ? (activeSnapshot.residents ?? []).map((r) => ({ ...r, room: roomFilter }))
    : roomFilter
      ? []
      : roomList.length
        ? roomList.flatMap((meta) =>
            (snapshots[meta.room]?.residents ?? []).map((r) => ({
              ...r,
              room: meta.room,
            })),
          )
        : (data?.world.residents ?? [])
  const baseLife = activeSnapshot?.life ?? (!roomFilter ? data?.world.life : undefined)
  const rows = [
      ...baseResidents,
      ...(baseLife?.npcs ?? [])
        .filter((n) => !n.paused)
        .map((n) => ({
          ...systemResident(n),
          room: roomFilter || (roomList[0]?.room ?? undefined),
        })),
    ],
    agents = rows.filter(
      (r) => r.kind === 'agent' || ['deepseek', 'remote', 'autonomous'].includes(r.control),
    )
  const totalCapacity = roomList.reduce((sum, r) => sum + r.capacity, 0)
  const fullRooms = roomList.filter((r) => r.status === 'full').length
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
                  [
                    <GlobalOutlined />,
                    '在线 / 容量',
                    roomList.length
                      ? rows.length + ' / ' + totalCapacity + (fullRooms ? ' · 满线 ' + fullRooms : '')
                      : '—',
                  ],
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
              <>
                <RoomPicker rooms={roomList} value={roomFilter} onChange={setRoomFilter} />
                <div className={tab === 0 ? 'overview' : 'single'}>
                  <MapView people={rows} catalog={catalog} />
                  <Presence rows={rows} />
                </div>
              </>
            )}
            {tab === 2 && (
              <TabErrorBoundary onRetry={() => LazyAccounts.reset()}>
                <Suspense fallback={pending}>
                  <LazyAccounts
                    data={data}
                    filter={filter}
                    setFilter={setFilter}
                    toggle={toggle}
                    date={date}
                  />
                </Suspense>
              </TabErrorBoundary>
            )}
            {tab === 3 && (
              <>
                <RoomPicker rooms={roomList} value={roomFilter} onChange={setRoomFilter} />
                <Presence rows={agents} />
              </>
            )}
            {tab === 4 && (
              <TabErrorBoundary onRetry={() => LazyLogs.reset()}>
                <Suspense fallback={pending}>
                  <LazyLogs data={data} date={date} />
                </Suspense>
              </TabErrorBoundary>
            )}
            {tab === 5 && (
              <TabErrorBoundary onRetry={() => LazyLife.reset()}>
                <Suspense fallback={pending}>
                  <LazyLife data={data} date={date} />
                </Suspense>
              </TabErrorBoundary>
            )}
            {tab === 6 && (
              <TabErrorBoundary onRetry={() => LazyReports.reset()}>
                <Suspense fallback={pending}>
                  <LazyReports data={data} review={review} identify={identify} date={date} />
                </Suspense>
              </TabErrorBoundary>
            )}
            {tab === 7 && (
              <TabErrorBoundary onRetry={() => LazyEconomy.reset()}>
                <Suspense fallback={pending}>
                  <LazyEconomy data={data} />
                </Suspense>
              </TabErrorBoundary>
            )}
            {tab === 8 && (
              <TabErrorBoundary onRetry={() => LazyAgents.reset()}>
                <Suspense fallback={pending}>
                  <LazyAgents />
                </Suspense>
              </TabErrorBoundary>
            )}
            {tab === 9 && (
              <TabErrorBoundary onRetry={() => LazyNpcs.reset()}>
                <Suspense fallback={pending}>
                  <LazyNpcs settings={() => setTab(8)} />
                </Suspense>
              </TabErrorBoundary>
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
