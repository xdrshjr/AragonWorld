# 新用户首屏引导与注册流程修复 · 设计文档

- **版本**：**v2**（2026-12-17 评审修订；v1 为初稿）
- **状态**：已评审（有条件通过，见文末「评审结论」）→ 待实施
- **范围**：`apps/game-web/src/`（`main.tsx`、`Loading.tsx`、`load.ts`、`Account.tsx`、`Adventure.tsx`、`style.css`、`account.css`、`adventure.css`、新增 `Newcomer.tsx` + `newcomer.css`）、`packages/protocol/index.ts`、`backend/models.py`、`backend/api.py`、`checks/test_api.py`、`checks/newcomer.mjs`、`README.md`
- **不在范围**：游客模式服务端开关本身（`BAY_GUESTS` / 线上 `guests:false` 是既定事实，本方案只负责「如实告知」）；`/ws/town` 协议字段；数据库结构（无迁移）；`docs/plans/homepage-load-resilience/` 中的 nginx、GLB 指纹与分阶段加载机制（本方案只在其 `LoadSnapshot` 上追加字段，不复改加载逻辑）。

---

## 评审记录

评审依据：逐节对照源码与现有验收脚本（`apps/game-web/src/{main,Loading,load,Account,Adventure}.tsx/ts`、`apps/game-web/src/{style,account,adventure}.css`、`packages/protocol/index.ts`、`backend/{api,models,store}.py`、`checks/{test_api,loading,auth-timeout,split,outing,social,economy,home,autonomy}.mjs`、`README.md`、`CLAUDE.md`），并对 `Registration(Credentials)` 在 Pydantic v2 `strict=True` 下做了实跑验证。P0/P1 已全部在正文修订，P2 记录在案（不阻塞批准）。

| 编号 | 级别 | 位置 | 问题 | 处理 |
|---|---|---|---|---|
| P1-1 | **P1** | §2.1 / §4.2 / §5 / §8 | `me()` 失败或就绪前「未知账号态」没贯穿到底：§2.1 要求 `LoadSnapshot.account` 失败为 `null`「不谎报 false」，但 `load.ts:491` 的 `onReady` 仍回退 `account ?? { user: null, guests: false }`，`LoadReady.account` 仍是 `Session`；`main.tsx` 的 `account` 初始值与 `#account` 文案、`save()`、`#enter`、`join()` 也只看这个旧状态。结果是：加载失败（`onReady` 永不触发）时已登录用户永远看到「登录 / 注册」，点开面板也显示未登录表单；`me()` 失败后进入就绪态则会被写成 `guests:false`，与「不谎报」矛盾 | 统一走**有效账号态** `session = snapshot.account ?? account`（`Session \| null`）：`LoadReady.account` 改为 `Session \| null` 且 `onReady` 不再伪造 false；`main.tsx` 的 `account` 状态初值 `null`，`#account` 文案、`#welcome` 条件、`save()`、`#enter`、`join()` 全部读 `session`；`AccountPanel` 的 `account` 接受 `Session \| null`（见 P1-2） |
| P1-2 | **P1** | §2.2 / §4.2 / §4.3 / §5 | `AccountPanel` 仍声明 `account: Session`，且 `#auth-guests` 只有 `true/false` 两态：首屏加载中 / `me()` 失败时点开面板，传入的是 `snapshot.account ?? account` 中的默认 `guests:false`，会在未知时显示「未开启游客模式」；与 P1-1「不谎报」冲突，也使 `#guest-status` 与 `#auth-guests` 的 `data-guests` 语义不一致（一个三态一个两态） | `AccountPanel` 改为 `account: Session \| null`（`user = account?.user ?? null`）；`#auth-guests` 的 `data-guests` 统一为 `'true' \| 'false' \| 'unknown'`，`unknown` 文案「正在确认游客模式…」；`Profile` 仍可为 `null` 且创建角色表单做空值保护 |
| P1-3 | **P1** | §3 / §6 | 事实错误：`setAccountOpen(true)` 在 `main.tsx` 实为 **3 处**（`:118` `save()` 未登录分支、`:178` `#account` 点击、`:215` `#enter` 点击），§3 与 §6 只写「两处」。`accountOpen` 改成 `false \| 'login' \| 'register'` 后漏改任一处都会 `tsc` 报错或运行时开出错误页签 | 三处全部改为 `setAccountOpen('login')`；`#newcomer-register` 走 `'register'` |
| P1-4 | **P1** | §2.1 / §2.3 / §3 | `#welcome` 只给了 `left/top/width`，没给 `position` 与 `z-index`，也没定义 `.newcomer` 在 `#loading` 内与就绪落地卡的定位差异：`.glass` 不含 `position`，按现有 DOM 流会把卡片留在普通文档流里（被 `position:fixed` 的 `#view` 盖住或在左上角错位）；移动端 `top:74px` 还与 `.accountBtn`（`account.css:66` 同为 `top:74px`）重叠，压住卡片标题 | 在 `newcomer.css` 显式写：`.newcomer` 默认静态块（给 `#loading` 用）；`#welcome.newcomer` 为 `position:fixed; left:24px; top:98px; width:min(322px, calc(100vw - 48px)); z-index:3; max-height:calc(100dvh - 180px); overflow:auto;`（低于 `#account` 的 `z-index:4`、低于 `.shade` 的 `z-index:6`，高于 `header` 的 2）；移动端改用 `left:10px; top:122px; width:calc(100vw - 20px); max-height:calc(100dvh - 196px);`，避开 `.accountBtn` 与底部 `#enter` |
| P1-5 | **P1** | §7.3 / §7.4 / §8 | 「不谎报未知态」没有验收用例：场景 A 只覆盖了 `BAY_GUESTS=0/1` 两个已知态，`me()` 失败（`unknown`）与「已登录用户加载失败仍看到自己的用户名」都没断言，回归时 P1-1/P1-2 可能静默退化 | `checks/newcomer.mjs` 增加场景 A.5：`page.route('**/api/auth/me', route => route.abort())` → `#guest-status[data-guests="unknown"]` 文本含「正在确认游客模式」，`#auth-guests[data-guests="unknown"]`（打开面板后）同样为 unknown；另加场景 A.6：先登录再拦全部 GLB 使加载失败，`#account` 文本等于该用户名且点开面板为已登录视图（角色列表） |
| P2-1 | P2 | §3 / §6 | 行号引用偏差：`#account` 实际在 `main.tsx:172-182`（不是 163/168-186 中的 163）；`AccountPanel` 在 `184-186`；`engine.ts` 实测 **753 行**（不是 757 行，距 800 行上限 47 行） | 实现时以当前源码为准；不影响方案 |
| P2-2 | P2 | §4.1 | 422 优先级：`用户名 >16 且未传 character_name` 的检查放在 `login()`（查重）之前，若该长用户名已存在会返回 422 而非既有的 409「该用户名已被使用」 | 记录在案；对前端无影响（前端注册必带 `character_name`），如需保持 409 语义可在检查前先 `store` 查重，但会破坏「先查重再哈希」的现有优化边界，暂不做 |
| P2-3 | P2 | §2.2 | `maxLength={16}` 按 UTF-16 码元计数，Pydantic `Name` 的 `max_length=16` 按码点计数；含非 BMP 字符（emoji）时两侧上限略有出入 | 记录在案；服务端 `Name` 校验为最终兜底，返回 422 即可 |
| P2-4 | P2 | §2.3 | `Newcomer` 在 `#loading` 内对已登录用户也固定显示「注册新账号 / 已有账号，登录」两个主 CTA，文案与登录态不符（不阻塞入口可见） | 记录在案；可在 `account?.user` 时把主 CTA 换成「已登录：{username}，可直接重试加载」，不改变选择器 |
| P2-5 | P2 | §2.4 | `#guide` 按钮放在 `!indoor` 的 `.daybar` 分支（`Adventure.tsx:180-214`），进屋后无法从界面重开新手指引；`localStorage` 未看过引导时下次出屋才会再弹 | 记录在案；可接受（进屋不是新人主要阻塞点） |
| P2-6 | P2 | §2.3 / §4.2 | `Newcomer` 签名在 §2.3 代码块漏了 `onClose`，§4.2 才有 `onClose?` | v2 已统一为 §4.2 的签名（§2.3 同步补 `onClose?: () => void`） |

