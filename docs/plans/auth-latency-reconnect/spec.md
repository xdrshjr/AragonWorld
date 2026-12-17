# 登录/取票耗时抖动与前端超时反馈适配 · 设计文档

- **版本**：**v2**（2026-12-17 评审修订；v1 → v2 改动见下方「评审记录」）
- **日期**：2026-12-17
- **状态**：已评审 · 有条件通过（待实施）
- **范围**：`backend/store.py`、`backend/api.py`、`backend/common.py`、`packages/protocol/index.ts`、`apps/game-web/src/{Account.tsx,account.css,api.ts}`、`apps/admin-web/src/main.tsx`、`deploy/gateway.conf`、`deploy/README.md`、`examples/client.py`、`README.md`、`checks/`、`package.json`
- **不在范围**：WebSocket 协议字段（`/ws/town` 帧格式不变）、入场凭证 30 秒有效期与单次消费语义、数据库表结构增删列、游戏世界模拟逻辑、上一份计划 `docs/plans/homepage-load-resilience/` 涉及的静态资源指纹与懒加载改动（只复用其已在工作区落地的 `request({timeout})` 能力，不改动它）

---

## 评审记录（v2 修订）

评审人：senior reviewer（设计评审节点）。逐节对照当前工作区源码（`backend/store.py`、`backend/api.py`、`backend/common.py`、`packages/protocol/index.ts`、`apps/game-web/src/{api.ts,Account.tsx,main.tsx}`、`apps/admin-web/src/main.tsx`、`deploy/gateway.conf`）与 `CLAUDE.md` 规范核验，所有 P0 / P1 已在正文直接修正，P2 仅记录（不改本案范围）。

| 编号 | 级别 | 位置 | 问题 | v2 处置 |
|---|---|---|---|---|
| P0-1 | **P0** | 4.5 / 8.2 A7 / 9 | **网关配置与工作区现状冲突，照原文实施会直接 `nginx -t` 失败**。`deploy/gateway.conf` 已经落地上份计划 `homepage-load-resilience` 的改动：第 50-68 行已有 `client_body_timeout 60s;`、`client_header_timeout 20s;`、`send_timeout 300s;`、`error_log /var/log/nginx/aragonworld.error.log info;`；第 103-114 行 `location /api/` 已有 `proxy_connect_timeout 5s; proxy_read_timeout 60s; proxy_send_timeout 60s;`。v1 §4.5 要求在 `client_max_body_size 4m;` 之后**追加** `client_header_timeout 15s; client_body_timeout 30s; error_log ... info;` 并在 `/api/` 里**再写** `proxy_connect_timeout/proxy_read_timeout/proxy_send_timeout`，会在同一 server/location 块重复声明同名指令（nginx 对重复简单指令报 `duplicate ... directive`），且把 60 s `client_body_timeout` 降到 30 s 与上份计划的理由矛盾 | 重写 §4.5 为对现有文件的「就地改值」：保留既有 `client_body_timeout 60s` / `client_header_timeout 20s` / `send_timeout 300s` / `error_log ... info`，只把 `/api/` 的 `proxy_read_timeout` 与 `proxy_send_timeout` 由 `60s` 改为 `75s`（必须 > `AUTH_TIMEOUT` 60 s），`proxy_connect_timeout` 保持 `5s`；同步修正 §2.1 证据、§3 H4、§8.2 A7、§9 风险、§10 步骤 5 |
| P1-1 | P1 | 4.1.3 步骤 5 / 4.1.5 步骤 5 | **接口契约不一致**：4.1.3 说 `_verify_user` 返回 `(account, active)`，4.1.5 却又允许 `login()` 使用 `authenticate()` 返回的 `(account, active, character_rows)`；而 `authenticate()` 现行对外契约是返回 `token` 字符串（`backend/api.py:104` 直接消费）。口径不清会让实施节点改坏 `api.py` 调用 | 明确：`_verify_user` 返回 `(account_id, active_character_id)`；`authenticate(credentials, first_profile=None)` **保持返回 token 字符串**。4.1.5 的条件优化改为「可选新增内部方法 `authenticate_session()` 返回 `(token, account)`，默认不做」 |
| P1-2 | P1 | 4.3.1 `submit()` | **成功/失败分支描述自相矛盾**：原文写「失败时 `finally` 解锁」又写「成功时 `finally` 仅清理 interval，不解除锁」——同一 `finally` 没有条件判断无法同时成立，按字面实现会导致失败后按钮永久锁定、无法重试，违背「重试保护」目标 | 改为显式代码骨架：`let ok = false` → `try { await fn(); ok = true; location.reload() } catch { setError(explain(e)) } finally { clearInterval; if (!ok) { lock=false; setStep('idle'); setWaited(0) } }`；同时补 `useRef` 与 `ResponseError` 的 import 说明 |
| P1-3 | P1 | 8.1 T4 / 9 测试时长 | **测试时长自相矛盾**：T4 要求「延迟 61 s」，但 §9 宣称整个 `auth-timeout.mjs` 总计 < 25 s；且 61 s 等待在 CI 中不可接受 | T4 改用 Playwright 假时钟（`page.clock.install()` → `page.clock.fastForward(61000)`）快进 `AUTH_TIMEOUT` 计时器，真实耗时毫秒级；§9 时长条目同步改为真实预估 ~30–40 s |
| P1-4 | P1 | 8.1 T5 | **核心回归测试不可运行**：`window.testSocket` 与 `window.frame` 并不由应用代码暴露（全仓仅 `checks/recovery.mjs` 的 `watchTown(page)` 通过 `addInitScript` 注入）；v1 的 T5 未要求在 `visit` 之前调用 `watchTown(page)`，照写 `window.testSocket.close(...)` 会因 `undefined` 直接失败；且未定义「attempt 次数为 1」的观测口径 | T5 明确在执行前 `await watchTown(page)`（从 `checks/recovery.mjs` 导入），并在 route 处理器里计数 `/api/tickets` 实际请求次数，断言 == 1 |
| P1-5 | P1 | 4.1.1 / 4.6 / 5 | **新环境变量无法经 Docker Compose 生效**：`deploy/compose.yml` 的 `x-common` 只传入固定列表的 `environment`，未列入 `BAY_ARGON2_*` / `BAY_AUTH_LOG`。v1 承诺「运维通过环境变量调高，无需改代码」，但只改 `deploy/.env` 不会进容器 | 在 `deploy/compose.yml` 的 `x-common.environment` 增加 `${BAY_ARGON2_TIME_COST:-2}` / `${BAY_ARGON2_MEMORY_COST:-19456}` / `${BAY_ARGON2_PARALLELISM:-1}` / `${BAY_AUTH_LOG:-INFO}` 透传，并在 `deploy/.env.example` 注释示例；§5 文件变更表与范围同步加入这两个文件 |
| P1-6 | P1 | 2.1 / 4.5 | **证据表与现状不符**：§2.1 仍写「`location /api/` 未显式设置超时、全站未设 client_*、error_log 默认 error 级」，实际当前 `deploy/gateway.conf` 已全部显式设置（`error_log ... info` 在第 61 行）。评审与实施若按过期证据行事会重复改配置 | 更新 §2.1 该行为当前事实：剩余缺口仅 `/api/` 的 60 s 读超时与新客户端 60 s 登录超时相等（网关可能先于客户端切断），需提到 75 s |
| P1-7 | P1 | 4.1.5 步骤 4 | `BAY_AUTH_LOG=OFF` 不是 Python `logging` 的合法级别名，`logger.setLevel("OFF")` 会抛 `ValueError`；且 `--reload` 重复执行 `api_life` 会重复挂载 `StreamHandler` | 明确 `OFF` 映射为 `logging.CRITICAL + 1`；挂载前清理 `bay.auth.handlers`，并设 `propagate=False` |
| P2-1 | P2 | 4.3.1 `waited` | 「`setInterval` 每 500 ms 更新 `waited` 秒数」若理解为每 500 ms `+1` 会快一倍；应写成按 `Math.floor((Date.now()-started)/1000)` 计算 | 记录，按 4.3.1 修订代码骨架实现 |
| P2-2 | P2 | 4.3.2 | `[aria-busy='true']` 为全局选择器，可能影响其它组件 | 记录：样式限定为 `.accountBox button[aria-busy='true']` |
| P2-3 | P2 | 5 / 4.3 | `apps/game-web/src/main.tsx` 的「仅当需要时」可选项欠定义，且现状 `main.tsx:229` 在 `connecting` 已显示「连接中…」；其余范围已覆盖 | 从范围与 §5 文件表移除该行，不再改 `main.tsx`（避免无验收标准的可选改动） |
| P2-4 | P2 | 2.1 / 8.1 | 行号漂移：当前工作区 `apps/game-web/src/api.ts` 为 310 行（有未提交改动），`retry()` 在 275-307、4 s `deadline` 在 287（v1 写 285）；`examples/client.py` 的 `timeout=10` 在第 19 行（v1 写 16） | 记录：实施以函数/符号名定位，行号仅作参考；已把关键行号更新为当前值 |
| P2-5 | P2 | 8.1 T1 | 「连续点击 3 次」实际操作上按钮被 `disabled` 后点击不会触发提交，测不到同步锁；应以 `form.requestSubmit()` 同步连发 3 次验证 `lock.current` | 记录：T1 用 `requestSubmit()` 同步调用 3 次 |
| P2-6 | P2 | 8.1 T6 | 「假计时器或可接受的时长裁剪为 2 次窗口的可注入常量」描述含糊，未定最终手段 | 记录：T6 用 `route.abort()` 让每次失败即时返回 + 真实退避（≈14 s），断言最多 6 次请求并出现离线文案；不依赖私有常量注入 |
| P2-7 | P2 | 8.1 测试夹具 | 未说明测试账号/角色如何准备（T1/T2 的真实登录需已注册账号；T5 需登录后进入小镇） | 记录：测试开头经 `context.request.post` 走 HTTP 注册并登录，写入 `context.cookies()`；T5 复用 |
| P2-8 | P2 | 8.1 `auth_probe.py` | 探针要测「停用账号」需要管理员权限，v1 未说明凭据来源 | 记录：探针支持 `BAY_PROBE_ADMIN_USER/PASSWORD`；没有管理员凭据时跳过该项并在输出标注 |
| P2-9 | P2 | 11 / 范围 | 改动面跨后端/前端/网关/文档/两套测试，单个实施节点负担偏大 | 记录：按 §10 的 1→5 顺序分批提交，每步独立可回滚；范围本身合理，不缩减 |
| P2-10 | P2 | 4.1.5 步骤 2 | `req.state.timing` 未说明合并方式（依赖 `auth` 依赖先写再被端点覆盖时需 `setdefault`） | 记录：统一用 `getattr(req.state, 'timing', {})` 后 `setdefault`/更新，避免 `AttributeError` |

