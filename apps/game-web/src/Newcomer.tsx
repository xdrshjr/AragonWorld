import type { Session } from '../../../packages/protocol'

const GUEST_STATUS: Record<'true' | 'false' | 'unknown', string> = {
  false: '当前未开启游客模式：必须先注册并登录，才能进入小镇。',
  true: '当前已开启游客模式：不注册也能匿名进入小镇体验；注册并登录后可保存角色、背包与进度。',
  unknown: '正在确认游客模式…（暂时无法获取账号状态时，请直接登录或注册）',
}

export function Newcomer({
  id,
  account,
  onLogin,
  onRegister,
  onClose,
}: {
  id: string
  account: Session | null
  onLogin: () => void
  onRegister: () => void
  onClose?: () => void
}) {
  const state = account === null ? 'unknown' : account.guests ? 'true' : 'false'
  return (
    <section id={id} className="glass newcomer" data-guests={state}>
      {id === 'welcome' && onClose && (
        <button id="welcome-close" aria-label="关闭引导" onClick={onClose}>
          ×
        </button>
      )}
      <p className="newcomer-intro">
        海风镇是一个由真实玩家与自主 Agent
        共同生活的小镇：逛街、打工、交友，也可以让 Agent 替你在这里生活。
      </p>
      <ol id="newcomer-steps" className="steps">
        <li>
          <b>1 · 注册并登录</b>
          <p>用户名 3–32 位、密码至少 8 位；可自己填写 1–16 个字符的角色显示名。</p>
        </li>
        <li>
          <b>2 · 进入小镇</b>
          <p>
            点击「进入小镇　→」，用 WASD / 方向键移动，按住 Shift 奔跑，空格挥手；点击地面可自动走过去。
          </p>
        </li>
        <li>
          <b>3 · 开始生活</b>
          <p>
            试试「咖啡馆之约」、在「背包」接单打工、在「社交」加好友，或打开「Agent
            中心」让角色自己生活。
          </p>
        </li>
      </ol>
      <p id="guest-status" className="guest-status" data-guests={state}>
        {GUEST_STATUS[state]}
      </p>
      <div className="newcomer-actions">
        <button id="newcomer-register" className="active" onClick={onRegister}>
          注册新账号
        </button>
        <button id="newcomer-login" onClick={onLogin}>
          已有账号，登录
        </button>
      </div>
    </section>
  )
}