---

## 1. 背景与目标

线上 `https://aragonworld.online/` 当前有三个相互叠加的新人漏斗问题：

1. **入口被加载阻塞**。`apps/game-web/src/main.tsx:161-167` 在 `blocked || (!catalog && !sheet)` 时只渲染 `<Loading>`；「登录 / 注册」按钮 `#account` 却在 `main.tsx:168-186` 的 `catalog && profile` 分支里。`catalog`/`profile` 只有 `engine.init()` 跑完 49 个 GLB 后才通过 `load.ts:486-492` 的 `onReady` 设置。加载一失败（或慢），页面上只有错误文案和「重试 / 重新开始」，新用户没有任何注册入口，漏斗在第一步断裂。`AccountPanel` 同样挂在 `catalog && profile` 之下（`main.tsx:184-186`），即使按钮能点也打不开面板。
2. **首屏没有产品说明与玩法引导**。加载中只有 canvas 与一行「正在连接海风镇…」（`load.ts:65-74`）；失败后只有错误标题、详情与「重试」。页面没有解释「海风镇是什么、这里有玩家和 Agent、怎么开始、怎么注册」。
3. **注册时默认角色名被静默截断**。`backend/api.py:145-156` 的 `register()` 用
   `Profile(name=credentials.username[:16], ...)` 生成首个角色名。`Credentials.username` 允许 3–32 位（`backend/models.py:64-66`），而 `Name` 最长 16 字符（`backend/models.py:8-13`）。注册 `auditprobe_20261217`（19 位）返回 `characters[0].profile.name === "auditprobe_20261"`，末尾被无声砍掉，用户既未被告知也无法修改。

同时 `/api/auth/me` 在线上返回 `{"user":null,"guests":false}`（`backend/api.py:120-126`）：线上**没有**匿名试玩路径，未登录访问 `/api/tickets`、未登录 `PUT /api/profile` 都会 401（`backend/api.py:72-79`、`197-210`）。但界面上从未说明「必须注册」，游客模式是否开启对用户不可见。

**本方案的目标**（对应验收四条）：

1. 加载中、加载失败页面上始终存在可见且可点击的登录 / 注册入口，不依赖 `catalog`/`profile`；
2. 首屏（加载中 / 失败 / 就绪未入场）给出产品一句话说明、玩法 3 步提示；进入小镇后提供可关闭的新手引导；
3. 界面明确展示当前是否开启游客模式（`guests:false` 时明确写出「必须先注册并登录」；`guests:true` 时说明可匿名试玩；查询失败时如实写「正在确认 / 暂时无法确认」）；
4. 注册流程让用户自行填写显示名，并在用户名超过 16 字符时提示截断规则；服务端不再对超过 16 字符的用户名做静默截断（缺显示名时返回 422 并说明）。

---

## 2. 总体方案

### 2.1 前端首屏分层（`main.tsx`）

把「账号入口」与「场景就绪」解耦：

- **有效账号态（v2 新增，P1-1）**：`const session = snapshot.account ?? account`，类型 `Session | null`（`null` = `me()` 尚未返回或失败）。`main.tsx` 的 `account` 状态初值由 `{ user: null, guests: false }` 改为 `null`，并在 `onReady` 时写入 `ready.account ?? null`。**所有消费账号态的地方一律读 `session`**，不再直接读旧的 `account`：
  - `#account` 文案：`session?.user?.username ?? '登录 / 注册'`；
  - `#welcome` 条件：`!session?.user`（未知态也显示落地说明与注册入口）；
  - `save()` 未登录判断：`!session?.user && !session?.guests`（`session === null` 视为未登录，走「请先登录 / 注册」分支）；
  - `#enter` 点击：`if (!session?.user && !session?.guests) setAccountOpen('login')`；
  - `join()`：`admission(data, Boolean(session?.user))`、`connect(..., session?.user?.active, ...)`；
  - `AccountPanel` 的 `account` 传 `session`（类型允许 `null`，见 §2.2）。
  效果：加载失败（`onReady` 永不触发）时若 `me()` 已返回已登录用户，`#account` 与面板立即反映登录态；`me()` 失败时 `session === null`，任何地方都不会把它当成 `guests:false` 或「未登录」去做确定性断言（`save()` / `#enter` 的兜底行为是保守地要求登录，属可接受降级，文案上由 `#guest-status` 的 `unknown` 说明）。
- `#account` 按钮从 `catalog && profile` 分支移出，只要 `!sheet && room.phase === 'offline'` 就渲染（加载中、加载失败、加载完成未入场、角色工坊 / 素材库标签页均可见；这些时刻 `room.phase` 必为 `offline`）。
- `AccountPanel` 也从 `catalog && profile` 分支移出，改为 `{accountOpen && !sheet && <AccountPanel ... />}`。它的未登录分支（登录 / 注册表单）不依赖 `profile`；仅「使用当前造型创建新角色」表单需要 `profile`，因此把 `profile` 类型放宽为 `Profile | null` 并在该表单处做空值保护。
- `accountOpen` 从 `boolean` 改为 `false | 'login' | 'register'`，这样首屏的「注册」按钮可直接打开注册页签，登录按钮 / `#account` 打开登录页签。**注意 `main.tsx` 里 `setAccountOpen(true)` 实为 3 处**（`:118` `save()`、`:178` `#account`、`:215` `#enter`），全部改为 `setAccountOpen('login')`；`#newcomer-register` / `#welcome` 内的注册按钮走 `'register'`。
- 新增 `load.ts` 的 `LoadSnapshot.account: Session | null`：`bootStage` 里 `me()` 一返回（成功或失败）就写入 `account` 并 `flush()`，于是**即使 GLB 加载失败，首屏也能立刻知道 `guests` 与登录态**。成功时 `account = await me(...)`；**失败时保持 `account = undefined`、置 `accountFailed = true`，`buildSnapshot()` 输出 `account: account ?? null`，不再写 `{ user: null, guests: false }`**。`LoadReady.account` 同步改为 `Session | null`，`onReady` 传 `account: account ?? null`（v2 修正，不再伪造 `false`）。
- `Loading.tsx` 渲染 `#loading` 卡片时，在卡片内部追加 `<Newcomer id="newcomer" account={snapshot.account} ... />`（产品说明 + 3 步 + 游客模式状态 + 注册 / 登录按钮）；加载中与加载失败都会显示。
- `main.tsx` 在就绪且未入场（`catalog && profile && !blocked && mode === 'town' && room.phase === 'offline' && !session?.user && !welcomeClosed`）时渲染 `<Newcomer id="welcome" account={session} ... />` 作为落地说明卡；可关闭（`#welcome-close`，仅本会话状态）。`#newcomer` 与 `#welcome` 互斥，不会同时出现。
- `Adventure.tsx` 增加 `'guide'` 面板（新手指引 3 步），首次进入小镇（`localStorage['bay.guide.v1'] !== '1'`）自动展开一次；`daybar` 增加 `?` 按钮 `#guide`，可随时再次打开；点「我知道了」写 `localStorage` 关闭。

布局约束（v2 明确，P1-4）：`#account` 保持右上角（`.accountBtn`），`z-index` 提到 4，保证压在落地说明卡之上且始终可点；`#welcome` 卡片放左侧，**必须显式写 `position: fixed`（`.glass` 不含任何定位，不写会落在普通文档流被 `#view` 盖住）**：`#welcome.newcomer { position: fixed; left: 24px; top: 98px; width: min(322px, calc(100vw - 48px)); z-index: 3; max-height: calc(100dvh - 180px); overflow: auto; }`。`z-index` 层级：`header` 2 < `#welcome` 3（= `.journey`）< `#account` 4 < `.shade`（账号面板遮罩）6。与加载完成后的 `.journey`（`adventure.css:130-134` 同位置）**不同时存在**（`.journey` 只在入场后出现）；移动端（`max-width: 760px`）改为 `left: 10px; top: 122px; width: calc(100vw - 20px); max-height: calc(100dvh - 196px);`——**`top` 必须大于 `.accountBtn` 的 `top: 74px` + 按钮高度（约 44px）**，避免像 v1 写的 `top: 74px` 那样与右上角 `#account` 挤在同一行压住卡片标题；底部 `#enter`（`presence`，`bottom:10px`）不被遮挡。`#newcomer`（`#loading` 内）不需要 `position`，`.newcomer` 默认静态块即可。`#loading` 增加 `max-height: calc(100dvh - 24px); overflow: auto;` 并把 `max-width` 放宽到 `min(480px, calc(100vw - 32px))`，避免卡片内部 `#newcomer` 撑破小屏。