> 结论性说明：v1 的根因分析、三线修复方向、argon2 参数选择（OWASP 下限 m=19456/t=2/p=1）、凭证不复用决策均经代码核验成立（`request()` 已支持 `timeout` 并合并外部 `signal`；`argon2-cffi` 的 `PasswordHasher` 支持 `time_cost/memory_cost/parallelism` 与 `check_needs_rehash`；`store.consume` 确为 `DELETE ... RETURNING` 单次消费）。v2 仅修正上述冲突、接口口径、测试可运行性与部署透传问题。

---

## 1. 概述（Overview）

线上认证与入场取票接口的响应时间波动极大：实测 `POST /api/auth/login` 错误凭证 2.65 s、正确凭证 26.73 s（同一账号同一密码）、注册新账号 3.79 s、重复注册 409 耗时 15.14 s、`POST /api/tickets` 200 耗时 7.0–8.7 s。与此同时前端的两处交互假设与实际时延完全不匹配：其一，游戏端 `AccountPanel` 在长达 20 秒以上的登录期间只把按钮设为 disabled，没有任何「登录中…」进度反馈，用户会以为点击无效而反复点击；其二，`packages/protocol` 的 `request()` 默认超时是 15000 ms（26.73 s 的登录会先被前端自己掐断），而 WebSocket 断线重连时重新签发入场凭证更是硬编码了 4000 ms 的 `AbortController` 超时（`apps/game-web/src/api.ts:287`），比线上 `/api/tickets` 的正常耗时（7–9 s）还短，于是任何一次抖动都会让 12 次退避重试全部在前端侧取消，最终弹出「重连超时，请重新进入小镇恢复进度」，玩家被踢出且无法自动回到小镇。

本次修复同时处理三条线：**（1）定位并收敛后端认证/取票路径的耗时抖动**——给出可观测的计时拆分（哈希/校验 vs SQL vs 会话查询）、把 argon2 参数改为可配置并收敛到 OWASP 推荐下限、把重复注册时的哈希计算移出数据库事务并先做用户名查重、为过期凭证清理加索引并限制单次删除量、把「账号已停用」改成对正确密码持有者可见的区分性指引；**（2）给登录/注册/切换角色等操作加明确的进度反馈与重试保护**——按钮文案变「登录中…」、`aria-busy`/`role="status"` 状态区、等待秒数提示、同步互斥锁杜绝双击重复提交、超时错误给出可操作文案，管理端登录同样受益；**（3）把 WS 重连取票超时阈值提升到覆盖线上实测往返（30 秒）**，并把总重试预算从「12 次 × 4 秒硬超时」改为「单次 30 秒 × 最多 6 次、退避 400 ms 起指数封顶 4000 ms」，同时把 nginx 网关 `/api/` 的读写代理超时由 60 s 提到 75 s（必须大于新客户端的 60 s 登录超时；公共超时与 `error_log info` 上份计划已落地，本案只改值不重复声明），避免网关先于客户端切断导致无解释的失败。

本设计只产出可逐行实施的设计与验收方案，不包含实现代码；实施工作由后续节点按本文件第 5 节文件清单与第 4 节代码级说明执行。

---

## 2. 背景与实测证据

### 2.1 现状代码事实（逐文件核对）

| 位置 | 现状 | 影响 |
|---|---|---|
| `apps/game-web/src/Account.tsx:18-28` | `submit()` 仅 `setBusy(true); setError(''); await fn(); location.reload()`，按钮 `disabled={busy}`，没有任何进度文案；`#switch-auth` 切换按钮没有 `disabled` | 26 秒等待期间界面无反馈，可重复触发；切换登录/注册时 busy 状态与表单错位 |
| `apps/game-web/src/Account.tsx:116-118` | 按钮固定文案 `{register ? '注册并登录' : '登录'}` | 用户无法区分「卡死」与「等待中」 |
| `packages/protocol/index.ts:379-419` | `request()` 已支持 `timeout` 选项（默认 15000 ms，工作区已有未提交改动），超时抛 `ResponseError(0, '请求超时')` | `signIn()`（第 427-428 行）走 `send()` 未传 `timeout`，26.73 s 的登录必在 15 s 被前端 abort |
| `apps/game-web/src/api.ts:287` | `const deadline = window.setTimeout(() => controller.abort(), 4000)`（当前工作区 310 行，`retry()` 位于 275-307；行号随工作区未提交改动漂移，实施以符号名定位） | 线上取票 7–9 s，4 s 硬超时必然 abort |
| `apps/game-web/src/api.ts:275-307` | `retry()`：`++attempt > 12` 放弃；退避 `Math.min(400 * 2 ** (attempt - 1), 4000)`；`catch` 中 AbortError 走普通 `retry()` | 总预算约 45 s 全是无效尝试，最终提示「重连超时，请重新进入小镇恢复进度」 |
| `apps/game-web/src/api.ts:21-28` | 首次入场 `admission()` 用 `send()` 默认 15 s 超时 | 首次入场取票若 >15 s 同样被前端取消 |
| `apps/admin-web/src/main.tsx:61-110` | `Login` 组件 `signIn()` 同样使用默认 15 s 超时；按钮有 AntD `loading={busy}` 但无文案变化与慢等待提示 | 26 s 登录在管理端必然超时失败 |
| `backend/store.py:185` | `hasher = PasswordHasher()` 使用 argon2-cffi 默认参数（argon2id，`time_cost=3`、`memory_cost=65536` KiB=64 MiB、`parallelism=4`） | 低配/被 CPU 限流的容器上单次 hash/verify 可达数秒 |
| `backend/store.py:341-392` | `authenticate()`：注册路径在 `with self.engine.begin()` 事务内调用 `hasher.hash()`；重复用户名仍先付出完整 hash 再触发 `IntegrityError` → 409 | 重复注册 15.14 s 的直接原因；事务被长时占用 |
| `backend/store.py:364-372` | 查询到用户后先判 `row.disabled` 直接返回统一文案「账号或密码错误，或账号已停用」，不校验密码；用户名不存在时直接 401 不跑 verify | 无区分性停用指引；用户名枚举有时序差异 |
| `backend/store.py:379,369,476` | 每次登录/取票执行 `sessions.delete().where(expires <= now())` / `passes.delete().where(expires <= now())`；`bay_sessions.expires` 与 `bay_admissions.expires` **没有索引** | 表增长后每次登录/取票全表扫描 + 长锁，是取票 7–9 s 的重要嫌疑 |
| `deploy/gateway.conf:50-68,103-114` | 上一份计划 `homepage-load-resilience` 已落地：server 块已有 `client_body_timeout 60s;`、`client_header_timeout 20s;`、`send_timeout 300s;`、`error_log /var/log/nginx/aragonworld.error.log info;`（第 61 行）；`location /api/` 已有 `proxy_connect_timeout 5s;`、`proxy_read_timeout 60s;`、`proxy_send_timeout 60s;`（第 111-113 行） | 剩余缺口：`/api/` 读/写超时 60 s 与本次新客户端登录超时 60 s 相等，网关可能先于客户端切断慢登录（26.7 s 实测加波动）；需把 `/api/` 的 `proxy_read_timeout` / `proxy_send_timeout` 提到 `75s`。**不得重复声明**已存在的指令（nginx 会报 duplicate directive），只就地改值 |
| `examples/client.py:19` | `urllib.request.urlopen(request, timeout=10)` | Python 示例客户端登录/取票 10 s 超时 < 实测 26.73 s / 8.72 s，Agent 会失败 |
| `backend/game.py:226` | WS 首帧 `asyncio.wait_for(socket.receive_text(), 10)` | 客户端 onopen 立即发 join，不受本次改动影响，仅作记录 |

