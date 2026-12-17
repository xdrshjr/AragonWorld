import { useRef, useState } from 'react'
import {
  ResponseError,
  send,
  signIn,
  signOut,
  type Session,
  type Profile,
} from '../../../packages/protocol'

type Step = 'idle' | 'login' | 'register' | 'select' | 'create' | 'logout'
type GuestState = 'true' | 'false' | 'unknown'

const STEP_LABELS: Record<Exclude<Step, 'idle'>, string> = {
  login: '正在登录',
  register: '正在注册',
  select: '正在切换角色',
  create: '正在创建角色',
  logout: '正在退出',
}

const GUEST_NOTES: Record<GuestState, string> = {
  false: '当前未开启游客模式：必须先注册并登录，才能进入海风镇。',
  true: '当前已开启游客模式：不注册也能匿名进入小镇体验；注册并登录后可保存角色、背包与进度。',
  unknown: '正在确认游客模式…',
}

function explain(e: unknown) {
  if (e instanceof ResponseError && e.status === 0)
    return '请求超时：服务器响应较慢，请点击按钮重试'
  return (e as Error).message
}

export function AccountPanel({
  account,
  profile,
  close,
  initial = 'login',
}: {
  account: Session | null
  profile: Profile | null
  close: () => void
  initial?: 'login' | 'register'
}) {
  const [register, change] = useState(initial === 'register')
  const [error, setError] = useState('')
  const [step, setStep] = useState<Step>('idle')
  const [waited, setWaited] = useState(0)
  const lock = useRef(false)
  const busy = step !== 'idle'
  const user = account?.user ?? null
  const guests: GuestState = account === null ? 'unknown' : account.guests ? 'true' : 'false'
  const [name, setName] = useState('')
  const [username, setUsername] = useState('')
  const [characterName, setCharacterName] = useState('')
  const [nameEdited, setNameEdited] = useState(false)
  const suggested = username.slice(0, 16)
  const shownName = nameEdited ? characterName : suggested
  function editName(value: string) {
    setNameEdited(true)
    setCharacterName(value)
  }
  function switchAuth() {
    const next = !register
    if (next && !nameEdited) setCharacterName(suggested)
    change(next)
  }
  async function submit(kind: Step, fn: () => Promise<unknown>) {
    if (lock.current) return
    lock.current = true
    setStep(kind)
    setError('')
    setWaited(0)
    const started = Date.now()
    const timer = window.setInterval(
      () => setWaited(Math.floor((Date.now() - started) / 1000)),
      500,
    )
    let ok = false
    try {
      await fn()
      ok = true
      location.reload()
    } catch (e) {
      setError(explain(e))
    } finally {
      window.clearInterval(timer)
      if (!ok) {
        lock.current = false
        setStep('idle')
        setWaited(0)
      }
    }
  }
  return (
    <div className="shade">
      <section className="glass accountBox" role="dialog" aria-label="账号与角色">
        <button className="dismiss" onClick={close} aria-label="关闭">
          ×
        </button>
        <small>BREEZE BAY　/　ACCOUNT</small>
        {user ? (
          <>
            <h2>{user.username} 的角色</h2>
            {user.characters.map((c) => (
              <button
                className={c.character_id === user.active ? 'active' : ''}
                key={c.character_id}
                disabled={busy || user.active === c.character_id}
                onClick={() =>
                  submit('select', () => send('characters/' + c.character_id + '/select'))
                }
              >
                {c.profile.name} · {c.profile.id}{' '}
                {c.character_id === user.active ? '　当前角色' : ''}
              </button>
            ))}
            <hr />
            {profile ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  submit('create', () => send('characters', { ...profile, name }))
                }}
              >
                <label>
                  使用当前造型创建新角色
                  <input
                    value={name}
                    id="new-character"
                    required
                    maxLength={16}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="新角色昵称"
                  />
                </label>
                <button disabled={busy} className="active" aria-busy={busy}>
                  {step === 'create' ? '创建中…' : '创建并切换'}
                </button>
              </form>
            ) : (
              <small>角色造型加载完成后可在此创建新角色。</small>
            )}
            <button id="logout" disabled={busy} onClick={() => submit('logout', signOut)}>
              {step === 'logout' ? '退出中…' : '退出账号'}
            </button>
          </>
        ) : (
          <>
            <h2>{register ? '注册小镇账号' : '欢迎回到海风镇'}</h2>
            <div className="guest-note" id="auth-guests" data-guests={guests}>
              {GUEST_NOTES[guests]}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const data = new FormData(e.currentTarget)
                const password = String(data.get('password'))
                const body = register
                  ? {
                      username: username.trim(),
                      password,
                      character_name: shownName.trim() || undefined,
                    }
                  : { username: username.trim() || String(data.get('username')), password }
                submit(register ? 'register' : 'login', () => signIn(body, register))
              }}
            >
              <label>
                用户名
                <input
                  name="username"
                  autoComplete="username"
                  required
                  pattern="[a-zA-Z0-9_]{3,32}"
                  placeholder="3–32 位字母、数字或下划线"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </label>
              <label>
                密码
                <input
                  type="password"
                  required
                  minLength={8}
                  maxLength={128}
                  name="password"
                  placeholder="至少 8 个字符"
                  autoComplete={register ? 'new-password' : 'current-password'}
                />
              </label>
              {register && (
                <>
                  <label>
                    角色显示名
                    <input
                      name="character_name"
                      id="register-name"
                      required
                      maxLength={16}
                      value={shownName}
                      onChange={(e) => editName(e.target.value)}
                      placeholder="1–16 个字符"
                    />
                  </label>
                  {username.length > 16 && (
                    <small id="register-name-hint" className="name-hint">
                      用户名有 {username.length}{' '}
                      个字符，超过 16 个字符的部分不会用于角色名；已填入前 16 个字符「{suggested}
                      」，你可以改成喜欢的显示名。
                    </small>
                  )}
                </>
              )}
              <button className="active" disabled={busy} aria-busy={busy}>
                {step === 'login'
                  ? '登录中…'
                  : step === 'register'
                    ? '注册中…'
                    : register
                      ? '注册并登录'
                      : '登录'}
              </button>
            </form>
            <button id="switch-auth" disabled={busy} onClick={switchAuth}>
              {register ? '已有账号，返回登录' : '新居民？创建账号'}
            </button>
          </>
        )}
        {busy && (
          <p id="account-status" role="status" aria-live="polite">
            {STEP_LABELS[step]}…{' '}
            {waited >= 3 ? `已等待 ${waited} 秒，服务器响应较慢，请稍候` : '请稍候'}
          </p>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  )
}