### 2.2 注册显示名全链路（用户可感知 + 可自行填写）

**服务端**（`backend/api.py` + `backend/models.py`）：

- 新增模型 `Registration(Credentials)`：在用户名、密码之外增加可选字段 `character_name: Name | None = None`（`Name` 即现有 1–16 字符、去首尾空白、禁控制字符的约束，`backend/models.py:8-13`）。`Credentials` 本身不动，`/api/auth/login` 仍只接受 `{username, password}`。
- `register()` 规则：
  1. 传了 `character_name` → 用它作为首个角色 `profile.name`（若存在 `bay_owner` 旧档案，则用 `model_copy(update={"name": character_name})` 覆盖名字，保留其造型）；
  2. 没传 `character_name` 且 `len(username) <= 16` → 与当前行为一致 `name = username`（所有现有 API 调用方、测试不受影响）；
  3. 没传 `character_name` 且 `len(username) > 16` → **不再静默截断**，返回 422 `{"detail": "用户名超过 16 个字符，请在 character_name 中填写 1–16 个字符的角色显示名"}`（无账号创建）。
- 校验顺序：先做显示名规则检查（纯内存判断），再进入 `login()` → `store.authenticate()`（先查重再哈希的现有优化保持不变，`backend/store.py:436-481`）。

**协议层**（`packages/protocol/index.ts`）：

- 新增 `export type Registration = Credentials & { character_name?: string }`；
- `signIn(data: Registration, register = false)` 放宽参数类型（登录时不会带 `character_name`，`request()` 原样序列化，字段缺省不发送）。其余导出不变。

**注册界面**（`apps/game-web/src/Account.tsx`）：

- `AccountPanel` 的 `account` 类型放宽为 `Session | null`（v2 修正，P1-2）：`const user = account?.user ?? null`；`#auth-guests` 的 `data-guests` 取 `account === null ? 'unknown' : account.guests ? 'true' : 'false'`（与 `#guest-status` 同一三态语义）。加载中 / `me()` 失败时传 `null`，不再用默认 `guests:false` 冒充「未开启游客模式」。
- `AccountPanel` 新增可选 prop `initial?: 'login' | 'register'`，`const [register, change] = useState(initial === 'register')`。
- 未登录分支的注册页签新增：
  - 受控用户名输入 `name="username"`（`onChange` 更新 `username` 状态）；
  - 注册模式下的必填「角色显示名」输入 `name="character_name" id="register-name" required maxLength={16}`，初值随用户名实时联动：用户未手改过显示名时始终等于 `username.slice(0, 16)`；
  - 当 `username.length > 16` 时显示提示 `#register-name-hint`（`<small className="name-hint">`）：
    `用户名有 {n} 个字符，超过 16 个字符的部分不会用于角色名；已填入前 16 个字符「{suggested}」，你可以改成喜欢的显示名。`
    用户一旦手动改过显示名（`nameEdited`）就停止自动覆盖，并保留提示（文案改为「角色显示名最多 16 个字符，当前使用你填写的名称」也可，简化为同一句）。
  - 提交时 `register` 分支构造 `{ username, password, character_name: trim || undefined }` 调 `signIn(body, true)`；登录分支仍只发 `{ username, password }`。
  - 切换 `#switch-auth` 进入注册页时，若用户尚未手改显示名则用当前用户名 `slice(0,16)` 初始化。
- 未登录分支顶部（登录 / 注册两种页签都显示）增加游客模式说明 `#auth-guests`（`<div className="guest-note" data-guests={state}>`，`state` 为 `'true' | 'false' | 'unknown'`）：
  - `false` →「当前未开启游客模式：必须先注册并登录，才能进入海风镇。」
  - `true` →「当前已开启游客模式：不注册也能匿名进入小镇体验；注册并登录后可保存角色、背包与进度。」
  - `unknown` →「正在确认游客模式…」
- `profile: Profile | null`：登录用户的「使用当前造型创建新角色」表单仅在 `profile` 非空时渲染，否则显示 `<small>角色造型加载完成后可在此创建新角色。</small>`。

### 2.3 游客模式与产品说明组件（新增 `Newcomer.tsx` + `newcomer.css`）

无状态组件 `Newcomer`，渲染内容与稳定选择器：

```tsx
export function Newcomer({ id, account, onLogin, onRegister, onClose }: {
  id: string                         // 'newcomer'（Loading 内）或 'welcome'（就绪落地卡）
  account: Session | null            // null = 尚未取到 / 获取失败
  onLogin: () => void
  onRegister: () => void
  onClose?: () => void               // 仅 'welcome' 落地卡传入
})
```

- `<section id={id} className="glass newcomer" data-guests={state}>`，其中 `state` 取 `account === null ? 'unknown' : account.guests ? 'true' : 'false'`。
- **产品一句话说明**：`海风镇是一个由真实玩家与自主 Agent 共同生活的小镇：逛街、打工、交友，也可以让 Agent 替你在这里生活。`
- **玩法 3 步**（`<ol id="newcomer-steps" className="steps">`，恒为 3 个 `<li>`）：
  1. **注册并登录** —— 用户名 3–32 位、密码至少 8 位；可自己填写 1–16 个字符的角色显示名。
  2. **进入小镇** —— 点击「进入小镇　→」，用 WASD / 方向键移动，按住 Shift 奔跑，空格挥手；点击地面可自动走过去。
  3. **开始生活** —— 试试「咖啡馆之约」、在「背包」接单打工、在「社交」加好友，或打开「Agent 中心」让角色自己生活。
- **游客模式状态**（`<p id="guest-status" data-guests={state}>`）：
  - `false`：「当前未开启游客模式：必须先注册并登录，才能进入小镇。」（线上现状，`guests:false`）
  - `true`：「当前已开启游客模式：不注册也能匿名进入小镇体验；注册并登录后可保存角色、背包与进度。」
  - `unknown`：「正在确认游客模式…（暂时无法获取账号状态时，请直接登录或注册）」
- **入口按钮**：`<button id="newcomer-register" className="active" onClick={onRegister}>注册新账号</button>` 与 `<button id="newcomer-login" onClick={onLogin}>已有账号，登录</button>`。
- 仅在就绪落地卡（`id === 'welcome'`）额外显示关闭按钮 `<button id="welcome-close" aria-label="关闭引导" onClick={onClose}>×</button>`（`onClose` 为可选 prop）。

### 2.4 新手引导（`Adventure.tsx`）