### 2.2 线上实测（Evidence 摘录）

- `ws_probe.py`：`login 200 26.73`（正确凭证耗时 26.73 s）。
- `curl` 错误密码：401 `{"detail":"账号或密码错误，或账号已停用"}`，耗时 2.65 s。
- `curl` 注册：201 耗时 3.79 s；重复注册：409 耗时 15.14 s。
- `POST /api/tickets` 登录后 200 耗时 8.72 s（区间 7.0–8.7 s）。
- 断线重连路径：`api.ts:287` 在 4000 ms 时 abort，AbortError 被当作普通错误重试，12 次后给出「重连超时，请重新进入小镇恢复进度」。

---

## 3. 根因假设与排查方案

线上延迟是**叠加根因**，设计上要同时具备「测量手段」与「无论哪一项为主都安全的收敛措施」。按嫌疑排序：

| # | 假设 | 判定证据（实施后如何确认） | 对应修复 |
|---|---|---|---|
| H1 | **argon2 参数对当前 CPU/内存配额过重**：默认 m=64 MiB、t=3、p=4，在低配或 CPU 被限流的容器上单次 verify 可达数秒；并发请求排队放大到 15–27 s | `Server-Timing` 中 `hash;dur`/`auth;dur` 占比 >80%；本地基准 `hash` 耗时 >1 s | 4.1.1 参数降到 OWASP 下限（m=19 MiB、t=2、p=1）并允许环境变量覆盖；登录时 `check_needs_rehash` 渐进迁移 |
| H2 | **重复注册 15.14 s 是确定性代码缺陷**：哈希在事务内、且冲突前已做完整 hash | 修复后重复注册 <100 ms 且 spy 测试断言 `hash` 调用 0 次 | 4.1.2 先查重、哈希移出事务 |
| H3 | **过期清理全表扫描 + 长事务**：`bay_sessions.expires`、`bay_admissions.expires` 无索引；每次登录/取票无条件 `DELETE ... WHERE expires <= now()` | `Server-Timing` 中 `issue;dur`/`session;dur` 偏高；`EXPLAIN` 显示 seq scan；表行数大 | 4.1.4 建索引 + 每次最多删 500 行 |
| H4 | **网络/网关 RTT 与前端/网关超时叠加**：慢上行、跨区 RTT、`/api/` 既有 60 s 代理超时与新客户端 60 s 登录超时相等（网关可能先于客户端切断） | `curl -w` 总耗时明显大于 `Server-Timing app;dur`（差值即网络 + 网关）；`/var/log/nginx/aragonworld.error.log`（已为 `info` 级）中查 `upstream timed out` / `client timed out` | 4.2/4.4 客户端超时 30–60 s；4.5 将 `/api/` 的 `proxy_read_timeout`/`proxy_send_timeout` 由 60 s 提到 75 s 并保留既有 `error_log info` |
| H5 | **连接池/数据库排空**：`pool_pre_ping` 每次借出前 ping；若 `DATABASE_URL` 指向远端库，每次认证多条 SQL 每次多一个 RTT | `db_ms`（SQL 块耗时）高且 `pool` 事件日志增多；本地库对比远端库基准 | 4.1.2 合并 `/auth/login` 的 `authenticate` + `session` 两次查询（见 4.1.5 的 `login` 路径优化说明）；`api.py` 的 `login()` 计时日志确认是否需进一步合并 |

**排查步骤（实施节点先做，再确认参数调优结果）**：
1. 实施 4.1.5 的计时日志与 `Server-Timing` 后，用 4.1 与第 8 节的 `checks/auth_probe.py` 连续跑 10 轮 `register`、`login`（正确/错误/停用/不存在）、`tickets`，记录 `app;dur`、`auth;dur`、`hash;dur`、`db;dur`、`issue;dur`、`session;dur` 与客户端总耗时的差值。
2. 依据拆分解读：`hash;dur` 主导 → H1（参数已收敛，若仍高则在宿主机确认 CPU steal/内存 swap，并可在 compose 给 api 容器加 CPU/内存配额说明）；`db;dur` 主导 → H3/H5；`app;dur` 小、总耗时大 → H4（查 nginx 日志 `info` 级别、测 TCP RTT）。
3. 将前后对比数值写入交付说明（含每轮原始值）。

---

## 4. 技术设计

### 4.1 后端认证/取票路径（`backend/store.py`、`backend/api.py`、`backend/common.py`）

#### 4.1.1 argon2 参数可配置并收敛到 OWASP 下限

在 `backend/store.py` 顶部（`hasher = PasswordHasher()` 处）改为工厂函数，模块级 `hasher` 与 `DUMMY_HASH` 由工厂创建：

```python
import os
from argon2 import PasswordHasher, Type

def make_hasher():
    """按环境变量构造 argon2id 哈希器；默认取 OWASP 推荐下限。"""
    return PasswordHasher(
        type=Type.ID,
        time_cost=int(os.getenv("BAY_ARGON2_TIME_COST", "2")),
        memory_cost=int(os.getenv("BAY_ARGON2_MEMORY_COST", "19456")),  # KiB
        parallelism=int(os.getenv("BAY_ARGON2_PARALLELISM", "1")),
    )

hasher = make_hasher()
DUMMY_HASH = hasher.hash(secrets.token_hex(16))  # 不存在用户的恒定时间校验目标
```

- 默认值即 OWASP Password Storage Cheat Sheet 对 Argon2id 的最低配方（m=19 MiB、t=2、p=1），相比 argon2-cffi 默认（m=64 MiB、t=3、p=4）内存降到 30%、并行度 1，单次耗时可在受限容器下降数倍；若宿主机 CPU 富余，运维可通过 `BAY_ARGON2_*` 环境变量调高，无需改代码（这些变量需在 `deploy/compose.yml` 的 `x-common.environment` 透传，见 4.6 与 P1-5）。
- 登录成功且 `hasher.check_needs_rehash(row.hash)` 为真时，在同一事务里用新参数重算并更新 `bay_users.hash`，实现旧哈希渐进迁移（见 4.1.3）。
- 参数非法（非数字/<=0）由 `int()` 抛错在进程启动时立即失败，不静默回退。

#### 4.1.2 注册路径：先查重、哈希移出事务

在 `authenticate()` 的 `first_profile is not None` 分支中：

1. 在进入 `with self.engine.begin()` **之前**执行 `hashed = hasher.hash(credentials.password)`（不再让 argon2 阻塞持有写事务的数据库连接）。
2. 进入事务后先执行 `if c.scalar(sa.select(users.c.id).where(users.c.username == name)): raise HTTPException(409, "该用户名已被使用")`。已存在则立即 409，`hash` 调用次数为 0（`bay_users.username` 有唯一约束，存在性本身已被 409 泄露，不构成新的枚举面）。
3. 并发窗口仍由 `except IntegrityError: raise HTTPException(409, "该用户名已被使用")` 兜底。
4. 为保证 `CLAUDE.md` 单方法 ≤50 行、圈复杂度 ≤10，将两个分支拆成 `ProfileStore._register_user(c, name, password_digest, first_profile)` 与 `ProfileStore._verify_user(c, name, password)` 两个私有方法，`authenticate()` 只负责取 token、调用分支、写 `sessions` 行与返回。

#### 4.1.3 停用账号的区分性指引 + 恒定时间校验

`_verify_user(c, name, password)` 逻辑：

1. 查询 `users` 行。`row is None` 时对 `DUMMY_HASH` 执行一次 `hasher.verify`（捕获 `VerifyMismatchError` 并忽略），然后抛 `HTTPException(401, "账号或密码错误，或账号已停用")`——让「不存在」与「密码错」耗时一致，消除用户名枚举时序差。
2. `row` 存在时先 `hasher.verify(row.hash, password)`；`VerifyMismatchError` → 同一个 401 统一文案。
3. 密码正确后再判断 `if row.disabled: raise HTTPException(401, "账号已停用，请联系管理员恢复")`。**HTTP 状态码仍为 401**（不破坏 `checks/test_api.py:221` 的 `status_code == 401` 断言，也不改 `ResponseError` 协议形状），只把 `detail` 换成分两段的可操作文案；仅正确密码持有者能看到该差异，错误密码仍得到统一文案。
4. 通过后调用 `hasher.check_needs_rehash`，需要时更新 `users.hash`。
5. 返回 `(account_id, active_character_id)` 供 `authenticate()` 写会话（`authenticate(credentials, first_profile=None)` 的**返回值保持为 token 字符串不变**，与 `backend/api.py:104` 现有调用兼容；`_verify_user` 与 `_register_user` 都是内部私有方法）。

