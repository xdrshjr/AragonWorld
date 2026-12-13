import { useState } from 'react'
import { send, signIn, signOut, type Session, type Profile } from '../../../packages/protocol'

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
  const [busy, setBusy] = useState(false)
  const user = account.user
  const [name, setName] = useState('')
  async function submit(fn: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await fn()
      location.reload()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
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
                onClick={() => submit(() => send('characters/' + c.character_id + '/select'))}
              >
                {c.profile.name} · {c.profile.id}{' '}
                {c.character_id === user.active ? '　当前角色' : ''}
              </button>
            ))}
            <hr />
            <form
              onSubmit={(e) => {
                e.preventDefault()
                submit(() => send('characters', { ...profile, name }))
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
              <button disabled={busy} className="active">
                创建并切换
              </button>
            </form>
            <button id="logout" disabled={busy} onClick={() => submit(signOut)}>
              退出账号
            </button>
          </>
        ) : (
          <>
            <h2>{register ? '注册小镇账号' : '欢迎回到海风镇'}</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const data = new FormData(e.currentTarget)
                submit(() =>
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
              <button className="active" disabled={busy}>
                {register ? '注册并登录' : '登录'}
              </button>
            </form>
            <button id="switch-auth" onClick={() => change(!register)}>
              {register ? '已有账号，返回登录' : '新居民？创建账号'}
            </button>
          </>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  )
}