- 面板新增 `'guide'`：
  - 面板标题映射增加 `guide: '新手指引 · 三步上手'`（`Adventure.tsx:288-299` 的对象字面量）。
  - `.daybar` 增加按钮 `<button id="guide" aria-label="新手指引" onClick={() => toggle('guide')}>?</button>`（放在 `#deepseek` 之后；若未完成引导则带 `<sup>!</sup>`）。
  - 面板内容（`{panel === 'guide' && (...)}`，插在 `Adventure.tsx:315` 附近）：
    ```tsx
    <ol id="guide-steps" className="guideSteps">
      <li>
        <b>1 · 四处走走</b>
        <p>WASD / 方向键移动，Shift 奔跑，空格挥手；点击地面可自动走过去。</p>
        <button onClick={() => setPanel('map')}>打开地图与约见</button>
      </li>
      <li>
        <b>2 · 帮居民干活</b>
        <p>打开「背包」接一张配送单，送到邮局即可赚贝币。</p>
        <button onClick={() => setPanel('market')}>打开背包与工作</button>
      </li>
      <li>
        <b>3 · 认识大家</b>
        <p>「社交」加好友、组队；「附近」可以和 10 米内的居民说话。</p>
        <button onClick={() => setPanel('social')}>打开社交</button>
      </li>
    </ol>
    <p>仍以游客身份游玩？注册并登录后可保存角色、背包与手记。</p>
    <button id="guide-done" className="active" onClick={finishGuide}>我知道了</button>
    ```
  - 首次进入自动展开：在 `Adventure` 顶部定义
    ```ts
    const remembered = () => {
      try { return localStorage.getItem('bay.guide.v1') === '1' } catch { return true }
    }
    ```
    `const [guideDone, setGuideDone] = useState(remembered)`；`const [panel, setPanel] = useState(guideDone ? '' : 'guide')`。
    **关键坑**：`Adventure.tsx:122-124` 现有 `useEffect(() => { setPanel(p => p === 'agency' ? p : '') }, [indoor])` 在首次挂载也会执行，会把初始的 `'guide'` 清掉。必须加 `firstRender = useRef(true)`：首次执行只置 `false` 后 return，之后 `indoor` 变化才清面板。
    `finishGuide()`：`setGuideDone(true)` + `try { localStorage.setItem('bay.guide.v1', '1') } catch {}` + `setPanel('')`。
  - 关闭后 `#guide` 按钮仍保留，可随时再看；`localStorage` 更新后不再自动弹出。
  - 交互影响评估（已核对现有 e2e）：入场后各脚本紧接着点击 `#social` / `#market` / `#outing` / `#agent-center` / 「手记」/ `#daybook`，`toggle(tab)` 会直接切换到目标面板；`checks/outing.mjs` 的 `page.mouse.click(780, 525)`（1280 宽）与手机 `touchscreen.tap(245, 485)`（390×844）都落在 `.trip` 面板之外；`checks/live.mjs` 只按键不点面板。若实施后发现遮挡，兜底方案：不自动展开，只在 `#guide` 上加角标（改动仅限 `Adventure.tsx` 三行）。

### 2.5 关键代码路径（序列）

1. **页面加载**：`main.tsx` 挂载 → `createLoadSession().start()` → `bootStage()` 并发 `world` / `profile` / `me`。
2. `me()` 返回（成功或失败）→ `account` 写入（失败为 `undefined`）→ `buildSnapshot().account = account ?? null` → `flush()` → `Loading` 拿到的 `snapshot.account` 更新 → `#guest-status` 显示真实游客模式状态。
3. 此时无论 GLB 是否加载成功：`#account` 已渲染（按钮）；`#loading` 卡片内 `#newcomer` 已渲染（说明 + 3 步 + 状态 + 注册 / 登录按钮）。点击任一注册入口 → `setAccountOpen('register')` → `AccountPanel` 弹出（不依赖 `catalog`/`profile`）。
4. 注册提交：`signIn({username, password, character_name}, true)` → `POST /api/auth/register`。19 位用户名场景下，界面已提前展示截断提示并允许改名；服务端验证 `character_name` 后创建账号与首个角色（名字 = 用户填写值），成功返回后 `location.reload()`（现有 `Account.tsx:59` 行为）。
5. GLB 加载失败：`load.ts` `fail()` → `phase:'error'` → `Loading` 显示错误 + `#newcomer`；`#account`、`#newcomer-register`、`#newcomer-login` 均可点击；无需整页刷新即可打开注册面板。
6. 加载就绪并 `onReady`：`Loading` 卸载；`catalog && profile` 分支渲染，`#account` 依旧在（`room.phase === 'offline'`）；未登录用户额外渲染 `#welcome` 落地卡（说明 + 3 步 + 游客模式状态 + 注册 / 登录按钮），点 × 仅关闭本会话的卡片，不影响 `#enter` / `#account`。
7. 点击 `#enter`：若 `!session?.user && !session?.guests`（`session = snapshot.account ?? account`，`null` 视为未登录）打开 `AccountPanel`（`initial='login'`），面板内同样显示 `#auth-guests` 三态游客模式说明；若 `guests:true` 则走现有 `joining` 表单。
8. 入场后 `Adventure` 挂载：`#panel` 初值 `'guide'`（首次浏览器），显示 3 步引导；用户点任意动作按钮进入对应面板，或点「我知道了」写 `localStorage`。

---

## 3. 文件 / 模块变更清单

| 文件 | 动作 | 说明 |
|---|---|---|
| `backend/models.py` | 修改 | `Credentials` 后新增 `Registration(Credentials)`（`character_name: Name \| None = None`）；可加 `NAME_MAX = 16` 常量（仅用于可读性，不改 `Name` 约束）。 |
| `backend/api.py` | 修改 | 导入 `Registration`；`register()` 改为接收 `Registration`，实现「传了用传的 / ≤16 用用户名 / >16 且未传 → 422」；`bay_owner` 档案时用 `model_copy(update={'name': ...})`；其他路由不动。 |
| `packages/protocol/index.ts` | 修改 | 新增 `export type Registration = Credentials & { character_name?: string }`；`signIn` 参数类型改为 `Registration`。 |
| `apps/game-web/src/load.ts` | 修改 | `LoadSnapshot` 增加 `account: Session \| null`；`IDLE_SNAPSHOT` 增加 `account: null`；`buildSnapshot()` 输出 `account: account ?? null`；`accountTask` 失败时 `account = undefined; accountFailed = true`（**不再写 `{ user: null, guests: false }`**）；`accountTask` 成功/失败后 `if (!disposed) flush()`；`LoadReady.account` 同步改为 `Session \| null`，`onReady` 传 `account: account ?? null`（v2，P1-1）。 |
| `apps/game-web/src/Loading.tsx` | 修改 | props 增加 `onLogin` / `onRegister`；在 `#loading` 卡片底部渲染 `<Newcomer id="newcomer" account={snapshot.account} ... />`；不删除 `#retry` / `#restart` / `.load-error` / `data-*` 选择器。 |
| `apps/game-web/src/Newcomer.tsx` | 新建 | 产品一句话 + 3 步玩法 + `#guest-status` + `#newcomer-register` / `#newcomer-login` + 可选 `#welcome-close`；Props 见 §4.2（含 `onClose?`）。 |
| `apps/game-web/src/newcomer.css` | 新建 | `.newcomer` 默认静态块（`#loading` 内用，分隔线样式）；**`#welcome.newcomer { position: fixed; left: 24px; top: 98px; width: min(322px, calc(100vw - 48px)); z-index: 3; max-height: calc(100dvh - 180px); overflow: auto; }`**；`.guest-status[data-guests=...]` 三态配色（含 `unknown` 中性色）、`.steps`、`.newcomer-actions`、760px 媒体查询（`left: 10px; top: 122px; width: calc(100vw - 20px); max-height: calc(100dvh - 196px);`，v2 修正 P1-4）。 |
| `apps/game-web/src/Account.tsx` | 修改 | `account: Session \| null`（`user = account?.user ?? null`）；`profile: Profile \| null`；新增 `initial?: 'login' \| 'register'`；注册页签增加 `#register-name` 受控输入与 `#register-name-hint` 截断提示；`#auth-guests` 游客模式说明（`data-guests` 三态 `'true' \| 'false' \| 'unknown'`）；提交 `signIn` 时注册带 `character_name`；`#switch-auth` 初始化显示名；登录用户创建角色表单加 `profile` 空值保护。 |
| `apps/game-web/src/account.css` | 修改 | `.accountBox .name-hint`（`color:#2c6d63; font-size:12px; letter-spacing:0; font-weight:500; margin:-10px 0 14px; display:block;`）、`.accountBox .guest-note`（`color:#2c6d63; background:#e7f0ec; border-radius:10px; padding:8px 10px; font-size:12px; margin:0 0 12px;`）、`.guest-note[data-guests='false']`（`background:#ffe1dc; color:#983b2b;`）、`.guest-note[data-guests='unknown']`（`background:#f0efe6; color:#6b6a55;`）；`.accountBtn` 的 `z-index` 由 3 提到 4。 |
| `apps/game-web/src/main.tsx` | 修改 | 新增 `const session = snapshot.account ?? account`（`Session \| null`）；`account` 状态初值改 `null`，`onReady` 写 `ready.account ?? null`；`#account` 文案、`#welcome` 条件、`save()`、`#enter`、`join()` 全部读 `session`（v2，P1-1）；`accountOpen: false \| 'login' \| 'register'`；`#account` 移出 `catalog && profile`（条件 `!sheet && room.phase === 'offline'`）；`AccountPanel` 移出并传 `profile={profile}`、`account={session}`、`initial`；`Loading` 传 `onLogin` / `onRegister`；新增 `welcomeClosed` 状态与 `#welcome` 的 `<Newcomer>` 渲染（`catalog && profile && !blocked && mode === 'town' && room.phase === 'offline' && !session?.user && !welcomeClosed`）；**`setAccountOpen(true)` 共 3 处（`:118` / `:178` / `:215`）全部改为 `setAccountOpen('login')`**（v2，P1-3）。 |
| `apps/game-web/src/Adventure.tsx` | 修改 | 新增 `'guide'` 面板、`#guide` 按钮、`#guide-steps` 内容、`#guide-done`、首次自动展开（含 `useRef` 跳过首次 `indoor` effect 的修正）、`localStorage['bay.guide.v1']`。 |
| `apps/game-web/src/style.css` | 修改 | `#loading` 改 `min-width: 300px; max-width: min(480px, calc(100vw - 32px)); max-height: calc(100dvh - 24px); overflow: auto;`；可微调 `.accountBtn` 移动端位置避免与 `#welcome` 重叠。 |
| `apps/game-web/src/adventure.css` | 修改 | `.daybar #guide`、`.guideSteps`（`list-style:none; padding:0; display:grid; gap:6px; margin:8px 0;`）、`.guideSteps li`（浅底圆角卡片）、`.guideSteps b`（主题色）。 |
| `checks/test_api.py` | 修改 | 新增 `test_register_character_name`：19 位用户名无 `character_name` → 422 且无账号；带 `character_name="海风新人"` → 201 且 `characters[0].profile.name == "海风新人"`；≤16 位用户名无 `character_name` → 201 且 `name == username`；`character_name` 17 字 → 422；`/api/auth/login` 仍接受 `{username, password}`。 |
| `checks/newcomer.mjs` | 新建 | 浏览器端验收：加载失败时入口可见可点 + 注册 19 位用户名流程（提示 + 自填显示名）；就绪落地卡有说明 / 3 步 / 游客状态；`BAY_GUESTS=0` 与 `=1` 两种文案；`#enter` 不被遮挡；**`me()` 失败时 `#guest-status` / `#auth-guests` 为 `unknown`（不谎报），以及已登录用户加载失败后 `#account` 仍显示用户名（v2，P1-5）**。 |
| `package.json` | 修改 | 增加脚本 `"test:newcomer": "node checks/newcomer.mjs"`。 |
| `checks/新手引导.md` | 新建（可选） | 验收记录（命令与结果），与 `checks/首页加载.md` 同格式。 |
| `README.md` | 修改 | 注册说明补充「用户名超过 16 位时需填写 1–16 字符的角色显示名」；说明界面会显示游客模式是否开启（线上未开启，需注册）。 |