同时更新 `checks/test_api.py` 的 `test_accounts_and_roles`：在停用后新增断言 `c.post("/api/auth/login", json=creds).json()["detail"] == "账号已停用，请联系管理员恢复"`，并新增错误密码得到旧统一文案的断言。

#### 4.1.4 过期清理加索引 + 单次限量删除

- 在 `backend/store.py` 的表定义之后新增两个索引对象（并由表元数据管理）：

```python
INDEXES = (
    sa.Index("bay_sessions_expires", sessions.c.expires),
    sa.Index("bay_admissions_expires", passes.c.expires),
)
```

- `ProfileStore.__init__` 在 `if initialize:` 的 `metadata.create_all(self.engine)` 之后追加：
  `for index in INDEXES: index.create(self.engine, checkfirst=True)`——`create_all` 不会给已存在的旧表补索引，这一步保证 SQLite/PostgreSQL 存量库也能幂等补建。
- 把两处无条件全表删除改成限量删除：先选最多 500 条过期主键再按主键删（SQLite 与 PostgreSQL 通用，不依赖 `DELETE ... LIMIT`）：

```python
def _prune(c, table, key):
    stale = sa.select(key).where(table.c.expires <= now()).limit(500)
    c.execute(table.delete().where(key.in_(stale)))
```

  `authenticate()` 内 `_prune(c, sessions, sessions.c.digest)`；`issue()` 内 `_prune(c, passes, passes.c.digest)`。有索引后子查询为索引范围扫描，最多 500 行的删除在任何单次请求里都是常数级。

#### 4.1.5 服务端计时观测（日志 + `Server-Timing` 响应头）

目标：把「客户端感知的 26.73 s」拆成「服务端内部 hash / db / session / issue」与「网关+网络」，使第 3 节假设在线上可直接验证，不需要猜。

1. **`backend/store.py` 日志**：新增 `log = logging.getLogger("bay.auth")`。在 `authenticate()` 内用 `time.perf_counter()` 记录 `hash_ms`（`hasher.hash`/`verify` 耗时）与 `db_ms`（进入 `with self.engine.begin()` 到退出），结束时输出：
   `log.info("auth.timing mode=%s user=%s hash_ms=%.1f db_ms=%.1f", mode, name, hash_ms, db_ms)`，`mode` 取 `register` / `login`；`issue()` 输出 `log.info("ticket.timing issue_ms=%.1f", ...)`。超过 1000 ms 时同一行已足够显眼，不再另设 WARNING。日志中不记录密码、哈希值或 token。
2. **`backend/api.py` 端点字段**：`auth(req)` 依赖中记录 `req.state.timing = {"session": ms}`；`login()` 记录 `authenticate` 与 `session` 两段耗时并写入 `req.state.timing`（合并而非覆盖）；`ticket()` 记录 `req.state.timing["issue"]`。
3. **`backend/common.py` 中间件**：`check_origin` 中 `call_next` 前后取 `time.perf_counter()`；当路径以 `/api/auth/` 或 `/api/tickets` 开头时追加响应头：
   `Server-Timing: app;dur=NN, session;dur=NN, authenticate;dur=NN, issue;dur=NN`（只输出实际存在的分段，数值取整毫秒）。该响应头对浏览器与 `curl -D -` 均可见，不改变 JSON 体。
4. **日志可见性**：`api_life()` 启动时给 `bay.auth` logger 配置 `StreamHandler` 与级别 `os.getenv("BAY_AUTH_LOG", "INFO")`。`OFF` 不是 `logging` 的合法级别名，实现须映射为 `logging.CRITICAL + 1` 再 `setLevel`（否则 `setLevel("OFF")` 抛 `ValueError`）；挂载前清空 `bay.auth.handlers` 并设 `propagate = False`，避免 `uvicorn --reload` 重新执行 `api_life` 时重复挂 handler 造成日志翻倍。由此确保 uvicorn 默认日志配置下 INFO 级计时行能落到容器 stdout（被 `docker compose logs api` 采集）。
5. **`api.login()` 路径查询优化（可选，默认不做）**：实施时先按现状（`authenticate` + `session` 各一次）观测；若 `session;dur` 显示该查询占主导（H5），允许新增内部方法 `authenticate_session(credentials, first_profile=None) -> (token, account)`（内部复用同一事务里的数据构造 `account`）并让 `api.login()` 在未命中 `session()` 时改用它；`authenticate()` 本身返回 token 的契约不变。该步为条件触发，不改变响应形状。

### 4.2 HTTP 客户端超时（`packages/protocol/index.ts`）

`request()` 已支持 `{ timeout?: number }`（默认 15000 ms，超时抛 `ResponseError(0, '请求超时')`）。需要：

- `signIn()` 由 `send()` 改为直接 `request()` 并传 `timeout: 60000`（覆盖 26.73 s 实测极值 + 余量）：

```ts
export const AUTH_TIMEOUT = 60000
export const signIn = (data: Credentials, register = false) =>
  request<User>('auth/' + (register ? 'register' : 'login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    timeout: AUTH_TIMEOUT,
  })
```

- `signOut()` 保持默认 15 s。`request()` 默认值不动（避免影响其它调用与已有计划里的 10 s/15 s 约定）。
- 说明：`apps/admin-web` 的 `Login` 复用 `signIn`，因此管理端自动获得 60 s 超时，无需另改调用。

### 4.3 账号面板进度反馈与重试保护（`apps/game-web/src/Account.tsx`、`account.css`、管理端 `main.tsx`）

#### 4.3.1 `Account.tsx`

- 用细粒度步骤状态替换单一 `busy`：

```ts
type Step = 'idle' | 'login' | 'register' | 'select' | 'create' | 'logout'
const [step, setStep] = useState<Step>('idle')
const [waited, setWaited] = useState(0)
const lock = useRef(false)
const busy = step !== 'idle'
```

- `submit(kind: Step, fn: () => Promise<unknown>)` 的显式代码骨架（`import { useRef, useState } from 'react'`，`import { ..., ResponseError } from '../../../packages/protocol'`）：

  ```tsx
  const lock = useRef(false)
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
  ```

  要点：成功时保持 `lock.current = true`（防止 `location.reload()` 生效前再次触发）；失败时 `finally` 里解锁并回到 `idle`，保证可重试。`waited` 必须按 `Math.floor((Date.now() - started) / 1000)` 计算（不是每次 tick 加 1）。
- `explain(e)`：`e instanceof ResponseError && e.status === 0` → `'请求超时：服务器响应较慢，请点击按钮重试'`；否则原样 `e.message`（后端 `detail` 如「账号已停用，请联系管理员恢复」直接展示）。
- 按钮文案与属性：
  - 登录/注册按钮：`{step === 'login' ? '登录中…' : step === 'register' ? '注册中…' : (register ? '注册并登录' : '登录')}`，`disabled={busy}`，`aria-busy={busy}`。
  - 角色切换按钮（现有列表按钮）：`disabled={busy || active}`；新建角色按钮：`{step === 'create' ? '创建中…' : '创建并切换'}`；退出按钮：`{step === 'logout' ? '退出中…' : '退出账号'}`。
  - `#switch-auth`：加 `disabled={busy}`（现状可在提交中切换导致表单被重绘）。
  - 表单内两个输入保持可编辑但提交被锁；不额外引入取消按钮（页面刷新即可退出等待）。
- 状态区（放在 `{error && ...}` 之前）：

```tsx
{busy && (
  <p id="account-status" role="status" aria-live="polite">
    {stepLabel(step)}… {waited >= 3 ? `已等待 ${waited} 秒，服务器响应较慢，请稍候` : '请稍候'}
  </p>
)}
```

  `stepLabel` 映射：`login`→`正在登录`、`register`→`正在注册`、`select`→`正在切换角色`、`create`→`正在创建角色`、`logout`→`正在退出`。等待提示从第 3 秒开始显示秒数，直接回应「26 秒期间界面无反馈」的问题。
- 错误区保持 `role="alert"`；`setError` 在 `submit` 开头清空。

#### 4.3.2 `account.css`

新增 `.accountBox #account-status` 样式：`color: #2c6d63; font-size: 13px;` 并给忙碌按钮加 `.accountBox button[aria-busy='true'] { cursor: progress; opacity: .75; }`（限定在选择器内，避免影响其它组件）；不动其它布局。`account.css` 仅 60 余行，改动后仍远低于 800 行上限。

#### 4.3.3 管理端 `apps/admin-web/src/main.tsx` `Login`

- 已有 `loading={busy}`；把按钮文案改为 `{busy ? '登录中…' : '进入管理中心'}`，并在表单底部加与游戏端一致的慢等待提示（`waited >= 3` 显示秒数）。
- `catch` 处把 `ResponseError status===0`（`请求超时`）文案改为「请求超时：服务器响应较慢，请重试」，其余原样展示 `detail`（如「账号已停用，请联系管理员恢复」）。

### 4.4 WS 重连取票与首次入场（`apps/game-web/src/api.ts`、`main.tsx`）

#### 4.4.1 超时常量

在 `api.ts` 顶部新增导出常量（便于测试与阅读）：

