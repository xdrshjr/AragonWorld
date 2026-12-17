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

const STEP_LABELS: Record<Exclude<Step, 'idle'>, string> = {
  login: '正在登录',
  register: '正在注册',
  select: '正在切换角色',
  create: '正在创建角色',
  logout: '正在退出',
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
}: {
  account: Session
  profile: Profile
  close: () => void
}) {
  const [register, change] = useState(false)
  const [error, setError] = useState('')
  const [step, setStep] = useState<Step>('idle')
  const [waited, setWaited] = useState(0)
  const lock = useRef(false)
  const busy = step !== 'idle'
  const user = account.user
  const [name, setName] = useState('')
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
            <button id="logout" disabled={busy} onClick={() => submit('logout', signOut)}>
              {step === 'logout' ? '退出中…' : '退出账号'}
            </button>
          </>
        ) : (
          <>
            <h2>{register ? '注册小镇账号' : '欢迎回到海风镇'}</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const data = new FormData(e.currentTarget)
                submit(register ? 'register' : 'login', () =>
                  signIn(
                    {
                      username: String(data.get('username')),
                      password: String(data.get('password')),
                    },
                    register,
                  ),
                )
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
            <button id="switch-auth" disabled={busy} onClick={() => change(!register)}>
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