> 约束自检：`engine.ts`（实测 **753 行**，v2 更正）不在修改范围；`main.tsx` 273 → 约 310 行，`Account.tsx` 185 → 约 250 行，`Adventure.tsx` 586 → 约 650 行，均在 `CLAUDE.md` 的 800 行硬阈值内；`load.ts` 581 → 约 585 行。

---

## 4. 接口与组件签名设计

### 4.1 HTTP 接口

| 接口 | 请求 | 响应 | 变化 |
|---|---|---|---|
| `POST /api/auth/register` | `{"username": "3–32 位字母/数字/下划线", "password": "8–128 位", "character_name": "可选，1–16 字符，去首尾空白"}` | 201 `User`（含 `characters[0].profile.name`） | **新增可选字段 `character_name`**。用户名 >16 且未传 `character_name` → 422 `{"detail":"用户名超过 16 个字符，请在 character_name 中填写 1–16 个字符的角色显示名"}`；其余 409 / 422 文案不变。 |
| `POST /api/auth/login` | `{"username", "password"}`（不接受额外字段，`extra=forbid` 保持不变） | 200 `User` | 无变化。 |
| `GET /api/auth/me` | — | `{"user": User \| null, "guests": boolean}` | 无变化；界面用它的 `guests` 显示游客模式状态。 |

`service` 端 `register()` 伪代码（精确实现顺序，行级可照抄）：

```python
NAME_LIMIT = 16

@router.post("/auth/register", status_code=201)
def register(req: Request, response: Response, credentials: Registration):
    chosen = credentials.character_name
    if chosen is None and len(credentials.username) > NAME_LIMIT:
        raise HTTPException(
            422,
            "用户名超过 16 个字符，请在 character_name 中填写 1–16 个字符的角色显示名",
        )
    owner = req.cookies.get("bay_owner")
    profile = req.app.state.store.get(owner) if owner else None
    if not profile:
        profile = Profile(
            name=chosen or credentials.username,
            id="Leo",
            style=req.app.state.data["styles"]["presets"]["Leo"],
        )
    elif chosen:
        profile = profile.model_copy(update={"name": chosen})
    account = login(req, response, credentials, profile)
    response.delete_cookie("bay_owner")
    return account
```

> 说明：`login()` 只读 `credentials.username` / `credentials.password`，`Registration` 继承自 `Credentials` 可直接传入。`Name` 的 `strip_whitespace=True` 会处理 `"  海风  "` → `"海风"`；`character_name: "   "` 会因 `min_length=1` 触发 422（通用 422 文案）。若 `credentials.character_name` 长度 17 也走 Pydantic 422。前端构造 body 时对空字符串置 `undefined`，避免发送 `""`。

### 4.2 类型与前端组件签名

`packages/protocol/index.ts`：

```ts
export type Credentials = { username: string; password: string }
export type Registration = Credentials & { character_name?: string }
export const signIn = (data: Registration, register = false) =>
  request<User>('auth/' + (register ? 'register' : 'login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    timeout: AUTH_TIMEOUT,
  })
```

`apps/game-web/src/load.ts`：

```ts
export type LoadSnapshot = {
  phase: LoadPhase
  label: string
  loaded: number
  total: number
  bytesDone: number
  bytesTotal: number
  elapsedMs: number
  slow: boolean
  account: Session | null   // 新增：null = 尚未取到 / me() 失败
  error?: LoadFailure
}
```

> 配套改动（v2，P1-1）：`LoadReady.account` 由 `Session` 改为 `Session | null`，`onReady` 传 `account: account ?? null`；不再在失败时回退 `{ user: null, guests: false }`。

`apps/game-web/src/Loading.tsx`：

```tsx
export function Loading({
  snapshot,
  onRetry,
  onRestart,
  onLogin,
  onRegister,
}: {
  snapshot: LoadSnapshot
  onRetry: () => void
  onRestart: () => void
  onLogin: () => void
  onRegister: () => void
}) { ... }
```

`apps/game-web/src/Newcomer.tsx`：

```tsx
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
}) { ... }
```

`apps/game-web/src/Account.tsx`：

```tsx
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
}) { ... }
```

### 4.3 稳定选择器（供 e2e 与验收使用）

| 选择器 | 出现条件 | 用途 |
|---|---|---|
| `#account` | `!sheet && room.phase === 'offline'`（含加载中 / 失败 / 就绪） | 始终可见的登录 / 注册入口；已登录显示用户名 |
| `#loading[data-phase]`、`#retry`、`#restart`、`.load-error` | 加载中 / 错误（保持不变） | 现有 `checks/loading.mjs` 契约 |
| `#newcomer`（位于 `#loading` 内） | 加载中 / 加载失败 | `#newcomer-steps`（3 个 `li`）、`#guest-status`、`#newcomer-register`、`#newcomer-login` |
| `#welcome`（就绪落地卡） | `catalog && profile && !blocked && mode==='town' && room.phase==='offline' && !session?.user && !welcomeClosed`（`session = snapshot.account ?? account`） | 同上内部按钮 id 相同（与 `#newcomer` 互斥），另有 `#welcome-close` |
| `#guest-status` / `#auth-guests` | 首屏 / 账号面板 | `data-guests` = `'true' \| 'false' \| 'unknown'`（**两处统一三态**，v2）；`#guest-status` 的 `unknown` = 账号态未取到 / `me()` 失败 |
| `#register-name`、`#register-name-hint` | 注册页签 | 显示名输入与截断提示 |
| `#switch-auth`、`[name=username]`、`[name=password]`、`.accountBox form button` | 账号面板（保持不变） | 现有 e2e 契约 |
| `#guide`、`#guide-steps`、`#guide-done` | 入场后 `Adventure` | 新手引导入口与面板 |