```ts
export const TICKET_TIMEOUT_MS = 30000      // 覆盖线上 7–9 s 实测 + 26.7 s 慢登录同类抖动
export const TICKET_ATTEMPTS = 6            // 原 12 次基于 4 s 硬超时，已无意义
export const RETRY_FIRST_DELAY_MS = 400
export const RETRY_MAX_DELAY_MS = 4000
```

#### 4.4.2 `admission()`（首次入场）

`account` 为真时改为直接调 `request` 并传 `timeout: TICKET_TIMEOUT_MS`（保留原 `POST tickets`、`{kind:'player'}`、返回 `{type:'join', ticket, v:2}` 形状）；游客模式不变。

#### 4.4.3 `retry()`（断线重连）

- 删除 `api.ts:287` 的 4000 ms `AbortController` 计时器与 `fetching` 在该处的手动超时；改为把 `timeout: TICKET_TIMEOUT_MS` 与 `signal: controller.signal` 一起传给 `request()`（`request` 已合并外部 signal 与内部超时；超时表现为 `ResponseError(0,'请求超时')`，被 `catch` 归入「非 401/403/404」→ 再走 `retry()`）。`fetching = controller` 保留，`close()` 时仍能立即取消。
- 尝试次数判断：`if (++attempt > TICKET_ATTEMPTS)` 才 `offline('重连超时，请重新进入小镇恢复进度')`。
- 退避公式不变：`Math.min(RETRY_FIRST_DELAY_MS * 2 ** (attempt - 1), RETRY_MAX_DELAY_MS)`。
- 预算分析：单次 30 s × 最多 6 次 + 退避（400+800+1600+3200+4000+4000≈14 s）最坏约 194 s；典型取票 8 s 时第一次重试即可成功（等待 ≈ 400 ms + 8 s），远优于现状「每次 4 s 必败、45 s 后放弃」。
- 其余关闭码分支（4001 离线、1008 仅在 `!attempt` 时离线、401/403/404 立即离线）保持不变。

#### 4.4.4 未采用「复用未过期凭证」的决策

入场凭证由 `store.consume` 以 `DELETE … RETURNING` 原子取用（`store.py:485`），首次 `join` 成功后该凭证即被删除，重连时已不可能复用；且凭证有效期仅 30 秒（`store.py:476`），即便缓存也大概率过期。要复用就必须改成「可重复使用凭证」或另发重连令牌，会削弱单次入场凭证抵御重放的能力，并与 Agent 入场共用同一套语义。因此本设计选择**提高取票超时并修正重试预算**，不修改凭证模型。

### 4.5 nginx 网关 `/api/` 超时补偿（`deploy/gateway.conf`，就地改值）

**现状（v2 已核对工作区）**：`deploy/gateway.conf` 已落地上份计划 `homepage-load-resilience` 的改动——443 主 `server` 块（第 50-68 行）已有 `client_body_timeout 60s;`、`client_header_timeout 20s;`、`send_timeout 300s;`、`error_log /var/log/nginx/aragonworld.error.log info;`；`location /api/`（第 103-114 行）已有 `proxy_connect_timeout 5s;`、`proxy_read_timeout 60s;`、`proxy_send_timeout 60s;`。**这些都已显式写出且 `error_log` 已是 info 级**，不得重复声明（nginx 对同块内同名简单指令报 `duplicate ... directive`，`nginx -t` 直接失败）；也不得把 `client_body_timeout` 改回 30s（与上份计划 `/assets/` 慢上传理由冲突）。

**本需求只需小幅就近改值**，只改 `location /api/` 内的 `proxy_read_timeout` 与 `proxy_send_timeout` 由 `60s` → `75s`，其余保持不动：

```nginx
    # 业务 API
    location /api/ {
        proxy_pass http://__UPSTREAM__:__API_PORT__;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # 过去 60s 只够默认 15s 前端；本次 signIn 客户端 60s、登录实测 26.7s，
        # 网关必须比客户端更宽，否则 60s 网关先断 → 前端看到无解释失败。
        proxy_connect_timeout 5s;
        proxy_read_timeout    75s;
        proxy_send_timeout    75s;
    }
```

- 公共块（`client_header_timeout` / `client_body_timeout` / `send_timeout` / `error_log ... info` / `gzip*`）**保持上份计划已落地的值，本计划不再改**；`/ws/` 的 1h 超时与 `proxy_buffering off` 保留；`/`、`/admin/`、`/assets/` 的超时与缓存同样不动。
- 验证三步（见 §8.2 A7）：`nginx -t` → `systemctl reload nginx`（不用 restart；reload 后 master `ActiveEnterTimestamp` 不变即优雅重载）→ `curl -s -D - https://<域名>/api/health` 成功且 `/var/log/nginx/aragonworld.error.log` 可查到 `client timed out` / `upstream timed out`（info 级已开）。

### 4.6 示例客户端与文档

- `examples/client.py`：`post()` 增加可选 `timeout` 参数，默认 30000；`login()` 使用 45000，`admission()` 使用 30000（覆盖实测 26.73 s / 8.72 s）。
- `README.md` 第 136 行附近「登录后自动重连」段落更新：单次取票超时 30 秒、最多 6 次、退避 400 ms 起指数封顶 4 秒；并补充「账号已停用」会显示单独提示。
- `deploy/README.md` 增加环境变量 `BAY_ARGON2_TIME_COST`、`BAY_ARGON2_MEMORY_COST`、`BAY_ARGON2_PARALLELISM`、`BAY_AUTH_LOG` 的说明与 nginx `/api/` 超时表。
- **`deploy/compose.yml`**（P1-5）：`x-common.environment` 增加透传，否则运维在 `deploy/.env` 设置新变量进不了容器：
  ```yaml
  BAY_ARGON2_TIME_COST: ${BAY_ARGON2_TIME_COST:-2}
  BAY_ARGON2_MEMORY_COST: ${BAY_ARGON2_MEMORY_COST:-19456}
  BAY_ARGON2_PARALLELISM: ${BAY_ARGON2_PARALLELISM:-1}
  BAY_AUTH_LOG: ${BAY_AUTH_LOG:-INFO}
  ```
- **`deploy/.env.example`**：以上述默认值加注释示例（可留空依赖 compose 默认）。

---

## 5. 文件 / 模块变更计划

| 文件 | 操作 | 意图（一句话） |
|---|---|---|
| `backend/store.py` | 修改 | argon2 参数工厂化并收敛默认值、注册先查重且哈希移出事务、停用账号区分文案+恒定时间校验+登录重哈希、过期清理加索引并限量、`bay.auth` 计时日志；拆 `_register_user`/`_verify_user` 保持单方法 ≤50 行 |
| `backend/api.py` | 修改 | `auth`/`login`/`ticket` 记录 `request.state.timing` 分段耗时；`api_life` 配置 `bay.auth` 日志 handler |
| `backend/common.py` | 修改 | `check_origin` 中间件为 `/api/auth/*` 与 `/api/tickets` 追加 `Server-Timing` 响应头 |
| `packages/protocol/index.ts` | 修改 | 导出 `AUTH_TIMEOUT = 60000`；`signIn()` 用 `request()` 传 60 s 超时 |
| `apps/game-web/src/Account.tsx` | 修改 | 步骤状态 + 等待秒数 + 互斥锁 + 「登录中…」等文案 + 超时文案映射 + `#account-status` 状态区 + 禁用 `#switch-auth` |
| `apps/game-web/src/account.css` | 修改 | 状态区与忙碌按钮样式 |
| `apps/game-web/src/api.ts` | 修改 | 取票超时常量 30 s、`TICKET_ATTEMPTS = 6`、`admission`/`retry` 走 `request({timeout})`，移除 4 s 硬超时 |
| `apps/admin-web/src/main.tsx` | 修改 | 登录按钮「登录中…」、等待秒数提示、超时文案映射 |
| `deploy/gateway.conf` | 修改（仅改值） | 只把 `/api/` 的 `proxy_read_timeout`/`proxy_send_timeout` 由 `60s` 改为 `75s`；既有公共块与 `error_log info` 保持不动（不得重复声明） |
| `deploy/compose.yml` | 修改 | `x-common.environment` 透传 `BAY_ARGON2_*` 与 `BAY_AUTH_LOG`（P1-5） |
| `deploy/.env.example` | 修改 | 新环境变量注释示例 |
| `deploy/README.md` | 修改 | 记录新增环境变量与网关超时 |
| `examples/client.py` | 修改 | 请求超时 30 s、登录 45 s，匹配线上实测 |
| `README.md` | 修改 | 更新重连次数/超时说明与停用账号提示 |
| `checks/test_api.py` | 修改 | 新增停用提示、错误密码统一文案、重复注册不哈希、未知用户校验一次、argon2 参数与重哈希、`Server-Timing` 头测试 |
| `checks/auth_probe.py` | 新增 | 对本地/线上服务连跑 10 轮 register/login（正确/错误/停用/不存在）/tickets，输出各分段统计与 `Server-Timing`，用于第 3 节 H1–H5 判定 |
| `checks/auth-timeout.mjs` | 新增 | Playwright 端到端：延迟登录时按钮显示「登录中…」且只发一次请求；延迟取票 6.5 s 时重连成功不被 4 s 超时打断（复用 `checks/recovery.mjs` 的 `watchTown(page)` 注入 `window.testSocket`/`window.frame`；T4 用假时钟） |
| `package.json` | 修改 | 增加 `"test:auth-timeout": "node checks/auth-timeout.mjs"` |

