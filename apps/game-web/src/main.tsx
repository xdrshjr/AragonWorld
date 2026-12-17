import {
  type Catalog,
  type Profile,
  type Stats,
  type Room,
  type Session,
} from '../../../packages/protocol'
import { AccountPanel } from './Account'
import type { Engine } from './engine'
import { createLoadSession, idleSnapshot, type LoadSession, type LoadSnapshot } from './load'
import { Loading } from './Loading'
import { Newcomer } from './Newcomer'
declare global {
  interface Window {
    bay?: Engine
    bayLoad?: {
      snapshot(): LoadSnapshot
      retry(): Promise<void>
      restart(): void
      subscribe(listener: (snapshot: LoadSnapshot) => void): () => void
    }
  }
}
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import { saveProfile, connect, admission, rooms as fetchRooms, pollQueue, type RoomsView } from './api'
import { request } from '../../../packages/protocol'
import { Header, Controls, Library, Wardrobe, Nickname } from './Panels'
import './style.css'
import './account.css'
import './newcomer.css'
import { Adventure } from './Adventure'

const sheet = new URLSearchParams(location.search).get('sheet')

function App() {
  const canvas = useRef<HTMLCanvasElement>(null),
    engine = useRef<Engine | null>(null),
    link = useRef<ReturnType<typeof connect> | null>(null)
  const [loading, setLoading] = useState<LoadSession | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [mode, setMode] = useState('town')
  const [item, setItem] = useState('cafe')
  const [clip, setClip] = useState('Idle')
  const [stats, setStats] = useState<Stats | null>(null)
  const [expanded, setExpanded] = useState(false)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [saved, setSaved] = useState<Profile | null>(null)
  const [saving, setSaving] = useState(false)
  const [account, setAccount] = useState<Session | null>(null)
  const [accountOpen, setAccountOpen] = useState<false | 'login' | 'register'>(false)
  const [welcomeClosed, setWelcomeClosed] = useState(false)
  const [room, setRoom] = useState<Room>({ phase: 'offline' })
  const [error, setError] = useState('')
  const [joining, setJoining] = useState(false)
  const [rooms, setRooms] = useState<RoomsView | null>(null)
  const [pickRoom, setPickRoom] = useState('')
  const [queue, setQueue] = useState<{ queueId: string; position: number; size?: number } | null>(null)
  const alive = useRef(true)
  useEffect(
    () => () => {
      alive.current = false
    },
    [],
  )

  useEffect(() => {
    void fetchRooms()
      .then((view) => {
        setRooms(view)
        if (!pickRoom) setPickRoom(view.recommended)
      })
      .catch(() => {})
    const created = createLoadSession(canvas.current!, {
      sheet,
      onStats: setStats,
      onFinished: () => setClip('Idle'),
      onReady: ({ engine: instance, catalog: data, profile: start, record, account: who }) => {
        engine.current = instance
        instance.look(start)
        setProfile(start)
        setSaved(record)
        setAccount(who ?? null)
        setCatalog(data)
        window.bay = instance
      },
    })
    setLoading(created)
    window.bayLoad = {
      snapshot: () => created.snapshot(),
      retry: () => created.resume(),
      restart: () => created.restart(),
      subscribe: (listener) => created.subscribe(listener),
    }
    void created.start()
    return () => {
      link.current?.close()
      window.bayLoad = undefined
      delete window.bay
      created.dispose()
      engine.current = null
    }
  }, [])
  const snapshot = useSyncExternalStore(
    (listener) => {
      if (!loading) return () => {}
      return loading.subscribe(listener)
    },
    () => (loading ? loading.snapshot() : idleSnapshot()),
  )
  const session = snapshot.account ?? account
  const blocked = Boolean(snapshot.error)

  const renderer = engine.current as Engine
  function leave() {
    link.current?.close()
    if (link.current) renderer.home()
    link.current = null
    setRoom({ phase: 'offline' })
    setJoining(false)
  }
  function navigate(id: string) {
    if (id === mode) return
    leave()
    setMode(id)
    setError('')
    renderer.change(id)
  }
  function edit(next: Profile) {
    setProfile(next)
    if (profile?.style !== next.style) renderer.look(next)
    setError('')
  }
  async function save() {
    if (!profile) return
    if (!session?.user && !session?.guests) {
      setJoining(false)
      setAccountOpen('login')
      return
    }
    if (!profile.name.trim()) {
      setError('请先输入昵称')
      return
    }
    setSaving(true)
    setError('')
    try {
      const result = await saveProfile(profile)
      setSaved(profile)
      return result
    } catch (e) {
      setError('保存失败，请检查昵称并确认服务已连接')
    } finally {
      setSaving(false)
    }
  }
  async function enter(
    data: Profile,
    roomChoice: string | undefined,
    spectate = false,
  ) {
    if (engine.current?.state.mode !== 'town') return
    renderer.home()
    try {
      const first = await admission(
        data,
        Boolean(session?.user),
        roomChoice,
        spectate,
      )
      if ('queued' in first) {
        setQueue({ queueId: first.queueId, position: first.position, size: first.size })
        void pollQueue(
          first.queueId,
          (st) => setQueue((old) => (old ? { ...old, ...st } : old)),
          () => !alive.current || !engine.current,
        ).then((grant) => {
          setQueue(null)
          if (grant)
            link.current = connect(
              renderer,
              { type: 'join', ticket: grant.ticket, v: 2, room: grant.room },
              session?.user?.active,
              (state) => {
                setRoom(state)
                if (state.error) setError(state.error)
              },
            )
        })
        return
      }
      link.current = connect(renderer, first, session?.user?.active, (state) => {
        setRoom(state)
        if (state.error) setError(state.error)
      })
    } catch (e) {
      leave()
      setError((e as Error).message)
    }
  }
  async function join(e: React.FormEvent) {
    e.preventDefault()
    if (saving) return
    const data = await save()
    if (!data) return
    setJoining(false)
    setRoom({ phase: 'connecting' })
    await enter(data, pickRoom || undefined)
  }
  async function spectate() {
    if (!profile) return
    setJoining(false)
    setRoom({ phase: 'connecting' })
    await enter(profile, undefined, true)
  }

  return (
    <>
      <canvas id="view" ref={canvas} />
      {(blocked || (!catalog && !sheet)) && (
        <Loading
          snapshot={snapshot}
          onRetry={() => void loading?.resume()}
          onRestart={() => loading?.restart()}
          onLogin={() => setAccountOpen('login')}
          onRegister={() => setAccountOpen('register')}
        />
      )}
      {!sheet && room.phase === 'offline' && (
        <button
          id="account"
          className="glass accountBtn"
          onClick={() => {
            setError('')
            setJoining(false)
            setAccountOpen('login')
          }}
        >
          {session?.user?.username ?? '登录 / 注册'}
        </button>
      )}
      {accountOpen && !sheet && (
        <AccountPanel
          profile={profile}
          account={session}
          initial={accountOpen === 'register' ? 'register' : 'login'}
          close={() => setAccountOpen(false)}
        />
      )}
      {catalog && profile && !blocked && mode === 'town' && room.phase === 'offline' &&
        !session?.user && !welcomeClosed && (
          <Newcomer
            id="welcome"
            account={session}
            onLogin={() => setAccountOpen('login')}
            onRegister={() => setAccountOpen('register')}
            onClose={() => setWelcomeClosed(true)}
          />
        )}
      {catalog && profile && !sheet && (
        <>
          <Header {...{ mode, navigate, stats, expanded }} toggle={() => setExpanded(!expanded)} />
          {mode === 'avatar' && (
            <Wardrobe
              {...{ profile, edit, clip, saving, save }}
              styles={catalog.styles}
              saved={saved === profile}
              play={(next) => {
                setClip(next)
                renderer.selectClip(next)
              }}
            />
          )}
          {mode === 'library' && (
            <Library
              assets={catalog.manifest.assets}
              item={item}
              pick={(id) => {
                setItem(id)
                renderer.pick(id)
              }}
            />
          )}
          {mode === 'town' && (
            <div className="presence glass">
              {room.phase === 'offline' ? (
                <button
                  id="enter"
                  className="active"
                  onClick={() => {
                    if (!session?.user && !session?.guests) setAccountOpen('login')
                    else setJoining(!joining)
                    setError('')
                  }}
                >
                  {joining ? '取消' : '进入小镇　→'}
                </button>
              ) : (
                <>
                  <b />
                  <span role="status">
                    {room.phase === 'online'
                      ? room.total + ' 人在线' +
                        (room.room ? ' · 线路 ' + room.room : '') +
                        (room.spectate ? ' · 观战' : '')
                      : room.phase === 'reconnecting'
                        ? '正在重连 · 第 ' + room.attempt + ' 次' +
                          (room.room ? ' · 线路 ' + room.room : '')
                        : '连接中…'}
                  </span>
                  <button id="leave" onClick={leave}>
                    离开
                  </button>
                </>
              )}
            </div>
          )}
          {room.town && (
            <Adventure town={room.town} send={(command) => link.current?.command(command)} />
          )}
          {joining && (
            <form className="join glass" onSubmit={join}>
              <h2>加入海风镇</h2>
              <Nickname {...{ profile, edit }} />
              {rooms && rooms.rooms.length > 0 && (
                <div className="roomPick">
                  <label>
                    线路
                    <select
                      id="room-pick"
                      value={pickRoom}
                      onChange={(e) => setPickRoom(e.target.value)}
                    >
                      {rooms.rooms.map((r) => (
                        <option
                          key={r.room}
                          value={r.room}
                          disabled={r.status === 'full' || r.status === 'offline'}
                        >
                          {r.room} · 在线 {r.online}/{r.capacity}
                          {r.driver
                            ? ' · 模型 ' + r.driver.model + '/本地规则 ' + r.driver.rules
                            : ''}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}
              <div className="row">
                当前造型
                <button type="button" onClick={() => navigate('avatar')}>
                  {profile.id} · 换装
                </button>
              </div>
              <button id="join" className="active" disabled={saving}>
                保存并进入
              </button>
              {session?.user && (
                <button type="button" id="spectate" onClick={spectate}>
                  观战
                </button>
              )}
            </form>
          )}
          {queue && (
            <div className="glass queueBox" role="status">
              正在排队 · 第 {queue.position} 位
              {queue.size ? ' · 共 ' + queue.size + ' 人' : ''}
              <button
                id="leave-queue"
                onClick={() => {
                  void request('queue/' + queue.queueId, { method: 'DELETE' }).catch(() => {})
                  setQueue(null)
                }}
              >
                离开队列
              </button>
            </div>
          )}
          {error && (
            <button role="alert" className="error glass" onClick={() => setError('')}>
              {error}　×
            </button>
          )}
          <Controls
            engine={renderer}
            active={room.phase === 'online'}
            touch={(...args) => link.current?.touch(...args)}
          />
        </>
      )}
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