---

## 5. 数据模型

- **数据库**：无 schema 变更（`users` / `characters` / `sessions` / `profiles` 表结构不动）。首个角色仍然以 `characters.payload` 存 `Profile` JSON；`Profile.name` 继续受 `Name`（1–16 字符、strip、禁控制字符）约束。
- **注册请求体内存形状**：

```ts
{ username: string; password: string; character_name?: string }
```

- **`LoadSnapshot`（新增一个字段）**：

```ts
account: Session | null      // { user: User|null, guests: boolean } | null
```

- **`AccountPanel` 本地状态**：`register: boolean`、`username: string`、`characterName: string`、`nameEdited: boolean`（均为组件内 `useState`，不持久化）。
- **`Adventure` 本地状态**：`guideDone: boolean`（初值来自 `localStorage['bay.guide.v1']`）、`panel: string`（首次未完成引导时为 `'guide'`）。
- **`main.tsx` 本地状态**：`accountOpen: false | 'login' | 'register'`、`welcomeClosed: boolean`（仅会话内，不写 `localStorage`，刷新后未登录用户仍能看到落地说明）、`account: Session | null`（初值 `null`；`session = snapshot.account ?? account` 为唯一有效账号态，见 §2.1）。
- **浏览器存储**：仅新增 `localStorage['bay.guide.v1'] = '1'` 一个键（「已看过新手引导」）；读写包 `try/catch` 防止隐私模式抛错。不存储用户输入的用户名 / 密码 / 显示名。

---

## 6. 实施顺序（每一步可独立验证）

1. **`backend/models.py`**：加 `Registration`（以及可选 `NAME_MAX = 16`）。
2. **`backend/api.py`**：改 `register()`；写 `checks/test_api.py::test_register_character_name`；跑 `npm run test:api`（或 `python -m unittest checks.test_api`）确认新增用例与既有全部用例绿。
3. **`packages/protocol/index.ts`**：加 `Registration`，放宽 `signIn` 类型；`npm run typecheck` 应仍通过（此时未改调用方）。
4. **`load.ts`**：`LoadSnapshot.account` + `accountTask` 失败语义（**失败时保持 `undefined` / 快照 `null`，不再回退 `{user:null,guests:false}`**）+ `flush()` 提前发射 + `LoadReady.account: Session | null`。检查无其他调用方依赖 `LoadSnapshot` 穷尽字段（只有 `main.tsx`、`Loading.tsx`；`checks/loading.mjs` 只读 DOM）。
5. **`Newcomer.tsx` + `newcomer.css`**：新组件（先独立完成文案、三态、按钮、`#welcome.newcomer` 的 `position:fixed` 定位与 z-index；`#loading` 内保持静态块）。
6. **`Loading.tsx`**：接入 `Newcomer` 与新 props；保持所有现有 DOM 选择器不变。
7. **`Account.tsx` + `account.css`**：`account: Session | null`、`profile: Profile | null`、`initial`、注册显示名、截断提示、游客提示三态。
8. **`main.tsx`**：引入 `session = snapshot.account ?? account` 并替换所有账号态读取点（`#account` 文案、`#welcome` 条件、`save()`、`#enter`、`join()`）；`account` 状态初值 `null`，`onReady` 写 `ready.account ?? null`；提升 `#account` 与 `AccountPanel`、`accountOpen` 三态、`Loading` 传参、`#welcome` 落地卡、**三处 `setAccountOpen(true)` 改 `'login'`**。
9. **`Adventure.tsx` + `adventure.css`**：`'guide'` 面板 + 首次自动展开（含 `useRef` 修正 `indoor` effect）+ `#guide` 按钮。
10. **`checks/newcomer.mjs` + `package.json` + `README.md` + `checks/新手引导.md`**：验收脚本与文档（含 v2 新增的 `unknown` 与「已登录加载失败仍显用户名」场景）。
11. **回归验证**：见 §7。

---

## 7. 测试与验收标准

### 7.1 后端单测（`checks/test_api.py` 新增）

```python
def test_register_character_name(self):
    import secrets
    c = self.client
    long_name = "auditprobe_20261217"          # 19 位
    pw = secrets.token_hex(16)
    # 1) 长用户名、未提供显示名：不得静默截断，必须 422 且不建账号
    res = c.post("/api/auth/register", json={"username": long_name, "password": pw})
    self.assertEqual(res.status_code, 422)
    self.assertIn("character_name", res.json()["detail"])
    # 2) 长用户名 + 自填显示名：201，角色名就是用户填写的值
    res = c.post("/api/auth/register", json={
        "username": long_name, "password": pw, "character_name": "海风新人",
    })
    self.assertEqual(res.status_code, 201)
    account = res.json()
    self.assertEqual(account["characters"][0]["profile"]["name"], "海风新人")
    # 3) 已有登录会话可直接访问 /api/profile 得到同一名字（与现有契约一致）
    self.assertEqual(c.get("/api/profile").json()["name"], "海风新人")
    # 4) 17 字符显示名无效
    c.post("/api/auth/logout")
    res = c.post("/api/auth/register", json={
        "username": "short_user", "password": pw, "character_name": "x" * 17,
    })
    self.assertEqual(res.status_code, 422)
    # 5) ≤16 位用户名不传 character_name：兼容原行为
    res = c.post("/api/auth/register", json={"username": "short_user", "password": pw})
    self.assertEqual(res.status_code, 201)
    self.assertEqual(res.json()["characters"][0]["profile"]["name"], "short_user")
    # 6) 登录仍只接受 {username, password}
    self.assertEqual(c.post("/api/auth/logout").status_code, 200)
    login = c.post("/api/auth/login", json={"username": "short_user", "password": pw})
    self.assertEqual(login.status_code, 200)
```

同时确认既有全部测试（`test_accounts_and_roles`、`test_duplicate_register_skips_hash`、`test_auth_server_timing` 等）不改断言即通过；它们注册的用户名均 ≤16 位（`traveler`、`operator`、`resident`、`twice`、`timed`、`ghost_user`、`legacy` 等）。

命令：`npm run test:api`（= `python -m unittest discover -s checks -p test*.py`）。

### 7.2 类型检查与构建

- `npm run typecheck`：0 错误（重点验证 `LoadSnapshot.account` 的新字段、`AccountPanel` 的 `profile: Profile | null`、`Registration` 类型兼容）。
- `npm run build:game`（或 `npm run build`）：产出成功；`checks/admin-chunks.mjs` 等现有构建检查不受影响。

### 7.3 新增浏览器验收（`checks/newcomer.mjs`）

脚本自带两段本地服务（仿 `checks/auth-timeout.mjs:12-38` 的 `preview.py --port 0 --no-browser --stop-on-eof` 起服方式）：