> 约束检查：`store.py` 现 614 行，改动后预计 <680 行；`api.ts` 310 行 → <340；`Account.tsx` 129 行 → <200；均低于 800 行。每个新增方法 ≤50 行、≤5 参数、圈复杂度 ≤10。不新增任何第三方依赖（argon2-cffi、httpx、playwright-core 均为已有）。

---

## 6. 接口设计

### 6.1 REST 行为（无新增路由）

| 路由 | 变更 | 响应 |
|---|---|---|
| `POST /api/auth/login` | 密码正确但账号停用 → 401，`detail = "账号已停用，请联系管理员恢复"`；用户名不存在/密码错误 → 401，`detail = "账号或密码错误，或账号已停用"`（文案不变） | JSON 体结构不变；新增 `Server-Timing` 响应头 |
| `POST /api/auth/register` | 用户名已存在 → 409 `{"detail":"该用户名已被使用"}`（不变），但不再计算哈希，响应时间由 15 s 级降到毫秒级 | JSON 体不变；`Server-Timing` 头 |
| `POST /api/tickets` | 语义不变（30 秒单次凭证，`{ticket, expires_in:30, v:2}`）；过期清理改为限量 500 条 | 不变 + `Server-Timing` 头 |

`Server-Timing` 示例（毫秒整数，仅出现实际采集到的分段）：

```
Server-Timing: app;dur=312, session;dur=18, authenticate;dur=240
Server-Timing: app;dur=86, session;dur=14, issue;dur=41
```

### 6.2 环境变量（新增）

| 变量 | 默认 | 说明 |
|---|---|---|
| `BAY_ARGON2_TIME_COST` | `2` | argon2id 迭代次数；宿主机 CPU 富余可调高 |
| `BAY_ARGON2_MEMORY_COST` | `19456` | argon2id 内存（KiB），OWASP 下限 19 MiB |
| `BAY_ARGON2_PARALLELISM` | `1` | argon2id 线程数 |
| `BAY_AUTH_LOG` | `INFO` | `bay.auth` logger 级别；`OFF` 关闭计时日志 |

### 6.3 前端契约（类型 / 常量 / DOM）

```ts
// apps/game-web/src/api.ts
export const TICKET_TIMEOUT_MS = 30000
export const TICKET_ATTEMPTS = 6
export const RETRY_FIRST_DELAY_MS = 400
export const RETRY_MAX_DELAY_MS = 4000

// packages/protocol/index.ts
export const AUTH_TIMEOUT = 60000
```

- `Room` 类型不变（`phase: 'offline' | 'connecting' | 'online' | 'reconnecting'`；`reconnecting` 携带 `attempt`）。
- DOM 契约（供 Playwright 断言）：`#account-status`（`role="status"`，含「正在登录…」与等待秒数文案）；登录按钮在请求进行期间文本为 `登录中…` 且 `disabled`、`aria-busy="true"`；错误仍为 `.accountBox p[role="alert"]`；管理端按钮文本 `登录中…`。稳定 id `#account`、`#switch-auth`、`#enter`、`#leave` 不变。

---

## 7. 数据模型

### 7.1 持久化（无表结构变更，仅新增索引）

表/列定义不变；存量库与新建库均补建：

```sql
CREATE INDEX IF NOT EXISTS bay_sessions_expires   ON bay_sessions (expires);
CREATE INDEX IF NOT EXISTS bay_admissions_expires ON bay_admissions (expires);
```

- SQLAlchemy 侧以 `sa.Index(...)` + `index.create(engine, checkfirst=True)` 实现，SQLite 与 PostgreSQL 通用；`metadata.create_all` 新建库时自动包含。

### 7.2 内存状态形状

后端（`backend/store.py`，模块级）：

```python
hasher: PasswordHasher        # make_hasher() 产物，参数来自 BAY_ARGON2_*
DUMMY_HASH: str               # 随机口令的一次性 argon2id 哈希，用于未知用户恒定时间校验
```

前端（`apps/game-web/src/Account.tsx`）：

```ts
type Step = 'idle' | 'login' | 'register' | 'select' | 'create' | 'logout'
// state: step: Step, waited: number, error: string
// ref:   lock: boolean（同步互斥，防双击）
```

`apps/game-web/src/api.ts` 重连闭包：`attempt`（1..6）、`retryTimer`、`fetching`（仅用于 `close()` 取消），无新增长期缓存对象。

### 7.3 时序

**登录（成功/停用）**

```
浏览器 AccountPanel.submit('login')
  ├ setStep('login') → 按钮「登录中…」/ #account-status「正在登录… 请稍候」
  ├ 500ms interval 更新 waited；第 3 秒起显示「已等待 N 秒，服务器响应较慢，请稍候」
  └ POST /api/auth/login  (request timeout 60000ms)
       └ nginx /api/ proxy_read_timeout 75s → FastAPI signin → store.authenticate
            ├ (DB) SELECT bay_users / 校验 / 需要时重哈希
            ├ (DB) 限量清理过期 sessions → INSERT bay_sessions
            └ (DB) store.session → 返回 Session JSON + Server-Timing 头
  ├ 200 → location.reload()
  └ 401 detail「账号已停用，请联系管理员恢复」→ role=alert 展示，解锁按钮
```

**断线重连取票**

```
WS onclose（非 4001、非首次 1008、有 character）
  └ retry(): ++attempt ≤ 6 → notify({phase:'reconnecting', attempt})
       └ 退避 min(400·2^(n-1), 4000) 后：
            POST /api/tickets {kind:'player', character_id}
              request timeout 30000ms → 成功(±8s) → start(join ticket) → welcome → state → phase online
              超时/网络错 → 再 retry()（attempt+1）
              401/403/404 → offline('角色或登录已失效，请重新登录')
              attempt > 6 → offline('重连超时，请重新进入小镇恢复进度')
```

---

## 8. 测试与验收标准

### 8.1 自动化测试

**单元/接口测试（`checks/test_api.py`，`npm run test:api`）**

1. `test_disabled_account_guidance`：注册→提升管理员→停用该账号→`POST /api/auth/login` 返回 401 且 `detail == "账号已停用，请联系管理员恢复"`；同一账号错误密码返回 401 且 `detail == "账号或密码错误，或账号已停用"`；不存在的用户名同样返回统一文案。
2. `test_unknown_user_verify_once`：以 spy 包装 `store.hasher`，登录不存在用户名时 `verify` 恰好被调用 1 次（证明走了 `DUMMY_HASH` 路径）。
3. `test_duplicate_register_skips_hash`：spy 包装 `store.hasher`，对已存在用户名再注册返回 409 且 `hash` 调用次数为 0。
4. `test_argon2_defaults_and_env`：断言默认 `hasher` 的 `time_cost=2, memory_cost=19456, parallelism=1`（可通过 time_cost 等属性读取）；用 `mock.patch.dict(os.environ, ...)` 后调用 `store.make_hasher()` 断言自定义值生效。
5. `test_login_rehashes_old_password`：先以旧参数（或直接写入旧参数哈希）建立用户，登录成功后数据库 `bay_users.hash` 已更换为新参数（哈希字符串中的 `m=19456,t=2,p=1` 片段可断言）。
6. `test_auth_server_timing`：登录与取票响应头含 `Server-Timing`，且 `/api/tickets` 头包含 `app;dur=` 与 `issue;dur=`。
7. 既有 `test_accounts_and_roles` 保持通过（含第 221 行停用后登录 401 断言）。

**端到端（`checks/auth-timeout.mjs`，`npm run test:auth-timeout`）**

用 `checks/browser.mjs` 的 `open()` 启动本地 `backend.app`（参考 `checks/production.mjs` 的起服方式：`spawn(python, ['preview.py','--port','0','--no-browser','--stop-on-eof'])` 并设置 `BAY_DB`/`BAY_GUESTS=1`，先 `npm run build` 生成 `dist/`，`preview.py` 要求 `dist/game`、`dist/admin` 存在）。测试账号经 `context.request.post(BAY_URL+'api/auth/register', ...)` 直接注册并登录，cookie 写入浏览器上下文；T5 复用已登录会话。

