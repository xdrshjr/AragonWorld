import {
  me,
  type Catalog,
  type Profile,
  type Stats,
  type Room,
  type Session,
} from '../../../packages/protocol'
import { AccountPanel } from './Account'
import { admission } from './api'
import type { Engine } from './engine'
declare global {
  interface Window {
    bay?: Engine
  }
}
import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { loadWorld, readProfile, saveProfile, connect } from './api'
import { Header, Controls, Library, Wardrobe, Nickname } from './Panels'
import { createEngine } from './engine'
import './style.css'
import './account.css'
import { Adventure } from './Adventure'

const sheet = new URLSearchParams(location.search).get('sheet')

function App() {
  const canvas = useRef<HTMLCanvasElement>(null),
    engine = useRef<Engine | null>(null),
    link = useRef<ReturnType<typeof connect> | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [progress, setProgress] = useState('正在连接海风镇…')
  const [mode, setMode] = useState('town')
  const [item, setItem] = useState('cafe')
  const [clip, setClip] = useState('Idle')
  const [stats, setStats] = useState<Stats | null>(null)
  const [expanded, setExpanded] = useState(false)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [saved, setSaved] = useState<Profile | null>(null)
  const [saving, setSaving] = useState(false)
  const [account, setAccount] = useState<Session>({ user: null, guests: false })
  const [accountOpen, setAccountOpen] = useState(false)
  const [room, setRoom] = useState<Room>({ phase: 'offline' })
  const [error, setError] = useState('')
  const [joining, setJoining] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function mount() {
      const [data, record, account] = await Promise.all([
        loadWorld(signal),
        readProfile(signal),
        me(signal),
      ])
      if (signal.aborted) return
      const instance = createEngine(canvas.current!, data, {
        stats: setStats,
        sheet,
        progress: (loaded, total) => setProgress('正在装载海风镇　' + loaded + ' / ' + total),
        finished: () => {
          instance.selectClip('Idle')
          setClip('Idle')
        },
      })
      engine.current = instance
      await instance.init()
      if (signal.aborted) return
      const start = record ?? { name: '旅行者', id: 'Leo', style: data.styles.presets.Leo }
      instance.look(start)
      setProfile(start)
      setSaved(record)
      setAccount(account)
      setCatalog(data)
      window.bay = instance
    }
    mount().catch((e) => {
      if (!signal.aborted) setError('加载失败，确认 Python 服务已启动。' + e.message)
    })
    return () => {
      controller.abort()
      link.current?.close()
      engine.current?.dispose()
      engine.current = null
      delete window.bay
    }
  }, [])

  const renderer = engine.current!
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
    if (!account.user && !account.guests) {
      setJoining(false)
      setAccountOpen(true)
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
  async function join(e: React.FormEvent) {
    e.preventDefault()
    if (saving) return
    const data = await save()
    if (!data || engine.current?.state.mode !== 'town') return
    setJoining(false)
    setRoom({ phase: 'connecting' })
    renderer.home()
    try {
      const first = await admission(data, Boolean(account.user))
      if (engine.current?.state.mode !== 'town') return
      link.current = connect(renderer, first, account.user?.active, (state) => {
        setRoom(state)
        if (state.error) setError(state.error)
      })
    } catch (e) {
      leave()
      setError((e as Error).message)
    }
  }

  return (
    <>
      <canvas id="view" ref={canvas} />
      {!catalog && (
        <div className="glass" id="loading">
          {error || progress}
          {error && <button onClick={() => location.reload()}>重试</button>}
        </div>
      )}
      {catalog && profile && !sheet && (
        <>
          <Header {...{ mode, navigate, stats, expanded }} toggle={() => setExpanded(!expanded)} />
          {room.phase === 'offline' && (
            <button
              id="account"
              className="glass accountBtn"
              onClick={() => {
                setError('')
                setJoining(false)
                setAccountOpen(true)
              }}
            >
              {account.user?.username ?? '登录 / 注册'}
            </button>
          )}
          {accountOpen && (
            <AccountPanel profile={profile} account={account} close={() => setAccountOpen(false)} />
          )}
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
                    if (!account.user && !account.guests) setAccountOpen(true)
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
                      ? room.total + ' 人在线'
                      : room.phase === 'reconnecting'
                        ? '正在重连 · 第 ' + room.attempt + ' 次'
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
              <div className="row">
                当前造型
                <button type="button" onClick={() => navigate('avatar')}>
                  {profile.id} · 换装
                </button>
              </div>
              <button id="join" className="active" disabled={saving}>
                保存并进入
              </button>
            </form>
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