- **环境 A：`BAY_GUESTS=0`**（模拟线上 `guests:false`）：
  1. **加载失败仍有入口**：`page.route('**/*.glb*', route => route.abort())`（或对首个 GLB 永久 abort）→ 等 `#loading[data-phase="error"]` → 断言：
     - `await page.locator('#account').isVisible()` 且 `isEnabled()`；
     - `await page.locator('#newcomer').isVisible()`；
     - `#newcomer-steps li` 数量 === 3；
     - `#guest-status` 的 `data-guests === 'false'`，文本包含「未开启游客模式」且包含「必须注册」；
     - 点击 `#newcomer-register` → `.accountBox` 可见且当前为注册页签（`#register-name` 可见）。
  2. **19 位用户名注册不静默截断（界面路径）**：在注册表单填 `username = auditprobe_20261217`、`password = <随机 16 位>`；断言：
     - `await page.inputValue('#register-name') === 'auditprobe_20261'`（自动建议前 16 位）；
     - `#register-name-hint` 可见，文本含「16」与「已填入前 16 个字符」；
     - `page.fill('#register-name', '海风新人')` 后提交注册表单（`.accountBox form button`），等页面 reload（`waitForLoadState('domcontentloaded')`）；
     - `const me = await page.request.get(base + 'api/auth/me')` 断言 `me.user.username === 'auditprobe_20261217'` 且 `me.user.characters[0].profile.name === '海风新人'`；
     - 重新等待错误态后 `#account` 文本为 `auditprobe_20261217`。
  3. **就绪落地卡**（新开干净 context，不拦 GLB，`BAY_GUESTS=0`）：等 `window.bay.state.ready` → 断言 `#account` 可见可点、`#welcome` 可见（产品一句话 + 3 个步骤 + `#guest-status[data-guests="false"]`）；点击 `#welcome-close` 后 `#welcome` 消失且 `#enter` 仍可点（`#enter` 被点击后打开 `.accountBox`，验证游客关闭时强制注册路径）。
  4. **账号面板游客提示**：点击 `#account` → `#auth-guests[data-guests="false"]` 文本包含「未开启游客模式」。
  5. **账号态未知不谎报（v2 新增，P1-5）**：新开干净 context，`page.route('**/api/auth/me', route => route.abort())` → 等 `#loading` 出现（加载中即可断言）→ `#guest-status` 的 `data-guests === 'unknown'` 且文本含「正在确认游客模式」；点击 `#newcomer-login` 打开 `.accountBox` → `#auth-guests` 的 `data-guests === 'unknown'`（不得是 `'false'`）。
  6. **已登录用户加载失败仍显示登录态（v2 新增，P1-5）**：新开 context，先 `request.post(base + 'api/auth/register', {username:'newcomer_probe', password:<16位>})` 建立会话，再对全部 GLB `abort()` → 等 `#loading[data-phase="error"]` → `#account` 文本为 `newcomer_probe`（不是「登录 / 注册」）；点击 `#account` → `.accountBox` 显示「newcomer_probe 的角色」（已登录视图，非登录表单）。此场景验证 `session = snapshot.account ?? account` 生效。

- **环境 B：`BAY_GUESTS=1`**（本地默认开启游客）：
  - 就绪后 `#welcome #guest-status[data-guests="true"]` 文本包含「已开启游客模式」；`#enter` 进入 `joining` 表单（`#join` 出现），游客路径保持可用。

- **回归**：`checks/loading.mjs`（错误文案、`#loading` 文本、`#retry` 断点续传、`#loading` 选择器）、`checks/auth-timeout.mjs`（`#account` → `.accountBox` → `[name=username]`/`[name=password]`/`.accountBox form button` → `#account-status`）、`checks/test.mjs`、`checks/live.mjs`、`checks/outing.mjs`、`checks/social.mjs`、`checks/economy.mjs`、`checks/home.mjs`、`checks/autonomy.mjs`、`checks/split.mjs` 全部重新执行。

  > 已核对：`checks/loading.mjs:40-47` 的文本断言不包含本方案新增的任何禁用词（不得在 `#loading` 文案里出现「Python 服务未启动」「Failed to fetch」）；`auth-timeout.mjs` / `split.mjs` 使用的 `.accountBox form button` 在未登录时仍唯一（新增的显示名字段只是 `<input>`，不新增按钮；游客提示用 `<div>` 而非 `<form>`）；注册用户名全部 ≤16 位，无 `character_name` 也给 201。
  >
  > 另需注意：`checks/split.mjs:50-55` 通过 `#switch-auth` 切到注册后只用 `.accountBox form button` 提交，显示名会自动带入 `traveler`（≤16），无需改脚本。`checks/newcomer.mjs` 命令：`node checks/newcomer.mjs`（或 `npm run test:newcomer`）。

### 7.4 验收标准逐条对照

| 验收项 | 实现证据 | 验证方式 |
|---|---|---|
| 加载失败时仍能看到并可点击登录 / 注册入口 | `#account` 移出 `catalog && profile`（仅依赖 `!sheet && room.phase === 'offline'`）；`#loading` 内 `#newcomer` 提供 `#newcomer-register` / `#newcomer-login`；`AccountPanel` 提到条件外且 `profile` 可空 | `checks/newcomer.mjs` 场景 A.1：GLB 全失败时 `#account` 可见可用、`#newcomer-register` 点击后 `.accountBox` 出现 |
| 页面有产品说明与玩法引导 | `Newcomer` 的一句话说明 + 3 个 `<ol>` 步骤（`#loading`/`#welcome` 两处）；入场后 `Adventure` 的 `#guide` 面板 + 首次自动展开 | 场景 A.1/A.3 断言 `#newcomer-steps li`/`#guide-steps li` 数量 3 与文案；`checks/newcomer.mjs` 进入小镇后检查 `#guide-steps` |
| 游客模式是否开启对用户清晰可见 | `LoadSnapshot.account` 让 `me()` 结果在加载失败时也可用；`#guest-status[data-guests]` 与 `#auth-guests[data-guests]` 统一三态文案（含 `unknown`）；`session = snapshot.account ?? account` | 场景 A（`BAY_GUESTS=0` →「未开启游客模式：必须先注册并登录」）、场景 B（`=1` →「已开启游客模式」）断言 `data-guests` 与文本；场景 A.5 断言 `me()` 失败时为 `unknown` 且不显示 `false` 文案；场景 A.6 断言已登录用户加载失败后 `#account` 仍为用户名 |
| 注册 19 位用户名时不再静默截断角色名（用户可感知或自行填写） | 前端注册页 `#register-name` 可编辑 + `#register-name-hint` 明确提示前 16 位；服务端 `Registration.character_name` 生效，未传且 >16 → 422 明确文案；`Profile.name` 仍是用户填写的值 | 场景 A.2：19 位用户名注册前看到提示、填写「海风新人」后 `profile.name === '海风新人'`；`test_register_character_name` 验证 422 / 201 路径 |

---