- **T1 登录进度反馈与防抖**：`page.route('**/api/auth/login', ...)` 延迟 3000 ms 后继续；打开账号面板、填账号密码后 200 ms 内断言按钮文本为 `登录中…`、`disabled=true`、`aria-busy="true"`、`#account-status` 可见且包含 `正在登录`；用 `form.requestSubmit()` 同步连发 3 次（而非点击已被 disabled 的按钮）验证 `lock.current` 拦截，断言 `/api/auth/login` 实际请求数 == 1。
- **T2 慢等待提示**：延迟 4500 ms，断言 3.5 s 时 `#account-status` 文案含 `已等待` 与秒数（`waited` 由 `Math.floor((Date.now()-started)/1000)` 得出，真实等待 ≈3.5 s，不依赖假时钟）。
- **T3 停用指引展示**：route 拦截返回 `401 {"detail":"账号已停用，请联系管理员恢复"}`，断言 `[role="alert"]` 文本完全一致，按钮恢复为 `登录` 且可再次提交。
- **T4 超时错误可重试**（P1-3 修订）：使用 Playwright 假时钟 `await page.clock.install()` → 点击登录 → `await page.clock.fastForward(61000)`，断言 `request()` 的 `setTimeout` 超时触发，错误文案含 `请求超时`，按钮解锁为 `登录` 后可再次点击；真实耗时毫秒级，无 61 s 等待。
- **T5 慢取票重连不被 4 s 打断（核心回归）**（P1-4 修订）：进入小镇前 `await watchTown(page)`（从 `checks/recovery.mjs` 导入，通过 `addInitScript` 注入 `window.testSocket` 与 `window.frame`），进入小镇后设置 `page.route('**/api/tickets', async route => { tickets++; await sleep(6500); await route.continue() })`，再 `page.evaluate(() => window.testSocket.close(4100, 'test interruption'))` 触发断线；断言重连后 `window.frame.uid` 变化且总耗时 < 20 s，全程不出现「重连超时」，并断言本次重连实际 `/api/tickets` 请求数 == 1（即 attempt == 1）。
- **T6 网关取票超时上限**（P2-6 修订）：`page.route('**/api/tickets', route => route.abort())` 让每次失败即时返回，等待真实退避（400+800+1600+3200+4000 ≈ 10 s）后断言最多发出 6 次 `/api/tickets` 并出现离线文案「重连超时，请重新进入小镇恢复进度」；不注入私有常量。

**计时探针（`checks/auth_probe.py`）**

命令行运行（默认读 `BAY_PROBE_URL` 或 `http://127.0.0.1:8000`），每类请求 10 轮：`register`、`login` 正确、`login` 错误密码、停用账号、未知用户、`tickets`；输出每项 min/median/p95/max 与每轮 `Server-Timing` 解析值；退出码 0 仅当全部请求成功发出并打印统计。用于第 3 节假设判定与上线前后对比记录。停用账号/管理员项需 `BAY_PROBE_ADMIN_USER`/`BAY_PROBE_ADMIN_PASSWORD`（否则跳过并标注）。

### 8.2 验收标准（Definition of Done）

| 编号 | 验收项 | 判定方法 |
|---|---|---|
| A1 | 后端无新增失败：`npm run test:api` 全绿，且新增 6 个测试全部通过 | 运行命令查看输出 |
| A2 | 重复注册 409 不再执行哈希：`test_duplicate_register_skips_hash` 通过；本地基准重复注册 p95 < 200 ms | 单测 + `auth_probe.py` |
| A3 | 停用账号得到区分文案且错误密码仍统一文案 | 单测 + `curl` |
| A4 | 未知用户登录执行 1 次 argon2 校验（恒定时间） | 单测 |
| A5 | argon2 默认参数为 m=19456,t=2,p=1，可由环境变量覆盖，登录触发重哈希 | 单测 |
| A6 | `Server-Timing` 在 `/api/auth/login` 与 `/api/tickets` 响应中可见且包含 `app;dur`；`bay.auth` 日志包含 `hash_ms` 与 `db_ms` | `curl -D -` / `docker compose logs api` |
| A7 | nginx 配置显式超时且无重复声明：`nginx -t` 通过 → `systemctl reload nginx`（master `ActiveEnterTimestamp` 不变）→ `curl -s -D - https://<域名>/api/health` 成功；`deploy/gateway.conf` 的 `location /api/` 内 `proxy_read_timeout 75s;` 与 `proxy_send_timeout 75s;` 各出现且仅出现一次（`grep -c` == 1），`proxy_connect_timeout 5s;`/`client_header_timeout`/`client_body_timeout`/`error_log ... info;` 仍各仅一次；模拟超时可 `/var/log/nginx/aragonworld.error.log` 查到 `client timed out`/`upstream timed out` | 在目标服务器执行并贴输出 |
| A8 | 前端类型检查通过：`npm run typecheck` 通过；`npm run test:auth-timeout` 的 T1、T2、T3、T4、T5 全部 PASS | 运行命令查看输出 |
| A9 | 代码内已无 4000 ms 硬超时：`grep -n "4000" apps/game-web/src/api.ts` 只命中退避上限常量；`grep -n "TICKET_TIMEOUT_MS"` 命中 admission 与 retry 两处 | grep 输出 |
| A10 | 文档同步：`README.md` 重连说明、`deploy/README.md` 新环境变量与超时表、`examples/client.py` 超时值已更新 | git diff 审阅 |
| A11 | `docs/plans/auth-latency-reconnect/spec.md` 存在且在 `git status` 可见 | `git status --short` |

### 8.3 上线验证记录表（实施节点填写）

| 指标（线上，10 轮中位/p95） | 修复前 | 修复后 | 判定 |
|---|---|---|---|
| `/api/auth/login` 正确凭证 `app;dur` / 客户端总耗时 | — | 实测填写 | 目标：`app;dur` p95 ≤ 1500 ms，客户端 p95 ≤ 5 s（慢网以 `app;dur` 为准） |
| `/api/auth/login` 错误密码 | 2.65 s | 实测填写 | 目标 p95 ≤ 2.5 s |
| `/api/auth/register` 新账号 | 3.79 s | 实测填写 | 目标 p95 ≤ 2.5 s |
| 重复注册 409 | 15.14 s | 实测填写 | 目标 p95 ≤ 0.3 s |
| `/api/tickets` 200 | 7.0–8.7 s | 实测填写 | 目标 `app;dur` p95 ≤ 1.5 s，客户端 p95 ≤ 12 s（覆盖 30 s 超时阈值） |

---

## 9. 风险与缓解

| 风险 | 可能性 | 影响 | 缓解 |
|---|---|---|---|
| 降低 argon2 参数被质疑削弱口令强度 | 中 | 中 | 默认值取 OWASP 明确推荐下限（m=19 MiB,t=2,p=1），并在注释写明来源；提供环境变量在 CPU 富余时调回更高参数；`check_needs_rehash` 让旧哈希渐进升级；安全评审若要求更高参数，仅改 compose 环境变量无需发版 |
| 停用账号返回不同 `detail` 暴露账号存在性 | 低 | 低 | 仅当密码校验通过才返回停用文案；错误密码/不存在均统一文案且耗时一致（DUMMY_HASH）；注册 409 本就公开用户名占用状态 |
| `DUMMY_HASH` 在模块导入时计算一次增加启动耗时 | 低 | 低 | 仅一次 argon2 hash（新参数下约 50–200 ms），远小于 FastAPI 启动其余开销；若启动预算敏感可改惰性初始化，默认不做 |
| 提高超时后用户等待更久才看到失败 | 中 | 中 | AccountPanel 有「登录中…」+ 等待秒数与「服务器响应较慢」提示；重连期间底部持续显示「正在重连 · 第 n 次」；Ctrl+R/网页刷新可立即摆脱等待，无死锁 |
| 重复改 `deploy/gateway.conf` 与 `homepage-load-resilience` 冲突（v2 P0-1） | 高 | 高 | 已核对其落地结果：公共块与 `/api/` 的显式超时与 `error_log info` 均存在；本案改为**只改 `/api/` 两个值 60s→75s**，不再追加同名指令；实施前 `git diff deploy/gateway.conf` 确认，若值已是 75s 则跳过 |
| 6 次 × 30 s 最坏约 3 分钟才提示「重连超时」 | 中 | 低 | 典型线上 8 s 首次成功；只有服务端完全不可达才走到 6 次；如需更短可在常量中调 `TICKET_ATTEMPTS=4`，已在 API 常量集中单点修改 |
| 存量数据库索引未生效（`create_all` 不会为已有表补索引） | 中 | 中 | `ProfileStore.__init__` 中对 `INDEXES` 逐个 `index.create(engine, checkfirst=True)`；SQLite 与 PostgreSQL 均幂等；上线后用 `\d bay_admissions` / `PRAGMA index_list` 验证 |
| `Server-Timing` 暴露内部耗时细节 | 低 | 低 | 只有毫秒级阶段名与数值，不含用户名、token、SQL 文本；如合规要求可加开关环境变量关闭，默认开启以便排障 |
| 两份计划同时改 `deploy/gateway.conf` 冲突 | 低 | 中 | 上份计划已落地公共块与 `/api/` 超时；本计划只把 `location /api/` 的 `proxy_read_timeout`/`proxy_send_timeout` 由 `60s` 改 `75s`，只改值不新增指令，且实施前用 `git diff deploy/gateway.conf` 确认现值（见 P0-1） |
| `packages/protocol/index.ts` 工作区已有未提交改动 | 高 | 低 | 本计划直接复用现有 `request({timeout})`，只改 `signIn` 两行并新增 `AUTH_TIMEOUT` 常量；实施前先 `git diff packages/protocol/index.ts` 确认现状，不覆盖其它计划改动 |
| 延迟模拟测试拖慢 CI | 低 | 低 | `checks/auth-timeout.mjs` 使用 3–6.5 s 的真实延迟（T4 已改为假时钟）、含 T5 6.5 s 取票延迟与 T6 退避，真实预估 ~30–40 s，独立 npm script，不进 `npm test` 默认集 |
| 计时日志在 INFO 级别被日志配置吞掉 | 中 | 低 | `api_life()` 显式给 `bay.auth` 挂 `StreamHandler` 并设置级别（`OFF` 映射 `logging.CRITICAL+1`，挂前清空 handlers 并 `propagate=False`），不依赖 root logger；日志量每请求 1 行，按现有容器日志轮转可接受 |

---

## 10. 实施顺序与回滚

1. 先落 `backend/store.py`、`backend/api.py`、`backend/common.py`（含 4.1.1–4.1.5），跑 `npm run test:api`。
2. 落 `packages/protocol/index.ts` 的 `signIn` 60 s 超时。
3. 落 `apps/game-web/src/api.ts` 常量与 `retry()`/`admission()` 超时改造，再落 `Account.tsx`/`account.css` 与管理端 `Login` 反馈。
4. 落 `checks/auth_probe.py`、`checks/auth-timeout.mjs`、`package.json` 脚本，跑 `npm run typecheck`、`npm run test:api`、`npm run test:auth-timeout`。
5. 落 `deploy/gateway.conf`（只改 `/api/` 两值 60s→75s，先 `git diff deploy/gateway.conf` 确认现值为 60s 再改）、`deploy/compose.yml`/`deploy/.env.example` 透传新变量、`deploy/README.md`、`README.md`、`examples/client.py`。
6. 上线：`nginx -t` → `systemctl reload nginx` → compose 重建 api 容器（滚动重启动）→ `auth_probe.py` 对比修复前记录 → 走第 8.3 节记录表。

回滚：前端超时/文案改动回退对应前端 commit 即可，后端接口向后兼容（仅 `detail` 文案与响应头变化）；argon2 参数回滚只需恢复环境变量默认值（已迁移的新哈希仍能被旧参数 hasher 校验吗——注意：旧默认 hasher 参数不同仍可验证新哈希，因为参数编码在哈希串内，校验总是按哈希串自身参数执行，无需回滚数据）；索引可保留；nginx 改动回退到前一版本配置并 `nginx -t` + reload。

---

## 11. 决策记录

1. **不修改凭证表模型、不做凭证复用**：`store.consume` 的 `DELETE … RETURNING` 单次消费语义是现有安全边界，也是 Agent/玩家共用入场协议的基础；用 30 秒客户端超时覆盖线上实测往返是更低风险且满足「至少 15–30 秒」要求的选择。
2. **停用账号保持 HTTP 401，只改 `detail`**：不破坏 `ResponseError`/前端错误展示/既有测试断言，同时给正确密码持有者明确的「账号已停用，请联系管理员恢复」指引。
3. **argon2 默认参数取 OWASP 下限而非继续沿用 argon2-cffi 默认**：现状实测 2.65–26.73 s 已证明默认值在当前宿主机不可用；提供环境变量保证可升回。
4. **`Server-Timing` 与日志并存**：响应头让端到端与前端探针可测，日志让容器侧可查；两者都不引入新依赖。
5. **`request()` 默认超时保持 15000 ms**：只给认证与取票显式传更长超时，避免全局放宽掩盖其它接口的挂起。
6. **管理端复用 `signIn` 的 60 s 超时**：不需要改协议调用点，同时修复管理端慢登录必超时的问题。
7. **网关只改 `/api/` 两值，不重写公共块（v2 P0-1）**：上份计划已落地显式超时与 `error_log info`，重复声明会让 `nginx -t` 失败；同时网关 75 s 必须 > 客户端 `AUTH_TIMEOUT` 60 s，形成「客户端先超时、网关后兜底」的层次。
8. **`authenticate()` 返回 token 字符串不变（v2 P1-1）**：只新增私有 `_register_user`/`_verify_user`，避免改动 `api.py` 现有调用契约；查询合并为可选条件触发。
9. **新环境变量经 `deploy/compose.yml` 透传（v2 P1-5）**：否则运维无法在不改代码的情况下调回 argon2 参数。

---

## 评审结论

**有条件通过**（v2，2026-12-17）。

**已解决**：P0-1（网关配置改为只改 `/api/` 两值 60s→75s，避免重复声明）、P1-1（`authenticate()` 返回 token 口径统一）、P1-2（`submit()` 解锁逻辑改为显式 `ok` 分支，失败可重试）、P1-3（T4 改假时钟）、P1-4（T5 接入 `watchTown(page)` 与真实请求计数）、P1-5（`compose.yml`/`.env.example` 透传新环境变量）、P1-6（§2.1 证据对齐现状）、P1-7（`OFF` → `CRITICAL+1`，handler 去重）。

**实施前须满足的条件（Conditions）**：
1. 改 `deploy/gateway.conf` 前先 `git diff deploy/gateway.conf` 确认 `/api/` 现值仍为 `proxy_read_timeout 60s;` / `proxy_send_timeout 60s;`；若已因上份计划变为其他值，按「取 max(现值, 75s) 且不重复声明」处理。
2. `apps/game-web/src/api.ts` 与 `packages/protocol/index.ts` 在当前工作区有未提交改动：实施前以 `git diff` 为基线，不覆盖上份计划的 `request({timeout})` 改动；本次仅在其上追加。
3. `npm run build` 生成 `dist/game`、`dist/admin` 后再跑 `npm run test:auth-timeout`（`preview.py` 依赖 `dist/` 存在）。
4. 8.1 的 6 项单测与 6 项 e2e（T1–T6）全部通过，且 `npm run typecheck`、`npm run test:api` 全绿，作为 A1/A8 判定依据。

**P2 事项**（已记录在评审记录，不阻塞实施）：`waited` 按真实时间差计算、`aria-busy` 选择器限定 `.accountBox`、移除 `main.tsx` 可选改动、`Server-Timing` 字段合并用 `setdefault`、`auth_probe.py` 管理员凭据来源。


---

## 实施过程发现的方案缺陷

实施节点按 v2 设计落地时，发现并就地修正了下列问题（均已按修正后的实现并通过测试）：

1. **§4.1.2 步骤 1/2 自相矛盾：先哈希移出事务 vs 重复注册 hash 调用次数为 0。**
   原设计写「进入 `with self.engine.begin()` **之前**执行 `hasher.hash(...)`」，又写「进入事务后先查重，已存在则立即 409，hash 调用次数为 0」。若先算哈希，重复注册时 `hash` 已被调用 1 次，无法满足 0 次。**修正**：`authenticate()` 在注册分支先用独立连接执行 `_username_taken(name)` 查重，已存在直接 409（hash 0 次）；不存在才计算哈希并进入事务；并发窗口仍由 `IntegrityError` 兜底。`test_duplicate_register_skips_hash`（hash 调用 0 次）与 `test_accounts_and_roles` 的 409 断言均通过。
2. **§8.1 T4 假时钟与该页面的加载期定时器。** `page.clock.install()` 若放在 `visit()` 之前会冻结页面加载期间的 `setTimeout`（加载看门狗、超时计时），页面可能卡在加载态。**修正**：先 `load(p)`（等待 `window.bay.state.ready`）再 `page.clock.install()`，然后才点登录。
3. **`Account.tsx` 在 `busy &&` 分支内判断 `step === 'idle'` 会被 TS 判定无交集（TS2367）。** 因为 `busy = step !== 'idle'` 已把 `step` 收窄为 `'login' | 'register' | ...`。**修正**：状态区直接渲染 `STEP_LABELS[step]`，去掉多余的 `step === 'idle' ? '' : ...` 三元。
4. **管理端 `Login` 的等待计时需在 `finally` 清空 `waited`**（原设计只说「加慢等待提示」）：`submit` 捕获异常后按钮解锁，若不清 `waited` 下次提交会短暂显示上次秒数。**修正**：`finally` 中 `clearInterval` + `setWaited(0)`。
5. **`checks/auth_probe.py` 管理员停用项依赖 `/api/admin/overview` 的账号列表**：需要先以管理员登录一次并找到刚注册的临时账号 id 才能 `PUT /api/admin/accounts/{id}`。已按此实现；无 `BAY_PROBE_ADMIN_USER/PASSWORD` 时打印 `skip` 并继续。
6. **`backend/store.py` 行数 706（略超设计预估 <680，但远低于 800 上限）**：新增 `_prune`、`_verify_password`、`_username_taken`、`_register_user`、`_verify_user` 五个小方法后仍符合单方法 ≤50 行、圈复杂度 ≤10。
7. **新增 e2e `checks/auth-timeout.mjs` 的 T1/T2 依赖真实延迟**：T1 延迟 3 s、T2 延迟 4.5 s，T5 延迟 6.5 s，T6 真实退避 ≈10 s，整套实测约 40–60 s。