## 8. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| 新增 `#welcome` 卡片或 `#guide` 面板遮挡现有 e2e 点击（如 `#enter`、`#account`、`#outing`、画布坐标点击） | 现有回归失败 | `#welcome` 仅在 `offline && !session?.user` 时显示在左侧，与 `.journey` 互斥；**必须显式 `position: fixed; z-index: 3` 且移动端 `top:122px` 避开 `.accountBtn`（§2.1 P1-4）**；`#account` 提到 `z-index:4`；`#guide` 面板沿用既有 `.trip` 布局，已有 `checks/outing.mjs` 的坐标点击经核对在面板外；若实施中仍遮挡，按 §2.4 兜底改为不自动展开仅保留 `#guide` 按钮。回归时逐脚本实跑确认。 |
| `checks/loading.mjs` 对 `#loading` 文本与尺寸有断言 | 加载验收失败 | `#loading` 所有 `data-*`、`#retry`、`#restart`、`.load-error strong` 不变；新增文案不含断言禁词；`#loading` 加 `max-height` 防止小屏溢出。实跑 `node checks/loading.mjs` 验证。 |
| 服务端「用户名 >16 且未传 `character_name` 返回 422」对第三方 API 调用方是行为变更 | 已有外部脚本可能失败 | 仓库内所有注册调用用户名均 ≤16 位（已逐文件核对 `checks/`、`examples/`）；在 `README.md` 注册说明与接口表补充该字段与 422 规则；前端注册始终带 `character_name`，用户无感知。需要更宽松兼容时，可改为在兼容期内回退 `username[:16]` 并在响应体加 `name_truncated: true`，但**默认方案选 422**以确保「绝不静默截断」。 |
| 注册请求新增可选字段在 `extra="forbid"` + `strict=True` 下被拒绝 | 注册全部 422 | 新字段定义在 `Registration` 模型并配 Pydantic 默认 `None`；前端对空显示名发送时省略键（`undefined` 被 JSON 序列化丢弃）。单测覆盖「带 / 不带 / 空串 / 17 字」四种输入。 |
| `me()` 失败时前端把 `guests` 误报为 `false` | 文案对用户不实（本地游客模式被说成必须注册） | `load.ts` 失败时保持 `account = undefined`，快照 `account: null`，`LoadReady.account` 也为 `null`（**`onReady` 不再回退 `{user:null,guests:false}`，v2 P1-1**）；`Newcomer` 显示 `data-guests="unknown"` 的「正在确认游客模式…」；`AccountPanel` 的 `#auth-guests` 同为 `unknown`（P1-2）；只有真实拿到 `guests` 才显示 true/false。场景 A.5 验收。 |
| 加载中 / 失败时已登录用户的账号态丢失 | `#account` 永远显示「登录 / 注册」，点开面板是未登录表单 | `session = snapshot.account ?? account` 为唯一有效账号态（§2.1 P1-1）；`account` 初值 `null`，`onReady` 写 `ready.account ?? null`；场景 A.6 验收。 |
| `Adventure` 现有的 `indoor` effect 首次运行会清掉 `'guide'` 面板 | 引导不自动出现 | 方案明确用 `useRef` 跳过首次执行（§2.4），并在验收中检查首次入场 `#guide-steps` 可见。 |
| `localStorage` 在隐私模式 / 禁用时抛异常 | 代码报错导致页面异常 | 读写全部包 `try/catch`；读失败时 `remembered()` 返回 `true`（不自动弹，仍可手动点 `#guide`）。 |
| `#account` 在加载中提前出现，账号态尚未取到 | 短暂显示「登录 / 注册」而非已登录用户名 | `me()` 一返回就经 `LoadSnapshot.account` 更新；`session === null` 时 `#account` 显示「登录 / 注册」，点击打开面板后若已登录会显示角色列表（`account: Session \| null`）。 |
| `AccountPanel` 在 `profile === null` 时访问 `{ ...profile, name }` 崩溃 | 加载中打开账号面板白屏 | 类型改为 `Profile | null`，创建角色表单用 `{profile && (...)}` 包裹并在缺失时显示占位 `<small>`；`npm run typecheck` 保证穷尽。 |
| 自动建议显示名对用户已手填的值造成覆盖 | 用户改名被冲掉 | `nameEdited` 标志：一旦用户手动编辑显示名，用户名变化不再覆盖；`#switch-auth` 仅在未编辑时初始化。 |
| 新组件 / 新样式使 `main.tsx` 超过 800 行阈值 | 违反 `CLAUDE.md` 规范 | 把首屏说明独立成 `Newcomer.tsx`，样式独立 `newcomer.css`；预估 `main.tsx` 约 300 行、`Account.tsx` 约 250 行、`Adventure.tsx` 约 650 行，均远低于上限；`engine.ts` 不触碰（`checks/test.mjs:21-22` 有硬断言）。 |

---

## 9. 上线与验收注意事项

- 本次无数据库迁移、无 nginx / 素材变更；部署时只需重建前端镜像（`deploy/compose.yml` 的 `play` 服务）与重启 `api` 服务（后端 `models.py` / `api.py` 改动）。
- 线上复核（部署后）：
  1. `curl -s https://aragonworld.online/api/auth/me` 确认返回 `guests:false`，浏览器首屏 `#guest-status[data-guests="false"]` 文案含「未开启游客模式：必须先注册并登录」；
  2. 断网 / 拦 GLB 打开首屏，确认 `#account` 与 `#newcomer-register` 可见可点，能打开注册面板并完成注册；
  3. `curl -X POST https://aragonworld.online/api/auth/register -H 'Content-Type: application/json' -d '{"username":"auditprobe_20261217","password":"<16+ 位>"}'` 应返回 422 且 detail 提到 `character_name`；带 `"character_name":"海风新人"` 应返回 201 且 `characters[0].profile.name == "海风新人"`；
  4. 界面注册 19 位用户名时 `#register-name` 预填前 16 位、提示 `#register-name-hint` 可见，可改为任意 1–16 字符显示名后注册成功。
- 若线上后续把 `BAY_GUESTS` 打开，界面无需改代码即可自动切到「已开启游客模式」文案（`guests` 来自 `/api/auth/me`）。
- 文档同步：`README.md` 注册说明与接口表补充 `character_name`；`checks/新手引导.md` 记录本机验收命令与结果；`CLAUDE.md` 无需改动（无新约定）。

---

## 评审结论

**有条件通过（Approved with conditions）** —— 评审版本 v2（2026-12-17）

方案方向正确、切中四条验收要求，且对现有 `load.ts` / `Account.tsx` / `Adventure.tsx` 的改动路径经逐文件核对可行：`Registration(Credentials)` 在 Pydantic v2 `strict=True` 下实测可接受缺省 `character_name`、可剥离空白、17 字与纯空白会被拒；现有注册调用方用户名均 ≤16 位，422 规则不会打断既有测试与脚本；`#guide` 面板的 `useRef` 修正也与 `Adventure.tsx:122-124` 的实际 effect 行为吻合。P0 问题为零；P1-1～P1-5 已在正文修订（有效账号态贯穿、`AccountPanel` 的 `account: Session | null` 与三态 `#auth-guests`、三处 `setAccountOpen(true)`、`#welcome` 的 `position: fixed` 与移动端 `top: 122px` 避开 `.accountBtn`、`checks/newcomer.mjs` 新增 `unknown` 与「已登录加载失败仍显用户名」两个场景）。

### 尚需满足的条件（不阻塞实施，但须在验收中确认）

1. 实施时按 §2.1 用 `session = snapshot.account ?? account` 替换 `main.tsx` 中全部账号态读取点，并在 `node checks/newcomer.mjs` 场景 A.5 / A.6 实测通过；
2. `#welcome` 落地卡在 390×844 与 1440×900 两个视口下截图确认：不与 `#account`、`#enter` 重叠，且 `position: fixed; z-index: 3` 生效；
3. 回归脚本（`checks/loading.mjs`、`checks/auth-timeout.mjs`、`checks/split.mjs`、`checks/outing.mjs`、`checks/social.mjs`、`checks/economy.mjs`、`checks/home.mjs`、`checks/autonomy.mjs`）全部重跑通过——特别是 `#guide` 首次自动展开不得挡住既有坐标点击（若确有遮挡，按 §2.4 兜底改为不自动展开、仅保留 `#guide` 按钮）。

### P2 记录在案（不阻塞批准）

P2-1～P2-6 见文首「评审记录」：行号引用偏差（`#account` 实为 `main.tsx:172-182`，`engine.ts` 实测 753 行）、422 优先于 409 的边界、`maxLength={16}` 码元计数与码点计数差异、登录态下 `Newcomer` CTA 文案、`#guide` 按钮仅 `!indoor` 可见等，实施时按现行源码核对即可。

> 评审人：senior reviewer（design review 节点）　|　评审日期：2026-12-17　|　文档版本：v2

## 实施过程发现的方案缺陷

实施阶段按现行源码与实跑结果修正了 2 处方案遗漏，均已落地：

1. **游客入场报文携带 `room` 被 Pydantic `extra="forbid"` 拒绝（方案未列 `Join`）**。
   `apps/game-web/src/api.ts` 的 `admission()` 在 `!account && !spectate` 时返回
   `{ type: 'join', kind: 'player', ...profile, room }`，而 `backend/models.py` 的
   `Join` 为 `extra="forbid"`，`room` 字段不存在时游客路径连接 `/ws/town` 后会直接
   被 1008 关闭（实测 `guests:true` 点击「保存并进入」报「角色已在线或入场凭证已失效」）。
   修正：在 `Join` 与 `Admission` 上各补一个可选字段 `room: str | None = Field(default=None, max_length=32)`
   （`backend/models.py`，未改任何校验语义，仅允许该字段被接收）；`Admission` 的 `room`
   同样用于登录用户入场报文（`v2` 入场帧带 `room`）。同时确认 `load.ts` / `main.tsx` 的
   `LoadSnapshot.account` 与 `session = snapshot.account ?? account` 已按 §2.1 贯穿。

2. **`AccountPanel` 注册页签的用户名输入需为受控值以保证提交体一致**。
   §2.2 写「受控用户名输入 `name="username"`」，实现时同时让登录页签复用同一状态，
   提交时 `username.trim() || String(data.get('username'))` 取值，避免登录态读到空字符串；
   这是实现细节，不改变接口与选择器。

> 实施人：implementation engineer　|　实施日期：2026-12-17
