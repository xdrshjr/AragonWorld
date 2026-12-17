# 线上多智能体驱动与多线扩容设计（DeepSeek 配置 + 分线/跨进程调度）

- **版本**：v2（评审修订版；v1 为 2026-12-17 初稿）
- **日期**：2026-12-17
- **状态**：已评审（见「评审记录」与「评审结论」；设计文档，不含实现代码）
- **需求来源**：线上在线大型 AGENT 多智能体与多人混合游戏的两项核心能力缺口（见「背景与证据」）
- **范围**：`backend/{common,brain,world,game,director,npcs,agency_store,store,api,app}.py`、`packages/protocol/index.ts`、`apps/game-web/src/{api.ts,Daily.tsx,AgentCenter.tsx,Adventure.tsx,main.tsx}`、`apps/admin-web/src/{main.tsx,Presence.tsx,Npcs.tsx,Agents.tsx}`、`deploy/{compose.yml,gateway.conf,gateway.sh,README.md}`、`README.md`、`.env.example`、`checks/`
- **不在范围**：世界地图/寻路算法、经济/住宅/社交业务规则改写、DeepSeek 模型本身或提示词内容、WebSocket 协议 v2 已有字段语义（只做向后兼容的可选扩展）、多世界（不同账号体系）路由
- **provenance**：DeepSeek 未配置与 32 人硬上限为**线上实测 + 源码实证**；「大型在线规模容量」相关数字来自源码与索引推演，标注为 **inferred**。

---

## 评审记录（Review Notes）

评审日期 2026-12-17；维度：可行性（Feasibility）、完整性（Completeness）、一致性（Consistency）、右尺寸（Right-sizing）。评审已对照当前源码（`backend/{brain,common,world,game,director,npcs,agency_store,store,api,life,activities}.py`、`packages/protocol/index.ts`、`apps/game-web/src/*`、`apps/admin-web/src/*`、`deploy/*`、`checks/test_npcs.py`）。**P0/P1 均已在 v2 正文中直接修订（见「修订位置」列）；P2 为建议项，不阻塞实施。**

| 编号 | 级别 | 维度 | 位置 | 问题（v1 原文核对） | 处置 |
|---|---|---|---|---|---|
| R1 | **P0** | 一致性 | §4.3 / §4.4 | `driver()` 宣称保留为 `driver_state()` 的薄包装以兼容后台，但 v1 的 `driver_state.label` 返回「模型（DeepSeek）」「模型规划中」「本地规则」等新词；而 `apps/admin-web/src/Npcs.tsx:234-254` 以 `driver === 'DeepSeek'`、`=== '本地降级'`、`includes('异常')` 做颜色/状态判断，`apps/admin-web/src/Agents.tsx:179` 直接显示 `driver`，`checks/test_npcs.py:155` 断言 `runtime["driver"] == "DeepSeek"`。同时 `driverMode` 枚举声明含 `thinking`，但 `driver_state()` 在 `m.pending` 时返回 `mode:"model"`，两处矛盾。 | 已修：§4.3 新增「`driver()` 旧词表映射表」（`模型→"DeepSeek"`、`model-pending→"思考中"`、降级→`"本地降级"` 等），`driver_state()` 增加 `mode:"thinking"`；后台与协议优先读 `driverMode`。 |
| R2 | **P0** | 可行性 | §5.1 / §5.9 / §6.2 | 分线 WS 路径无服务端路由承接：`backend/game.py:215` 仅 `@router.websocket("/ws/town")`，故网关把 `/ws/town/shard-2` 原样 `proxy_pass` 到 `game-2` 必然 404（握手失败，玩家无法入场）；`backend/game.py` 也没有按路径识别线路的逻辑。 | 已修：§5.9/§6.2 规定 `game.py` 新增 `@router.websocket("/ws/town/{room}")`，校验 `room == BAY_ROOM`（不符时发 `rejected:wrong_room` 并关 `4010`），主线路保留 `/ws/town`；网关原样转发路径；明确 vite 本地代理按前缀转不同端口。 |
| R3 | **P0** | 一致性 / 右尺寸 | §3.1 G7 / §5.1 / §5.2 / §5.5(4) / §7.2 / §9 T9 / §10 | 全局小时配额「重复且会泄漏」：v1 称 `config["hourly"]` 是「进程内配额」不准确——`backend/agency_store.py:428-442` 的 `reserve()` 按**共享 DB 的 usage 表**统计 `stamp > t-3600` 的全表调用数与日费用，本身已跨进程全局；`ask()` 的 `config["hourly"]` 只是提前闸。v1 再加 Redis `INCR bay:v2:quota:model:*` 既重复计数，又只在 `>limit` 时 `DECR`；当 `reserve()` 因未开启/暂停/DB 小时限额/日预算不足返回 `None` 或模型请求失败时不回补，会虚耗额度并让两套计数口径漂移（还新增 §10 自认的漂移风险）。 | 已修：删除 `bay:v2:quota:model:<hour>`、`BAY_MODEL_HOURLY_SHARED`、`take_model_slot()`；G7 改为「每小时 600 次由既有 `reserve()` 的 DB 全表计数保证，日费用由 `reserve()` 预留 + `locked(c)` 串行保证，跨进程天然成立」；`ask()` 保留本地 `next_call` 节流；`block_reason` 第 7/8 条改为读取 `reserve()` 反馈（`达到每小时限额`→「已用完本小时模型额度」、`今日剩余预算不足`→「当日模型预算不足」）；T9 改为双进程 `reserve()` 合计不超 `hourly` 的断言；删对应风险行。 |
| R4 | **P0** | 完整性 / 一致性 | §5.3(4) / §5.7 / §7.3 | 观战契约前后不一致：§5.7 写 `game.py` 新增 `spectators: dict[str, asyncio.Queue]`，§7.3 写 `World.spectator_queues: dict[str, asyncio.Queue]`，§5.7 代码又在 `World.publish()` 里用 `self.spectator_queues`；`admit()` 返回三元组（§5.3）与四元组 `(actor=None, queue, session, spectate=True)`（§5.7）并存；未定义观战者订阅哪条线（`publish()` 的 `groups` 以 `client.room` 为键）、未定义断连时如何清理队列（`live()` 的 `finally` 只在 `resident` 为真时执行），`receive_spectator` 对非 `depart` 命令「回帧或不响应」二选一没定。 | 已修：§5.7/§7.3 统一为 `World.spectator_queues: dict[int, asyncio.Queue]`（键为队列对象 id，值为队列）并记录 `World.spectator_room: str`（本进程线路即观战目标线路）；`admit()` 统一返回四元组 `(resident, queue, session, spectate)`；`live()` 在 `finally` 中当 `spectate` 为真时 `world.spectator_queues.pop(id(queue), None)`；观战者只读规则定为「每条连接首次收到非 `depart` 命令时回一帧 `{"type":"spectate","readonly":true}`，此后静默丢弃，`depart` 以 1000 关闭」；`publish()` 用 `groups.get(None, full_group)` 计算受限只读载荷（去除 `self.agency/memory/history/social/economy/home`）。 |
| R5 | **P1** | 完整性 / 一致性 | §5.5(2) / §8 | 非主线路的 `life.npcs` 会被 `TownLife.update()` 每 tick 覆盖：`backend/life.py:108-138` 在 `self.active` 为空（非主线 `director.locals` 为空）时不早退，重建 6 个不含 `driver*` 字段的 npc 字典，故 v1 设想的 `driver:"主线路居民"`/`driverMode:"paused"` 无写入者；且 `life.talk`（`backend/life.py:180-183`）直接访问 `director.locals[key]`，非主线会 `KeyError`，`activities.py:274-283` 的 `say npc` 走 `citizens` 查找已能安全返回（无需改）。 | 已修：§5.5(2) 规定非主线 `Director.locals_tick()` 末尾遍历 `life.npcs` 写 `paused=True`、`driver="主线路居民"`、`driverMode="paused"`、`driverReason="主线路居民"`；`life.talk` 增加 `key not in director.locals` 守卫并返回「请到主线路找<名字>」；`backend/life.py` 纳入范围与文件计划。 |
| R6 | **P1** | 完整性 | §5.1 / §5.4 | 容量来源冲突：`BAY_ROOMS=breeze:48` 而 `BAY_CAPACITY` 缺省 32 时，名册/`/api/rooms` 宣告 48 而 `World` 只按 32 接收；v1 仅写 `World(data, capacity=int(os.getenv("BAY_CAPACITY", "32")))`。 | 已修：§5.1/§5.4 定义唯一解析函数 `room_capacity(room)`：本 room 在 `BAY_ROOMS` 中的容量 > `BAY_CAPACITY` > 32；api 与 game 共用；`World` 用 `room_capacity(BAY_ROOM)` 构造；`presence.publish_room` 与 `/api/rooms` 用同一函数输出 `capacity`。 |
| R7 | **P1** | 完整性 / 一致性 | §5.3 / §5.5(1) / §5.5(2) / §8 | 租约与玩家重连冲突 + 托管归属预置无来源：`backend/api.py:258-262` 的 `agent_policy` 只传 `(engine, k, body)`，v1 称「API 侧把 `bay_agent_rooms(character, room)` 预置为当前请求线路/推荐线路」无入参；若某角色租约被另一线或崩溃进程持有（15 s 内），玩家本人入场 `admit → director.bind` 的 claim 会被拒且未定义降级行为；`bay_character_rooms` 与 `bay_agent_rooms` 两张表在 v1 中混用（§5.1 架构图 / §5.5）。 | 已修：§5.5 统一为单表 `bay_agent_rooms`（角色→线路归属+租约）；`agency_store.Policy` 增加可选 `room: str \| None = None`（`api.agent_policy` 透传，缺省 `presence.recommend`）；`issue()` 在签发票据时记录该角色 `bay_agent_rooms.room`（无租约时 `INSERT ON CONFLICT DO NOTHING` 或仅更新归属不碰租约，需由 `assign_room()` 做且不改变 `lease_owner/lease_until`）；玩家本人连接（`admit` 的 `kind=="player"` 且 `grant["kind"]=="player"`）调用 `director.bind(p, force=True)` 直接抢占自己的租约（同一角色本就只允许一个控制者，语义不冲突）；托管自动恢复 claim 失败时跳过该角色并下轮重试；`flush()` 前校验 `owns(k)`，失去租约即 `unbind`。 |
| R8 | **P1** | 一致性 | §4.3 | `m.fallback` 固定枚举与原行为/既有测试冲突：`backend/autonomy.py:113-118` 产出「模型服务 HTTP xxx」「模型超时」「模型连接或返回格式异常」，`backend/agency_store.py:444-446` 产出「达到每小时限额」「今日剩余预算不足」；`checks/test_npcs.py:172` 断言 `"预算" in self.d.minds["Kai"].fallback`；v1 的 6 项枚举无预算/小时限额项，也未覆盖 `reserve()` 来源。 | 已修：§4.3 给出完整映射表（`infer()` 6 类 + `reserve()` 2 类），`今日剩余预算不足→当日模型预算不足`（保留「预算」字样以兼容既有测试），`达到每小时限额→已用完本小时模型额度`。 |
| R9 | **P1** | 完整性 | §附录 A.1 | `Presence.rooms()` 伪代码含恒真死条件 `if room in members or True else None`，与正文「配置列表 ∪ 已注册」、「未心跳也列出为 offline」矛盾；`members = smembers` 未使用；逐 key `GET` 与 Redis 名册语义不符。 | 已修：A.1 改为按 `configured`（`BAY_ROOMS` 或单线）遍历，未心跳的补 `offline`，在线项直接取 `bay:v2:room:<room>` JSON；保留一条 `SMEMBERS bay:v2:rooms` 用于发现配置外的残留房间（只读展示，标 `unconfigured`）；去掉 `or True` 与逐 key 死循环。 |
| R10 | **P1** | 完整性 / 一致性 | §5.2 / §5.6 / §6.1 | 排队原语与接口不匹配：`queue_push(character)` 无 `queueId/room` 参数，但键值约定为 `<queueId>:<room?>`；`GET /api/queue/{queueId}` 未定义如何从 `queueId` 反查 `character`（只有 `bay:v2:queue:<character>` 反向键）；`POST /api/queue` 与 `POST /api/tickets` 202 两条入队路径重复且 409/200 语义未统一。 | 已修：§5.2 给出 `queue_add(character, room) -> (queueId, position)`（同事务 `ZADD bay:v2:queue`、`SET bay:v2:queue:<character> "<queueId>:<room>" EX 120`、`SET bay:v2:queue:owner:<queueId> <character> EX 120`）、`queue_find(queueId)`、`queue_pop(character)`、`queue_size()`；§5.6 规定 `POST /api/tickets` 全满时内部调用 `queue_add` 返回 202，`POST /api/queue` 为显式入队（已在队则返回 200 + 原 `queueId/position`，不新增 409 分支）；`GET /api/queue/{queueId}` 用 `queue:owner:<queueId>` 反查角色并续租两个键。 |
| R11 | **P1** | 完整性 | §5.3 / §5.5(2) | `consume()` 返回契约未同步扩展：v1 要求 `grant` 带 `room`、`spectate`，但 `backend/store.py:602` 现返回 `dict(**row, kind, session)`，`reconnect(grant)` 要读 `grant["room"]` 而 `consume` 未明确返回这两个字段。 | 已修：§5.3 明确 `consume()` 成功返回 `dict(row, kind=grant.kind, session=grant.session, room=grant.room, spectate=bool(grant.spectate))`；`reconnect()` 仅当 `grant.get("room") in ("", self.room)` 命中；`wrong_room` 哨兵保留 `{"wrong_room": row.room}`。 |
| R12 | **P1** | 完整性 / 一致性 | §4.2 / §6.1 | 示例里硬编码 `"version": "0.9.2"` 与仓库当前 `0.9.1`（`backend/common.py:95`、`package.json`）不一致且未定义版本来源；`/api/health` 的 `live_all()` 在本地一键版（`app.state.world` 存在、无 Redis）未定义分支，v1 仅描述「`presence.rooms()`」。 | 已修：§4.2 规定版本取 `common.VERSION`（当前 `0.9.1`，随发布更新，示例写 `<version>`）；`live_all(req)` 分两支：`hasattr(state,"world")` → `{"rooms":[{room,online,capacity,status:"open/full",wsPath,updated,deepseek,driver}], "snapshots":{...}}` 来自 `world.summary()`；否则读 `presence.rooms()` 与按线 `presence.read(room)`。 |
| R13 | **P1** | 可行性 | §5.9 | `gateway.sh` 用 `sed` 单命令替换多行占位符 `__GAME_SHARD_LOCATIONS__`：GNU sed 替换串内换行需写成 `\n` 或多行，且脚本末尾的「未替换占位符 `__[A-Z_]+__` 即中止」会把注释/示例里残留的占位符误判；`sed` 的 `|` 定界符与替换串中的 `|` 冲突（本文件无，但房间名来自 env 需校验）。 | 已修：§5.9 规定 `gateway.sh` 改用内嵌 `python3 -` 脚本文本替换（不用 sed 多行转义），房间名白名单 `^[a-z0-9-]{1,32}$`；无分线时占位符替换为 `# no shard locations`；保留占位符残留检查但先排除注释行；按既有「三步验证」`nginx -t → systemctl reload nginx → curl`。 |
| R14 | P2 | 完整性 | §4.3 | `overview()` 的 `driver` 分布统计（名册 `driver:{model,rules}`）只覆盖 `locals + social.online` 中有 `mind` 的角色，不含手动真人玩家；字段命名 `driver` 易误解为全量在线分布。 | 建议：文档写明「`driver` 仅统计被调度器接管/托管的角色（系统居民 + 托管 Agent）」，管理端标签写「驱动分布（托管角色）」。 |
| R15 | P2 | 右尺寸 | §6.3 / §5.8 | `GET /api/admin/rooms` 与 `/api/rooms` 内容重复（仅多驱动计数）；`manage.py room <character_id> [<room>]` 强制改线在租约存续时行为复杂。 | 建议：实现时可让 `/api/admin/rooms` 直接复用 `/api/rooms` 的 `presence.rooms()` 并附加计数；`manage.py room` 仅允许离线（租约过期）角色，或延后到二期。 |
| R16 | P2 | 一致性 | §6.1 / §8 | `packages/protocol/index.ts:396-411` 的 `request()` 对 HTTP 202 已按 `response.ok` 返回解析体并 `return body`，无需改 `request()`；只需 `admission()` 按响应字段判别 `ticket` 与 `queued`。v1 文件计划里「`request()` 支持 202」表述不准确。 | 建议：删去对 `request()` 的改动，仅扩展 `admission()` 与调用方；`Town`/`Activity` 分别补 `ai`/`deepseekReason` 类型（见 §4.4）。 |
| R17 | P2 | 一致性 | §4.4 / §6.2 | v1 写「`Town` 增加 `deepseekReason?: string \| null; ai?: AiStatus`」，但 `self.ai` 属于 `Activity`（`packages/protocol/index.ts:208-239`），`AiStatus` 应同时给 `Activity`（每角色）与 `Town`（全服 `ai`）各一个类型，否则前端 `town.self.ai` 无类型。 | 建议：定义 `AgentAi`（`mode/label/reason/model/configured/global`）并加到 `Activity`；`Town` 加顶层 `ai?: TownAi`（`model/configured/auto/hourly/blocked`）与 `deepseekReason?: string \| null`。v2 已在 §4.4 说明。 |
| R18 | P2 | 完整性 | §4.1 | `Brain.__init__` 现为 `self.key = key`（`backend/brain.py:107-110`）；若改为 property setter 同时写 `key_state`，需先初始化 `key_state` 再赋值 `key`，否则首行访问 `key_state` 报 `AttributeError`；`key_state()` 对空白/多行判断顺序建议先 `strip` 再判空/换行。 | 建议：实现时 `__init__` 里 `self.key_state = KeyState("", "none", "未初始化")` 先于 `self.key = key`；setter 同步 `KeyState(value, "env" if value else "none", None if value else "未配置")`。 |
| R19 | P2 | 完整性 | §5.6 | `spectate:true` 但 `room` 缺省时的目标线路未明说（v1 括号里写「轮询时选第一条未满？固定选主线路或玩家指定线路」带问号）。 | 建议（v2 定稿）：缺省固定为主线路（`BAY_ROOMS` 第一项），允许显式指定任意已配置线路（含满线）。 |
| R20 | P2 | 完整性 | §5.7 | 观战载荷 `reduced_readonly_payload` 仅删了 `self.agency/memory/history`，仍可能带 `self.social/economy/home`（均为按客户端私有视图，且 `publish` 的 `send_updates` 给普通连接会注入这三个字段在别处）。 | 建议：观战载荷构造 `{"v":2,"type":"state","residents":..., "life":..., "deepseek":..., "deepseekReason":..., "ai":..., "self":{"control":"manual","intent":"观战中","sequence":...},"spectate":true}`，完全不含 `social/economy/home/history/receipts/agency/memory`。 |
| R21 | P2 | 一致性 | §8 | `开发计划.md` 是否更新取决于任务要求；`checks/` 下已有 `test_api.py` 期望 `/api/health.online == 1`（`checks/test_api.py:91`）与 `test_npcs.py:155/172`，需保持兼容。 | 建议：实现时回归 `npm run test:api` 全量；`开发计划.md` 可选。 |
| R22 | P2 | 一致性 | §5.9 / §6.1 | `deploy/gateway.conf` 既有 `/ws/` 为 `location /ws/` 前缀，新增的精确前缀 `location /ws/town/<room>` 按 nginx 最长前缀优先，无需正则；但 `gateway.sh` 渲染块内不能重复 server 级 `client_body_timeout/client_header_timeout/error_log`，且每个 location 必须显式 `proxy_read_timeout 1h`、`proxy_send_timeout 1h`、`proxy_connect_timeout 5s`、`proxy_buffering off` 与 `Upgrade/Connection` 头（沿用用户既有 nginx 长期要求：不依赖默认超时、超时可查）。 | 已在 §5.9 保持该约束不变；实施时 `gateway.sh` 渲染后必须 `nginx -t` 通过才 `systemctl reload nginx`。 |
| R23 | P2 | 完整性 | §5.5(3) | v1 称 `Social.act` 的 15 个 action 中 `invite/join/commission` 需在线对象做跨线检查，但代码显示 `squad()` 在 `other = self.online.get(peer)` 为 None 时统一返回「对方暂不可用」（`backend/social.py:136-138`），无需额外分线路由即可保证「仅同线」；而 `economy.views` 的报价对象也仅在同线 `online` 中查找。 | 建议：保留「同线互动」约束说明，但实现无需逐个 action 改判断；仅当对方在另一线在线时（可通过 `bay:v2:rooms` 名册或 `bay_agent_rooms` 查到同角色在别的线）可给出更具体的「对方在另一条线路（<room>）」提示（可选）。 |

---

## 1. 概述（Overview）

当前线上实时服务（`wss://aragonworld.online/ws/town`）存在两个能力缺口，直接限制了「线上在线大型多智能体与多人混合游戏」这一目标。

**缺口一：模型规划未配置。** 登录后收到的 `state` 帧 `deepseek: false`，前端 `Daily.tsx` 的 `Delegate` 据此显示「当前实时服务器尚未配置 DeepSeek。仍可使用『咖啡馆之约』里的内置助手」。这意味着 V0.9 宣称的「全天托管 / Agent 自动规划 / 自动决策」在线上退化为纯本地规则：`Director` 的 `ask()` 因 `self.w.brain.key` 为空直接返回 `False`，所有常驻居民只走 `decide()` 规则；线上同时只能观察到 6 个常驻 NPC（`life.npcs`：Mia/Pip/Kai/Coco/Leo/Mochi），`residents` 里只有玩家账号，没有真正以模型驱动的 AI Agent。同时，即便模型已配置，玩家端也看不到每个 NPC/Agent 当前究竟由「模型」还是「本地规则」驱动，在降级时也看不到失败原因——管理员后台 `Npcs.tsx` 拿到 `driver`/`fallback`，玩家端 `Daybook` 只显示一个笼统的 `driver` 字符串，`Delegate` 只显示布尔值 `deepseek`。

**缺口二：单进程容量与分布式缺失。** 实时服是单进程权威模拟：一个进程只负责一个 `BAY_ROOM`，Redis（`backend/common.py` 的 `Presence`）只保存 6 秒过期的在线快照 `bay:v2:town:{BAY_ROOM}`，不做分布式模拟。`World.join` 在 `len(self.residents) >= 32` 时直接 `raise OverflowError("Town is full")`（`backend/world.py:156-157`），连接被 `backend/game.py:262` 以关闭码 `1013` 拒绝，前端 `apps/game-web/src/api.ts:279` 只会显示「小镇已满，请稍后再试」，既没有分线/换线，也没有排队或观战。`Director` 是「跨连接的唯一调度器」，挂在单进程内存里，无法把角色/Agent 调度分摊到多个实时进程。管理后台只能看到单个 `Presence` 快照（`api.py` 的 `live()` → `presence.read()`），无法按线查看在线与容量。

本设计一次补齐两件事：**（A）** 让 DeepSeek 密钥在线上可正确配置、可自检、失败可区分，并把「每个 NPC/Agent 的驱动模式（模型 / 本地规则）+ 失败原因」下发到玩家端与后台；**（B）** 引入「分线（shard/room）」模型：可配置容量的多实时进程、凭证绑定线路、满员自动换线、全满时排队与只读观战、跨进程的角色/Agent 归属与在线名册、全局模型配额闸门，以及管理后台按线查看在线与容量。

设计坚持三条兼容底线：**（1）单机一键版（`backend.app`，`BAY_GUESTS`、SQLite、进程内 `Presence`）默认单线单进程，行为与现在完全一致**；**（2）WS 协议 v2 只做可选字段扩展，旧客户端忽略新字段仍可工作**；**（3）不把任何密钥、密钥片段、原始模型响应写入日志、快照或 WS 帧**。

---

## 2. 背景与证据（现状逐条核对）

### 2.1 线上实测（Evidence）

| 来源 | 观察 | 结论 |
|---|---|---|
| `ws_probe2.py` / `ws_probe3.py` | 登录后用真凭证连 `wss://aragonworld.online/ws/town`，`state` 帧 `deepseek: false` | 实时服务未读到模型密钥 |
| 线上前端 `Daily.tsx` | 显示「当前实时服务器尚未配置 DeepSeek。仍可使用『咖啡馆之约』里的内置助手」 | 与 `deepseek:false` 一致 |
| 线上 `life.npcs` | 仅 6 个常驻系统居民（Mia/Pip/Kai/Coco/Leo/Mochi） | 没有真正模型驱动的在线 Agent |
| 线上观察 | `online` 仅 1–2，无法真实压测到 32 上限 | 容量结论来自源码，**provenance=inferred** |
| `backend/world.py:156-157` | `if len(self.residents) >= 32: raise OverflowError("Town is full")` | 硬上限 32，无分线/换线/排队 |
| `deploy/README.md:178` | 「本版每个房间只运行一个游戏进程，Redis 共享在线快照，不负责分布式模拟」 | 单进程权威模拟 |

### 2.2 源码现状（逐文件核对，实施以符号名定位，行号仅参考）

| 位置 | 现状 | 影响 |
|---|---|---|
| `backend/brain.py:42-49` `secret()` | `BAY_AGENT_DISABLED=1` → `""`；否则 `DEEPSEEK_API_KEY` 优先，其次读 `BAY_AGENT_KEY_FILE`（compose 设 `/run/bay/deepseek.key`，默认 `.local/agent/deepseek.key`）；文件不存在 → `""` | 只返回字符串，**无法区分「未挂载文件 / 文件为空 / 文件不可读 / 被禁用 / 环境变量」**；`game.run_world()` 只做 `state.world.brain.key = secret()`，没有任何启动自检日志 |
| `deploy/compose.yml:64-79` `game` | `BAY_AGENT_KEY_FILE: /run/bay/deepseek.key`，卷 `../.local/agent:/run/bay:ro`，`BAY_ROOM` 来自 `x-common` | 线上必须在**实时服所在主机**的 `<repo>/.local/agent/deepseek.key` 写入密钥；若目录不存在 Docker 会创建空目录 → 文件缺失静默降级 |
| `backend/world.py:175-185` `summary()` / `223-258` `publish()` | `deepseek=bool(self.brain.key)` 一个布尔 | 只能表达「有无」，不能表达「为何没有」与「当前是模型还是规则」 |
| `backend/director.py:179-191` `driver()` | 返回中文状态串：`已暂停/手动/思考中/调度异常/本地规则/本地降级/m.source`；`m.source ∈ {本地规则, DeepSeek}`；`m.fallback` 存失败原因（`未获得模型调用额度`、模型错误文案） | 仅后台 `Npcs.tsx`/`Agents.tsx` 消费；玩家端 `Daybook` 只显示裸字符串（`Daily.tsx:110`），`Delegate` 只看布尔 `town.deepseek`（`Daily.tsx:12-13`） |
| `backend/director.py:146-177` `locals_tick()` | 把 `driver=self.driver(k,p)` 写入 `life.npcs[k]` | 玩家端 `life.npcs[].driver` 已有字段，缺「模式/原因」结构 |
| `backend/director.py:76,470-473` | `allow_models`；`sync()` 里 `if not self.allow_models: cfg["models"]=False` | 本地版强制禁用自动模型；线上不受此限，但 `cfg["models"]` 默认 `False`（`agency_store.Options`），必须在后台开启「自动调用」并填单价/日预算 |
| `backend/director.py:688-714` `ask()` | `not policies[k]["model"] or not brain.key or not config["models"] or now < next_call or not config["hourly"]` → `False` | 模型路径的所有「不调用」原因没有结构化出口；`next_call = now + 3600/hourly` 与 `sum(pending) >= parallel` 是**进程内**配额 |
| `backend/world.py:150-173` `join()` | 硬编码 32；找不到出生点也 `OverflowError("No open spawn point")` | 两种失败共用 `OverflowError` → 同一关闭码 `1013` |
| `backend/game.py:162-212` `admit()` | `Admission` 含 `ticket`/`attach`；`store.consume(ticket)` 单次消费后入场；`live()` 关闭码 `1008/1013/4001/4002` | 凭证不绑定线路；消费即销毁，若被错误线路消费无法恢复 |
| `backend/store.py:168-176,552-602` `issue()/consume()` | `bay_admissions(digest, session, character, kind, expires)`；`consume` 用 `DELETE … RETURNING` | 需要新增线路绑定列并做「错线不消费」 |
| `backend/common.py:61-91` `Presence` | 单 key `bay:v2:town:{BAY_ROOM}`，`set(..., ex=6)`；`read()` 返回单快照 | 多线后需要房间索引（名册）与按线快照读取 |
| `backend/api.py:98-112,275-297` | `live(req)` 单快照；`/api/health` 只报单一 `online`；`/api/admin/agents`、`/api/admin/npcs` 只读单快照 | 管理后台无「按线查看在线与容量」；健康检查无法反映多线 |
| `backend/game.py:304-306` `/health` | `{"status":"ok","online":len(world.residents)}` | 实时进程无法自报表「我是哪条线、容量多少、模型是否就绪」 |
| `deploy/gateway.conf:117-131` `/ws/` | 单一 `proxy_pass http://__UPSTREAM__:__GAME_PORT__`；`proxy_read_timeout 1h`（显式） | 多线需要按路径路由到不同 game 端口 |
| `apps/game-web/src/api.ts:52-56,155-239,274-283` | `new URL('/ws/town', endpoints.ws)`；`disconnected(code)` 把 `1013` 映射为「小镇已满，请稍后再试」 | 客户端不携带线路、无换线重试、无排队/观战入口 |
| `packages/protocol/index.ts:240-247,292-322,335-357` | `Town.deepseek: boolean`；`ServerEvent['state']` 含 `deepseek`；`Resident` 无驱动模式字段；`Overview.world` 只含单快照 | 共享类型需向后兼容扩展 |
| `apps/admin-web/src/main.tsx:40-58,285-291,354-377` | 页签：概览/实时地图/账号与角色/在线 Agent/…；`rows` 来自 `data.world.residents` + `life.npcs` | 后台需要 `world.rooms[]` 与房间切换/容量展示 |

---

## 3. 设计目标与非目标

### 3.1 目标

| 编号 | 目标 | 可验收的判据 |
|---|---|---|
| G1 | 线上模型可配置且可自检 | 运维按文档放置密钥并重启 `game` 后，`GET /health`（实时服）、`/api/health`、WS `state.deepseek === true`，且 `deepseekReason === null` |
| G2 | 每个 NPC / Agent 的驱动模式与失败原因对玩家可见 | 玩家端 `Daybook`、`AgentCenter` 每个居民显示「模型 / 本地规则」模式标签，降级时显示中文原因；`Delegate` 在未配置/已关闭/额度为零时显示对应原因，而非只有一句笼统提示 |
| G3 | 可配置容量的多线实时服务 | `BAY_ROOMS` 与每线 `BAY_CAPACITY` 生效；第 1 条线满员时新玩家被分配/自动换线到有空位的线，且入场凭证与线路绑定 |
| G4 | 全满时有排队与只读观战 | 所有线满员时玩家进入排队（有位置显示与预计等待）或观战（只读 `state` 帧，不能输入；不计入容量） |
| G5 | 角色/Agent 的跨进程调度归属 | 每条线只绑定/恢复归属本线的角色与托管 Agent；Redis 名册含所有线的车次/在线/容量；同一角色同一时刻只被一个进程持有（DB 租约） |
| G6 | 管理后台按线查看在线与容量 | `/api/admin/overview` 返回 `world.rooms[]`；后台「概览 / 实时地图 / 在线 Agent」可按线筛选或查看每线在线数、容量、驱动分布 |
| G7 | 全局模型配额与预算不因多线而失效 | 每小时自动调用上限与日费用上限跨进程统一：沿用既有 `agency_store.reserve()`（共享 DB `usage` 表按 `stamp > t-3600` 全表计数小时次数、按 `day_start(t)` 统计日费用，`locked(c)` / `BEGIN IMMEDIATE` 串行预留），多线天然共享，任一线不超发；`ask()` 只保留进程内 `next_call` 节流 |

### 3.2 非目标

- 不改账号/角色/经济/住宅/社交的持久化语义；不引入新数据库引擎或消息中间件（继续用现有 PostgreSQL/SQLite + Redis）。
- 不做「跨线无缝迁移」：换线是「断开→重新分配→重新入场」；房间内临时状态（约见、队伍、报价、住宅室内）不跨线保留（沿用现有「进程重启即失效」语义）。
- 不实现跨线实时见面/交易：不同线是不同模拟世界，互动只在同线生效。
- 不改变模型提示词、`deepseek-flash` 模型与手动单次委托的既有额度语义。

---

## 4. 技术设计 A —— 模型配置、可观测与玩家端驱动展示

### 4.1 密钥状态：从「字符串」升级为「带原因的状态」

新增一个不可变 dataclass（放在 `backend/brain.py`，约 20 行）：

```python
@dataclass(frozen=True)
class KeyState:
    key: str          # 真实密钥，仅留在进程内，不出现在任何输出/日志
    source: str       # "env" | "file" | "none"
    reason: str | None  # 固定中文枚举之一，见下表
```

`secret()` 保持签名与返回值不变（向后兼容），内部改为调用新的 `key_state()`：

```python
def key_state() -> KeyState:
    if os.getenv("BAY_AGENT_DISABLED") == "1":
        return KeyState("", "none", "模型调用已被 BAY_AGENT_DISABLED 关闭")
    env = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if env:
        return KeyState(env, "env", None)
    default = Path(__file__).resolve().parents[1] / ".local/agent/deepseek.key"
    file = Path(os.environ.get("BAY_AGENT_KEY_FILE", str(default)))
    if not file.exists():
        return KeyState("", "none", f"未找到密钥文件 {file}")
    try:
        text = file.read_text(encoding="utf8").strip()
    except OSError:
        return KeyState("", "none", f"无法读取密钥文件 {file}")
    if not text:
        return KeyState("", "none", f"密钥文件为空 {file}")
    if "\n" in text or len(text) < 16:
        return KeyState("", "none", f"密钥文件格式无效 {file}")
    return KeyState(text, "file", None)
```

`reason` 是固定枚举（`Breeze/Bay` 不泄露密钥，不出现路径以外的系统信息；路径本身无害且便于排障）：

| reason 枚举（前缀） | 触发条件 | 排查指引 |
|---|---|---|
| `模型调用已被 BAY_AGENT_DISABLED 关闭` | 环境变量 `BAY_AGENT_DISABLED=1` | 去掉该变量并重启 game |
| `未找到密钥文件 <path>` | `BAY_AGENT_KEY_FILE` 指向的文件不存在（常见：宿主机 `.local/agent` 不存在被 Docker 建成了空目录） | 在实时服主机执行 `python deploy/set_agent_key.py`（或手工写入文件）后 `docker compose restart game` |
| `无法读取密钥文件 <path>` | 权限不足（容器内 uid 无法读取挂载文件） | 放宽只读挂载权限或在宿主机改为可读 |
| `密钥文件为空 <path>` | 文件 0 字节或只有空白 | 重新写入密钥 |
| `密钥文件格式无效 <path>` | 多行或过短（<16 字符） | 重新写入单行密钥 |

`game.run_world()` 里：

```python
state.world.brain.apply(key_state())  # 写入 self.key 与 self.key_state
logging.getLogger("bay.ai").info(
    "model.key source=%s configured=%s reason=%s",
    state.world.brain.key_state.source,
    bool(state.world.brain.key),
    state.world.brain.key_state.reason or "-",
)
```

`Brain.__init__` 增加 `self.key_state = KeyState("", "none", "未初始化")`，由 `apply()` 替换；`world.brain.key = secret()` 的老写法在 `Brain.key` 上保留 setter（或保留普通属性并同步 `key_state`），避免单测直接赋值 `brain.key = "x"` 的老用例失效——实施约定：**先把 `self.key_state = KeyState("", "none", "未初始化")` 赋好，再执行 `self.key = key`**（v2 修订，避免 setter 首行访问 `key_state` 报 `AttributeError`）；直接赋值 `brain.key` 时 `key_state` 视为 `KeyState(value, "env" if value else "none", None if value else "未配置")`，用一个只读属性读 `key`、一个 setter 同步即可。`key_state()` 中对文件内容先 `strip()` 再判空，再判 `"\n" in text or len(text) < 16`（v2）。

启动时**不要**把 `reason` 的路径细节放进 WS 帧或管理后台（只放给玩家可读的短句），`/health` 里放完整 reason（运维可见）。为避免在 WS 帧暴露文件路径，映射函数 `public_reason()` 把「密钥文件…」类统一折叠为「服务端未配置密钥」；`/health` 与启动日志保留完整原因。

### 4.2 `/health` 与 `/api/health` 的诊断字段

实时服 `backend/game.py` 的 `/health`：

```json
{
  "status": "ok",
  "online": 12,
  "room": "breeze",
  "capacity": 32,
  "shards": 3,
  "deepseek": true,
  "deepseekSource": "file",
  "deepseekReason": null,
  "agentModels": false,
  "version": "<VERSION>"
}
```

- `deepseek` / `deepseekSource` / `deepseekReason` 来自 `brain.key_state`（`reason` 完整版）。
- `agentModels` 来自 `world.director.config["models"]`（自动规划开关，仅当 `director` 存在时；本地版恒 `false`）。
- `online` 仍表示占用容量的居民数（`len(world.residents)`，不含观战者、不含常驻 NPC 之外的独立计数；沿用现有语义）。
- **`version`（v2 修订）**：不硬编码，统一由 `backend/common.py` 导出一个模块常量 `VERSION = "0.9.1"`（与 `package.json` 当前版本一致，发版时同步升级；`application()` 的 `version=VERSION` 也改用它），`/health` 与 `/api/health` 都读同一个常量。示例里写 `<VERSION>` 表示运行时值。
- **业务 API `GET /api/health` 扩展（v2 修订）**：`online` 为所有线之和，新增 `rooms: [{room, online, capacity, status}]`，`world_available` 为任一线快照新鲜；由新的 `live_all(req)` 计算，并明确两种运行模式的分支：
  - **本地一键版**（`hasattr(req.app.state, "world")`，无 Redis）：直接从 `req.app.state.world.summary()` 构一条线 `{room: BAY_ROOM, online: len(summary["residents"]), capacity: world.capacity, status: online>=capacity ? "full" : "open"}`；`snapshots = {room: summary}`。
  - **分服版**（有 `presence` 无 `world`）：`rooms = presence.rooms()`；`snapshots = {r["room"]: presence.read(r["room"]) for r in rooms if r["status"] != "offline"}`。
  - 返回 `{"status": "ok", "online": sum(r["online"]...), "world_available": any(...), "version": VERSION, "rooms": [...]}`；`checks/test_api.py:91` 的单线断言 `online == 1` 在单机版仍成立（单房间之和等于原值）。

### 4.3 统一的驱动描述符 `DriverState`

新增一个**唯一计算入口** `driver_state(k, p) -> dict`（放在 `backend/director.py`，替换 `driver()` 的内部实现）。**v2 修订：`driver()` 必须继续返回旧的词表**，因为 `apps/admin-web/src/Npcs.tsx:234-254` 按 `driver === 'DeepSeek'` / `'本地降级'` / `includes('异常')` 上色并显示，`apps/admin-web/src/Agents.tsx:179` 显示 `r.driver`，`checks/test_npcs.py:155` 断言 `runtime["driver"] == "DeepSeek"`；不能把 `driver()` 变成新 label 的薄包装。

```python
def driver_state(self, k, p) -> dict:
    m = self.minds.get(k)
    if not p.autonomous:
        return {"mode": "paused" if k in self.locals else "manual",
                "label": "已暂停" if k in self.locals else "手动", "reason": None}
    if m is None:
        return {"mode": "idle", "label": "未绑定", "reason": None}
    if m.pending:
        return {"mode": "thinking", "label": "思考中", "reason": None}   # v2 修正为 thinking
    if db.now() - m.heartbeat > 10:
        return {"mode": "error", "label": "调度异常", "reason": "调度心跳超时"}
    policy = self.policies.get(k, {})
    reason = self.block_reason(k, policy)   # 见下，返回固定枚举或 None
    if reason:
        return {"mode": "rules", "label": "本地规则", "reason": reason}
    if m.fallback:
        return {"mode": "rules", "label": "本地规则", "reason": m.fallback}
    if m.source == "DeepSeek":
        return {"mode": "model", "label": "模型（DeepSeek）", "reason": None}
    return {"mode": "rules", "label": "本地规则", "reason": None}

def driver(self, k, p):   # 旧词表，兼容 Npcs.tsx / Agents.tsx / test_npcs.py
    s = self.driver_state(k, p)
    return {
        "paused": "已暂停", "manual": "手动", "idle": "未绑定",
        "thinking": "思考中", "error": "调度异常",
        "model": "DeepSeek",
        "rules": "本地降级" if s["reason"] else "本地规则",
    }[s["mode"]]
```

**`driver()` 旧词表映射（v2 新增，冻结）**：

| `driver_state().mode` | `driver()` 返回值 | 与现状/测试的关系 |
|---|---|---|
| `paused` | `已暂停` | 与 `director.py:182` 一致 |
| `manual` | `手动` | 与 `director.py:182` 一致 |
| `thinking` | `思考中` | 与 `director.py:184` 一致 |
| `error` | `调度异常` | 与 `director.py:186` 一致；`Npcs.tsx` 的 `includes('异常')` 继续命中（橙色） |
| `model` | `DeepSeek` | `Npcs.tsx` 蓝色分支、`Agents.tsx`、`test_npcs.py:155` 全部继续成立 |
| `rules` 且 `reason` 非空（配置/密钥/额度/预算等阻断） | `本地降级` | 对应旧 `driver()` 的「本地降级」分支；`Npcs.tsx` 橙色继续命中 |
| `rules` 且 `reason` 为空（模型不可用但无阻断项，或刚回退） | `本地规则` | 与旧 `driver()` 一致 |
| `idle` | `未绑定` | 新增值，仅后台 `Agents.tsx` 可能显示；旧代码无比较，兼容 |

后台与协议**优先读 `driverMode`/`driverReason`**，`driver` 只作展示与旧测试兼容。`checks/test_npcs.py` 无需修改即可继续通过（`driver == "DeepSeek"` 时 `mode == "model"`）。

`block_reason(k, policy)` 是把 `ask()` 中静默 `False` 的原因显式化的位置（`ask()` 内部保留原来的短路条件以保证行为不变，但其对应的「是否被阻断」由此函数统一给出，供 UI 展示）：

| 顺序 | 条件 | reason 固定文案 |
|---|---|---|
| 1 | `not self.config["models"]` 且 `not self.allow_models` | 「单机版仅使用本地规则」 |
| 2 | `not self.config["models"]` | 「后台未开启自动模型调用」 |
| 3 | `not policy.get("model", True)` | 「该角色未授权模型规划」 |
| 4 | `not self.w.brain.key` | 「服务端未配置模型密钥」 |
| 5 | `not self.config["hourly"]` | 「每小时自动调用额度为零」 |
| 6 | `self.config["models"]` 且 `dayCost <= 0` | 「未设置每日模型费用上限」 |
| 7 | `m.fallback` 为「已用完本小时模型额度」（由 `reserve()` 的 `达到每小时限额` 映射，见下） | 「已用完本小时模型额度」 |
| 8 | `m.fallback` 为「当日模型预算不足」（由 `reserve()` 的 `今日剩余预算不足` 映射） | 「当日模型预算不足」 |
| 9 | 其余（正在冷却 `now < next_call`、并发 `parallel` 已满、`now < m.model_due`） | `None`（不视为故障，不展示原因） |

> **v2 修订（R3）**：删除 v1 的「Redis 全局小时配额 `INCR/DECR`」方案。原因是既有 `backend/agency_store.py:417-454` 的 `reserve()` 已经在**共享数据库**的 `usage` 表上，以 `locked(c)` / `BEGIN IMMEDIATE` 串行统计「最近 3600 秒全表记录数（`calls`）」与「当日 `day_start(t)` 起费用合计（`cost`）」，并与 `cfg["hourly"]`、`cfg["dayCost"]` 比较后再插入 `pending` 行——它本身就是**跨进程全局**的小时计数与日费用闸门。`Director.ask()` 里的 `self.config["hourly"]` 只是进程内提前闸，每进程 `3600/hourly` 秒最多一次（`next_call`）。再加一层 Redis 计数器会重复计数，且只在超限时回退、在 `reserve()` 拒绝/请求失败时不回退，导致虚耗与两套口径漂移。故第 7/8 条直接读取 `m.fallback`（`reserve()` 写入 `feedback["error"]`），不再新增任何 Redis 配额键或环境变量。

`m.fallback` 来自 `infer()` 的 `feedback["error"]`（`backend/autonomy.py:113-118`：「模型服务 HTTP xxx」「模型超时」「模型连接或返回格式异常」）与 `reserve()` 的 `feedback["error"]`（`backend/agency_store.py:444-446`：「达到每小时限额」「今日剩余预算不足」）。`ask()`/`think()` 写入 `m.fallback` 时统一经 `FALLBACK_MAP` 清洗为**固定枚举**（保证不会把模型原始响应、HTTP 状态码细节或内部异常堆栈送入 WS 帧）：

| 来源文本（v1 源码核对） | 固定枚举（写入 `m.fallback` / `driverReason`） |
|---|---|
| `模型服务 HTTP 401` | 「模型密钥无效」 |
| `模型服务 HTTP 402` | 「模型余额不足」 |
| `模型服务 HTTP 429` | 「模型限流」 |
| `模型服务 HTTP <其他>` | 「模型响应无效」 |
| `模型超时` / `模型连接或返回格式异常` | 「模型网络超时」 / 「模型响应无效」 |
| `达到每小时限额`（`reserve()`） | 「已用完本小时模型额度」（含「模型额度」字样，与第 7 条一致） |
| `今日剩余预算不足`（`reserve()`） | 「当日模型预算不足」（保留「预算」二字，`checks/test_npcs.py:172` 的 `"预算" in fallback` 继续通过） |
| `未获得模型调用额度`（`think()` 兜底） | 「未获得模型额度」 |

清洗函数 `clean_fallback(text) -> str` 放在 `backend/director.py`，对未知文本统一返回「模型响应无效」；`db.reserve()` 的 `feedback["error"]` 文本本身不改（避免影响其它调用方），由 `think()` 读取时映射。

`overview()`（后台行）保留现有 `driver`/`fallback` 字符串，并追加 `driverMode`、`driverReason` 两字段；`private(p)`（WS `self`）追加：

```python
"ai": {
    "mode": ds["mode"], "label": ds["label"], "reason": ds["reason"],
    "model": "deepseek-flash", "configured": bool(self.w.brain.key),
    "global": {
        "enabled": bool(self.config["models"]),
        "reason": self.block_reason(k, self.policies.get(k, {})) if ... else None,
        "hourly": self.config["hourly"],
    },
}
```

注意：只有**托管/系统居民**才有 `m`；手动玩家不需要驱动原因，但 `Delegate` 需要全局状态。
`driver:{model,rules}` 分布（名册与 `/api/rooms`，见 §5.2）**只统计有 `mind` 的被调度角色**（6 个系统居民 + 托管 Agent），不是全部在线人数；管理端标签写「驱动分布（托管角色）」（v2 补充，R14）。

### 4.4 WS `state` 帧与 `life.npcs` 的扩展（向后兼容）

`world.summary()` 与 `world.publish()` 的 `state` 帧保留 `deepseek: bool`，新增：

```json
"deepseek": true,
"deepseekReason": null,
"ai": {
  "model": "deepseek-flash",
  "configured": true,
  "auto": true,
  "hourly": 600,
  "blocked": null
}
```

`publish()` 的 `state` 帧 `life.npcs[]` 每个居民在 `driver` 之外新增：

```json
"driver": "本地规则",
"driverMode": "rules",
"driverReason": "服务端未配置模型密钥"
```

- `driverMode ∈ {"model","rules","paused","manual","thinking","error","idle"}`（v2：补 `idle`；`mode:"thinking"` 对应 `m.pending`，见 §4.3）。非主线路的 6 个静态居民由 `Director.locals_tick()` 补写 `paused` + `driverMode:"paused"` + `driverReason:"主线路居民"`（§5.5(2)）。
- `life.npcs` 在 `Director.locals_tick()` 中构造（`director.py:146-177`），改由 `self.driver_state(k, p)` 统一写入 `driver`/`driverMode`/`driverReason`。
- `summary()["agents"]` 的行（后台/Redis 快照）同样追加 `driverMode`、`driverReason`。
- 兼容性：字段均为**新增可选**；旧前端忽略即可。`packages/protocol` 的 `Citizen` 增加可选 `driver?: string; driverMode?: DriverMode; driverReason?: string | null`；`Activity` 增加可选 `ai?: AgentAi`（对应 WS 的 `self.ai`）；`Town` 增加 `deepseekReason?: string | null; ai?: TownAi`（对应顶层 `ai`）；`ServerEvent['state']` 同步；`Resident` 不变（驱动信息在 `life.npcs` 与 `self.ai`，避免每居民每帧放大帧体）。`AgentAi` 与 `TownAi` 是**两个**类型（v2，R17）：`AgentAi = { mode: DriverMode; label: string; reason: string | null; model: string; configured: boolean; global: { enabled: boolean; reason: string | null; hourly: number } }`，`TownAi = { model: string; configured: boolean; auto: boolean; hourly: number; blocked: string | null }`。

### 4.5 玩家端展示（`apps/game-web`）

1. **`Daily.tsx` → `Delegate`**：把 `if (!town.deepseek)` 的判断改为根据 `town.deepseek` + `town.ai` + `town.deepseekReason` 输出具体原因：
   - 未配置：显示 `town.deepseekReason ?? '当前实时服务器尚未配置 DeepSeek'`，并保留「仍可使用咖啡馆之约里的内置助手」提示；
   - 已配置但全局未开启自动调用：提示「服务器已配置 DeepSeek；手动单次委托可用」；
   - 已配置：维持原有表单，并在按钮下方显示 `deepseek-flash` 与「服务器额度」说明（现状已有）。
2. **`Daily.tsx` → `Daybook`**：在居民行 `{npc.name}` 与 `{npc.driver}` 处改为渲染统一小组件 `<DriverBadge npc={npc} />`：
   - `model` → 蓝色标签「模型 · DeepSeek」；
   - `rules` → 灰色标签「本地规则」，若 `driverReason` 非空则在其后附一行 `<small title={reason}>{reason}</small>`；
   - `paused/manual/thinking/error` 各有独立标签；`error` 橙色。
   - 标签需带稳定选择器：`data-driver={npc.id}` + `data-driver-mode={npc.driverMode}`，供浏览器回归断言使用。
3. **`AgentCenter.tsx`**：`town.self.ai` 存在时，在动态区显示自己的驱动模式与降级原因（「当前由本地规则驱动：后台未开启自动模型调用」），让开启全天托管后玩家知道是否真的在调模型。
4. **`Adventure.tsx`** 头顶居民概览（`town.life.npcs.map`）追加同上小标签。
5. 新增小组件 `apps/game-web/src/Driver.tsx`（约 40 行，无额外依赖），供上述四处复用；样式追加到 `agency.css`（或新的 `driver.css`），不新建 CSS 框架。

### 4.6 线上配置操作（部署侧）

由于 compose 只在 `game` 容器挂载 `../.local/agent:/run/bay:ro` 并设置 `BAY_AGENT_KEY_FILE=/run/bay/deepseek.key`，补齐配置的**基本步骤**（写入 `deploy/README.md` 的「DeepSeek 服务端配置」小节与 `README.md`）：

1. 登录实时服主机（`inkclaw-sg`），进入仓库根，执行 `python deploy/set_agent_key.py`（交互式写入 `.local/agent/deepseek.key`）。若宿主机 `.local/agent` 目录不存在，先建目录；脚本已关闭回显且目录在 `.gitignore`。
2. `docker compose -f deploy/compose.yml restart game`（只重启实时服，不能只 restart api）。
3. 校验：`curl -s https://aragonworld.online/api/health` 中 `rooms[].online` 正常、实时服 `docker compose ... exec game python -c "…"` 或经网关读 `/health` 对应字段；再以测试角色连 `wss://aragonworld.online/ws/town` 确认 `state.deepseek === true`。
4. 打开管理后台「全天托管」→「模型与费用」：填写实际输入/输出单价（元/百万 Token）与每日自动调用费用上限，开启「自动调用」并保存。**仅配置密钥不会自动产生付费调用**——`agency_store.Options.models` 默认 `False`，这是现设计的安全闸门，必须保留；在两处都完成后，居民 `driver` 才会出现「模型（DeepSeek）」。
5. 备选：也可在 `deploy/.env` 设置 `DEEPSEEK_API_KEY=…`（只传入 api/game 容器；`x-common` 默认不透传，需在 `game.environment` 显式补 `${DEEPSEEK_API_KEY:-}`），或修改 `BAY_AGENT_KEY_FILE` 指向其他只读挂载路径。推荐文件方式。

### 4.7 线上验证与失败排查（可观测性）

- 启动日志 `bay.ai` info 一行：`model.key source=file configured=True reason=-`。
- `GET /health` 的 `deepseekReason` 给出精确枚举（例如 `未找到密钥文件 /run/bay/deepseek.key`）。
- 管理后台「NPC 管理」卡片：`driver` 标签（DeepSeek 蓝 / 本地规则 灰 / 本地降级 橙）与 `fallback` 文案继续工作（`Npcs.tsx:232-280`），并增加 `driverReason` 的 tooltip。
- 玩家端：`Daybook` 每居民标签 + 原因。

---

## 5. 技术设计 B —— 多线、容量、排队/观战与跨进程调度

### 5.1 总体架构

```
                     ┌──────────────────────────────────────────────┐
  Browser/Agent ────▶│ nginx gateway (deploy/gateway.conf)           │
   /api/*            │  /api/  -> api:18082                          │
                     │  /ws/town            -> game-1 (breeze)       │
                     │  /ws/town/shard-2    -> game-2 (shard-2)      │
                     │  /ws/town/shard-3    -> game-3 (shard-3)      │
                     └───────┬───────────────┬──────────┬───────────┘
                             │               │          │
                 ┌───────────▼───┐  ┌────────▼───┐ ┌────▼──────┐
                 │ game-1 (breeze)│  │game-2      │ │game-3     │
                 │ World + Director│  │World+Dir   │ │World+Dir  │
                 │ capacity=32    │  │capacity=32 │ │capacity=32│
                 └──────┬─────────┘  └─────┬──────┘ └─────┬─────┘
                        │  Redis (bay:v2:rooms 名册 + bay:v2:town:<room> 快照
                        │         + bay:v2:queue；模型小时配额走 DB usage 表，见 §5.5)
                        ▼
                 ┌──────────────────────────────────────────────┐
                 │ PostgreSQL/SQLite: bay_admissions(+room,spectate) │
                 │  bay_agent_rooms(角色→线路归属租约)         │
                 └──────────────────────────────────────────────┘
```

**线路（room/shard）**：每个实时进程仍只有一个 `World`、一个 `Director`，但 `BAY_ROOM` 现在是**全局唯一线路 ID**（如 `breeze`、`shard-2`、`shard-3`），`BAY_CAPACITY` 是每线容量（默认仍 32）。单机版与未配置 `BAY_ROOMS` 的部署退化为「单线」，不新增任何必填环境变量。

新增环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `BAY_ROOMS` | 空（单线） | 多线清单 `breeze:32,shard-2:32,shard-3:32`（room:capacity）。部署在 api 与所有 game 进程，必须一致。`BAY_ROOM` 是**本进程**的线路 ID，须出现在 `BAY_ROOMS` 中（否则启动即报错退出，早失败）。解析函数 `room_list()` 放 `backend/common.py`：为空时返回 `[(BAY_ROOM, room_capacity(BAY_ROOM))]` |
| `BAY_CAPACITY` | 32 | 单线容量（未写进 `BAY_ROOMS` 或单线时使用）。**v2 容量唯一解析：`room_capacity(room)`**（R6）= 若 `BAY_ROOMS` 给出该 room 的容量则用该值，否则 `int(BAY_CAPACITY)`（默认 32）。api（名册 / `/api/rooms` / `issue` 选线）与 game（`World(capacity=room_capacity(BAY_ROOM))`）必须调用同一个函数，避免「名册说 48 人、World 只收 32 人」 |
| `BAY_QUEUE_LIMIT` | 64 | 全满时全局排队上限（Redis `ZCARD`） |
| `BAY_SHARD_FALLBACK` | 1 | 满员时客户端是否自动换线（1 是，0 只用排队/观战） |
| `BAY_PUBLIC_WS` | 空 | 前端提示用（可选），实际由前端 `endpoints.ws` 拼接路径 |

> 注：v1 列出的 `BAY_MODEL_HOURLY_SHARED` 与 Redis `bay:v2:quota:model:<hour>` 在 v2 删除（R3）——`agency_store.reserve()` 已按共享 DB 的 `usage` 表做全局小时计数与日费用闸，详见 §4.3 与 §5.5(4)。

**WS 路径与服务端路由（v2 新增，R2）**：分线后客户端连接 `/ws/town/<room>`（主线路仍可连 `/ws/town`）。当前 `backend/game.py:215` 只有 `@router.websocket("/ws/town")`，网关把 `/ws/town/shard-2` 原样转发到 `game-2` 会 404。故本设计规定：
- `backend/game.py` 新增第二条路由 `@router.websocket("/ws/town/{room}")`，与现有 `@router.websocket("/ws/town")` 共用同一个处理函数 `live(socket, room=None)`：`room is None` 视为 `os.getenv("BAY_ROOM", "breeze")`；`room != 本进程 BAY_ROOM` 时立即发一帧 `{"type":"rejected","reason":"wrong_room","room":<本进程线路>}` 并 `close(code=4010)`（客户端按 `rejected.room` 重连 `roomPath(room)`）；主线路同时接受 `/ws/town` 与 `/ws/town/<primary>` 两条路径，兼容旧前端与旧 Agent 客户端。
- 网关 `location /ws/town/<room>` **原样 `proxy_pass http://__UPSTREAM__:<port>`**（不加尾斜杠、不改写 URI），让 `game` 收到完整路径去匹配上面的路由。
- `examples/agent.py:45` 的 `--url` 与 `examples/town.py` 默认仍指向主线路 `/ws/town`，无需改动；多线时代传 `--url ws://.../ws/town/<room>` 即可。

### 5.2 线路注册表与全局在线名册（Redis 数据模型）

`Presence` 扩展为「房间感知」：

| Redis key | 类型 / 过期 | 写入者 | 读法 |
|---|---|---|---|
| `bay:v2:town:<room>` | String(JSON)，`ex=6`（现状保留） | 各线 `heartbeat()` | `Presence.read(room)` |
| `bay:v2:room:<room>` | String(JSON) `{room, online, capacity, wsPath, updated, deepseek, driver}`，`ex=6` | 各线 `heartbeat()` 每 1 秒：`SET bay:v2:room:<room> <json> EX 6`，同时 `SADD bay:v2:rooms <room>` | `Presence.rooms()` 按配置列表逐个 `GET`；缺失/过期即 `offline` |
| `bay:v2:rooms` | Set 成员（无 TTL） | 各线 `heartbeat()` 的 `SADD` | 仅用于发现「不在 `BAY_ROOMS` 配置里但曾注册过」的残留房间（`SMEMBERS - configured`，只读展示并标 `unconfigured`，不参与选线） |
| `bay:v2:queue` | ZSet：member=`<character_id>`，score=入队时间戳 | api `queue_add` / `queue_pop` | `ZRANGE`、`ZCARD`、`ZRANK`；读取时惰性清理：抽检 `bay:v2:queue:<character>` 不存在则 `ZREM` |
| `bay:v2:queue:<character>` | String `<queueId>:<room>`，`ex=120`（轮询续租） | api `queue_add` / `GET /api/queue/{queueId}` | 校验排队身份与续租 |
| `bay:v2:queue:owner:<queueId>` | String `<character>`，`ex=120`（与上键同租期） | api `queue_add` / 续租 | `GET /api/queue/{queueId}` 由 `queueId` 反查角色（v2 新增，R10） |

`Presence` 新增方法（均对 `self.redis is None` 的进程内模式做存在性降级：单机版仅返回本进程 `self.value` 构造的单线名册）：

```python
class Presence:
    def __init__(self): ...
        self.room = os.getenv("BAY_ROOM", "breeze")
        self.capacity = room_capacity(self.room)
    def publish(self, snapshot):           # 既有：写 bay:v2:town:<room>
    def publish_room(self, meta: dict):    # 新增：SET bay:v2:room:<room> EX 6 + SADD bay:v2:rooms
    def rooms(self) -> list[dict]:         # 新增：按配置列表 + 残留房间合并（见附录 A.1）
    def read(self, room: str | None = None) -> dict:  # 既有单参签名扩展，默认读 self.room
    def recommend(self, character: str, kind: str) -> str | None:  # 选线（§5.3）
    def queue_add(self, character: str, room: str) -> tuple[str, int]:  # (queueId, position)
    def queue_find(self, queue_id: str) -> tuple[str, str] | None:      # (character, room)
    def queue_position(self, character: str) -> int | None
    def queue_pop(self, character: str) -> bool
    def queue_size(self) -> int
    def touch_queue(self, character: str, queue_id: str) -> None:     # 续租两个键
```

`queue_add(character, room)` 的语义（v2 补齐，R10）：
1. 若 `bay:v2:queue:<character>` 已存在 → 沿用原 `queueId`，返回 `(queueId, 当前 ZRANK)`，不重复 `ZADD`（幂等）。
2. 否则生成 `queue_id = uuid4().hex[:16]`，依次 `ZADD bay:v2:queue NX <now> <character>`、`SET bay:v2:queue:<character> "<queue_id>:<room>" EX 120`、`SET bay:v2:queue:owner:<queue_id> <character> EX 120`，返回 `(queue_id, ZRANK)`。
3. `queue_size()` 先按上表规则惰性清理过期成员再 `ZCARD`。
4. 进程内模式（`self.redis is None`）：用 `self._queue` 字典与单调递增计数模拟同样的返回形状；单机版单线容量足够时不触发排队，测试可构造 `BAY_CAPACITY=0` 触发。

`rooms()` 返回列表按 `BAY_ROOMS` 顺序，每项：

```json
{
  "room": "shard-2", "online": 12, "capacity": 32, "status": "open",
  "wsPath": "/ws/town/shard-2", "updated": 1797522004.0,
  "deepseek": true, "driver": { "model": 3, "rules": 6 }
}
```

`status`：`open`（`online < capacity` 且快照新鲜）→ `full`（`online >= capacity` 且新鲜）→ `offline`（6 秒内无心跳）。`driver` 分布直接由 `summary()["agents"]` 的 `driverMode` 聚合（`payload` 已在 Redis 快照里，不需要新数据通道）。

`heartbeat()`（`backend/game.py`）在 `publish(world.summary())` 之外同时调用 `presence.publish_room({...})`；`summary()` 新增字段 `room`、`capacity`，使同一份快照即可支撑名册。

### 5.3 入场凭证绑定线路与「错线不消费」

**表结构变更**（`backend/store.py`，`passes` 表 + 迁移）：

```python
passes = sa.Table("bay_admissions", metadata,
    C("digest", sa.String, primary_key=True),
    C("session", sa.String, nullable=False),
    C("character", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("kind", sa.String, nullable=False),
    C("expires", sa.BigInteger, nullable=False),
    C("room", sa.String, nullable=False, server_default=""),   # 新增
    C("spectate", sa.Boolean, nullable=False, server_default=sa.false()),  # 新增
)
```

迁移：`ProfileStore.__init__` 的 `metadata.create_all` 只建缺失表不改列，因此新增 `_ensure_admission_columns(engine)`（在 `api_life` 建库路径调用一次，`store.py` 内私有函数；PostgreSQL 用 `ALTER TABLE bay_admissions ADD COLUMN IF NOT EXISTS …`，SQLite 用 `PRAGMA table_info` 检查后 `ALTER TABLE … ADD COLUMN`）。已有行默认 `room=''` 视为「通配线路」（升级瞬间未过期的 30 秒凭证仍可用），`consume` 判定规则见下。这个迁移是幂等的，和 `INDEXES` 的 `checkfirst=True` 风格一致。

`TicketRequest`（`backend/models.py`）扩展：

```python
class TicketRequest(Payload):
    kind: Literal["player", "agent"]
    character_id: str | None = None
    room: str | None = Field(default=None, max_length=32)   # 新增：None = 自动分配
    spectate: bool = False                                    # 新增
```

`ProfileStore.issue()`：

1. 计算目标线路：`room = request.room or presence.recommend(character, kind)`（`recommend` 按在线名册选：优先上次所在线且未满（`bay_agent_rooms` 查到且 status=open；该表见 §5.5），否则选 `online/capacity` 最低且 `status=open` 的线；全部满 → 返回 `None`）。`spectate=True` 且 `room is None` 时，固定取主线路（`room_list()[0][0]`），**允许选满线**（v2 定稿，R19）。`room is None` 且 `not spectate`：若 `queue_size < BAY_QUEUE_LIMIT` 则按 §5.6 返回 `202 {queued: true, position, queueId}`（内部调用 `presence.queue_add(character, room)`——此时 `room` 为空串表示任意线），否则 `HTTPException(503, "所有线路均已满，请稍后再试")`。
2. 签发 `ticket`，写入 `room`（`room or ''`）与 `spectate`；同时调用 `bay_agent_rooms.assign_room(character, room)`：仅在本角色没有**未过期租约**时更新/插入 `room` 归属（`INSERT … ON CONFLICT(character) DO UPDATE SET room=excluded.room, updated=now() WHERE lease_until < now()`），**绝不改动 `lease_owner/lease_until`**（`room` 为 `None` 时跳过）。这样玩家进入哪条线，其托管角色就归属哪条线（R7）。
3. 返回体保持 `{"ticket", "expires_in": 30, "v": 2}`，追加 `room`（签发到的线路，供前端决定 `roomPath`）与 `spectate`。

`ProfileStore.consume(ticket, room=None)` 签名扩展为可带 `room`（不传时保持旧语义）：

- 先做「只读窥视」：`SELECT digest, character, session, kind, expires, room, spectate FROM bay_admissions WHERE digest = :d AND expires > now()`。
- 若不存在或过期 → 返回 `None`（旧行为）。
- 若 `row.room` 非空且 `room` 给定且 `row.room != room` → **不销毁凭证**，返回特殊哨兵 `{"wrong_room": row.room}`。
- 否则执行原 `DELETE … RETURNING` + 会话/停用/角色校验（把校验放进同一个事务，`WHERE digest=… AND expires>now()`），返回 grant：**（v2，R11）成功返回 `dict(**row, kind=grant.kind, session=grant.session, room=grant.room, spectate=bool(grant.spectate))`**，在既有 `store.py:602` 的返回上补齐 `room`/`spectate` 两字段。
- `wrong_room` 哨兵**不删除**凭证行，因此同一张票随后在正确线路仍可消费一次；二次消费返回 `None`（T5 断言）。
- **`room=''` 的旧凭证**：通配任何线路；`game.admit` 仍把本进程线路作为 `room` 传入（`room=''` 不等于任何非空线路值，但判定条件是 `row.room` 非空才比较，故通配凭证在任何线都通过）。

> 竞态说明：窥视与删除之间若凭证被另一连接消费，`DELETE … RETURNING` 会返回空 → 仍返回 `None`（单次消费语义不变；最坏结果是玩家重试一次取票，不会重复入场）。

`backend/game.py` 的 `admit(state, msg)` 修改：

1. `Admission` 增加可选 `spectate: bool = False`（模型层）并与凭证的 `spectate` 取或；`Admission` 校验后调用 `store.consume(admission.ticket, room=os.getenv("BAY_ROOM", "breeze"))`。
2. `admit()` **统一返回四元组 `(resident | None, queue | None, session | None, spectate: bool)`**（v2，R4）：普通入场 `(actor, queue, session, False)`，观战入场 `(None, queue, None, True)`；`live()` 按 `spectate` 与 `resident is None` 分支。
3. `grant == {"wrong_room": r}` → 发送一帧 `{"type":"rejected","reason":"wrong_room","room":r}` 后 `close(code=4010, reason="wrong_room")`（`4010` 在新版前端映射为「自动重新取票到原线路」）。
4. grant 合法且 `grant["spectate"]` → 走观战入场（见 §5.7），不占用 `world.residents`。
5. grant 合法且非观战 → 若 `len(world.residents) >= world.capacity`（不再抛 OverflowError，而是 `raise TownFull`，见 §5.4）→ 发送 `{"type":"rejected","reason":"room_full","room":self_room,"rooms":presence.rooms()}` 后 `close(code=1013, reason="room_full")`。
6. `world.director.reconnect(grant)`（`director.py:420`）只在 `grant.get("room") in ("", self.room)` 时命中，否则返回 `None`（随后走正常入场路径；凭证绑定已保证不会错线）。

### 5.4 容量与 `World.join` 的精确改造

`backend/world.py`：

```python
class TownFull(Exception):
    """The current room has reached its configured capacity."""

class World:
    def __init__(self, data, capacity: int = 32):
        ...
        self.capacity = capacity
        self.spectator_queues: dict[int, asyncio.Queue] = {}   # 键=id(queue)，见 §5.7
    def join(self, request: Join):
        ...
        if len(self.residents) >= self.capacity:
            raise TownFull(f"Room full: {len(self.residents)}/{self.capacity}")
        ...
        else:
            raise OverflowError("No open spawn point")   # 保留 1013
```

- 读取容量：`game.run_world()` 里 `World(state.data, capacity=room_capacity(os.getenv("BAY_ROOM", "breeze")))`（**v2，R6**；`room_capacity` 来自 `backend/common.py`，与 api 名册同一函数：`BAY_ROOMS` 中该 room 的容量优先，其次 `BAY_CAPACITY`，默认 32）；`World.__init__` 的 `capacity` 有默认值 32，旧单测直接 `World(data)` 不受影响。
- `backend/game.py:254-262` 的异常映射保持 `OverflowError → 1013`（`No open spawn point`、`Storage temporarily unavailable`），新增 `TownFull → 先发 `rejected` 帧再 1013`（`live()` 的 `except` 增加 `TownFull` 分支）。
- `health()` 报告 `capacity` 与 `len(residents)`。
- 注意 `Director.sync()` 在 `self.w.join(...)` 恢复托管角色时捕获的是 `OverflowError`（`director.py:536`）→ 改为捕获 `(OverflowError, TownFull)`；`townFull` 时应**重试而不是 break**（`break` 会让后续角色都不恢复；改为把该角色本轮跳过并在下一次 `sync()`（0.6 s 后）重试，或记录 `pending_residents`）。设计选「跳过并记录 warn 日志，下一轮重试」，避免一个满线阻塞其他角色。
- 出生点网格（`world.py:158-170`）容量 32 时「No open spawn point」几乎不会先于 32 触发；容量调高（例如 48）时如果网格用尽，需要按 `for i in range(-ceil(capacity/5), ...)` 动态扩展或回退为环形偏移生成；本设计规定：将固定列表改为生成器 `spawn_points(capacity)`，半径随容量增长（`x = i * 2.25`，`i` 范围扩到 ±8），并保留原有优先顺序，保证容量 32 行为不变。

### 5.5 跨进程角色/Agent 调度与全局模型配额

**归属表**（新增 SQL 表，放在 `agency_store.py` 的 `meta` 里，随 `initialize()` 自动建表）：

```python
rooms = sa.Table(
    "bay_agent_rooms",
    meta,
    C("character", sa.String, primary_key=True),
    C("room", sa.String, nullable=False),
    C("lease_owner", sa.String, nullable=False),   # 进程实例id（hostname:pid:uuid）
    C("lease_until", sa.BigInteger, nullable=False),
    C("updated", sa.BigInteger, nullable=False),
)
sa.Index("ix_agent_rooms_room", rooms.c.room)
```

**本进程实例 ID**：`run_world()` 生成 `state.instance = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"`。

**绑定规则（`Director.bind(p)` 追加的守卫）**：

1. 角色 `k` 已被本 line 的 `Director.locals`（系统居民）或 `self.policies`（托管）覆盖时，`bind` 前先调用 `claim(k)`（`async def bind(self, p, force=False)`）：
   ```python
   def claim(self, k, force=False):
       # 成功返回 True；若租约属于其他在线实例且未过期则返回 False
       # force=True 用于玩家本人连接自己的角色：同一角色本就只允许一个控制者，
       # 直接覆盖租约（R7），不等待 15 s 过期。
       return db.claim(self.engine, k, self.room, self.instance, now()+15, force)
   ```
   `db.claim` 用一条 `INSERT … ON CONFLICT(character) DO UPDATE SET room=excluded.room, lease_owner=excluded.lease_owner, lease_until=excluded.lease_until WHERE bay_agent_rooms.lease_until < :now`（`force=True` 时省略 `WHERE`）（用 `RETURNING` 判断是否更新成功）。`Director.run()` 主循环每 0.6 s 里做一次 `renew`（把本进程持有的全部角色 `lease_until = now()+15`），以便任何进程崩溃后 15 秒内其他进程可接管。`flush()` 前对每个 `k in self.minds` 校验 `owns(k, now)`（`lease_owner == self.instance and lease_until >= now`），失去租约立即 `unbind` 并停止调度（避免两条线重复发消息/重复扣费）。
   - `admit` 的入场调用改为 `director.bind(actor, force=True)`（玩家/外部 Agent 连接自己的角色）；`Director.sync()` 自动恢复托管角色、系统居民启动时用 `bind(p)`（`force=False`，靠租约竞争）。`force=True` 时若原租约属于别的进程，该进程下一次 `owns(k)` 检查会失败并自动 `unbind`。
2. **系统居民**（`Mia…Mochi`）：固定归属「主线路」`BAY_ROOMS` 的第一个线路（默认 `breeze`）。非主线路启动时 `Director.start()` 只 seed 数据库（幂等）但**不创建 `locals` Resident**、不跑它们的调度。**v2 补充（R5，写入者明确）**：其他线路的 `life.npcs` 保留 6 个静态日程展示（`TownLife.update()` 纯确定性计算，不消耗模型；但它在 `self.active` 为空时会每 tick 重建 npc 字典并丢掉自定义字段，所以必须在 `Director.locals_tick()` 末尾当 `not self.primary` 时遍历 `self.w.life.npcs.values()` 写入：`paused=True`、`driver="主线路居民"`、`driverMode="paused"`、`driverReason="主线路居民"`，每 tick 覆盖一次以保证持久）；`director.locals` 为空，避免 6 个 NPC 在多条线各复制一份。非主线玩家在 `Daybook` 看到它们为「主线路居民」但不能发起「聊咖啡」：`backend/life.py:180-183` 的 `TownLife.talk` 增加守卫 `if director and key not in director.locals: return a.note("请到主线路找" + npc["name"])`（`activities.py:273-284` 的 `say npc` 已通过 `self.citizens.get("npc:"+cmd.npc)` 返回「这位居民暂时无法交谈」，无需改）。这是对交互语义的清晰约束，也避免 6×N 个模型调用。
   - 反向：**托管角色（玩家开启全天托管的角色）** 不再固定主线路，而是**跟随玩家最近一次入场/开启托管的线路**。**v2 明确来源（R7）**：归属由 `issue()`（取票时，见 §5.3 第 2 步，按 `room`）与 `agency_store.Policy` 新增可选字段 `room: str | None = None`（管理员/玩家 `PUT /characters/{id}/agent` 时透传，缺省为空字符串表示不改归属；`api.agent_policy(req, body, k)` 调 `assign_room`）写入 `bay_agent_rooms.room`；`save_policy` 本身不碰租约。`Director.sync()` 拉取 `db.roster(engine, room=self.room)` 时只看 `rooms.room == self.room` 且（`lease_until < now()` 或无租约行）的启用策略；其他线路的托管角色由各自线路的 `sync()` 通过租约竞争认领。**同一角色同一时刻只被一个进程持有**：由 `bay_agent_rooms` 主键 + `lease_until` 条件更新保证。
   - `Director.sync()` 创建离线的托管角色时，`join()` 失败（满线）→ 跳过本角色（不 `break`），下轮重试；`claim(k)` 失败（租约属于别的在线实例）同样跳过本角色（不 `break`），下轮再试；`Director` 的重连 `reconnect(grant)` 只在 `grant.get("room") in ("", self.room)` 时命中，不匹配时返回 `None`，随后 `admit` 走正常入场路径（凭证绑定已保证 `wrong_room` 不会到达这里）。
3. **社交/经济/住宅只在同线生效**：现状 `Social.online`、`Economy.views`、`Housing` 都是进程内表，多线后天然按线隔离。设计明确：好友关系/私信/举报入库，跨线可见；「附近」、交易报价、组队邀请、约见、住宅访问**仅同线**。**v2 修正（R23）**：`Social.squad()` 在 `other = self.online.get(peer)` 为 `None` 时已统一返回「对方暂不可用」（`backend/social.py:136-138`），`message` 走 DB 不受线路影响，因此**无需逐个 action 改判断**即可保证「仅同线」；可选增强：若对方不在本线，可用 `bay_agent_rooms` 或 `bay:v2:rooms` 名册查到其线路并提示「对方在另一条线路（<room>）」。此约束写入 `README.md` 与 `deploy/README.md`。
4. **全局模型小时配额（v2 修订，R3——不新增任何机制）**：既有 `agency_store.reserve(engine, k, size, feedback)`（`backend/agency_store.py:417-454`）已在共享 DB `usage` 表上、并在 `locked(c)`（SQLite `BEGIN IMMEDIATE` / Postgres `SELECT … FOR UPDATE`）串行事务中：
   - 统计 `usage.c.stamp > t - 3600` 的全表调用数 `calls`；
   - 统计 `usage.c.stamp >= day_start(t)` 的日费用合计 `cost`，并加本次预留上限 `ceiling` 与 `cfg["dayCost"]` 比较；
   - 任一超限则写 `feedback["error"]`（「达到每小时限额」/「今日剩余预算不足」）并返回 `None`；否则插入 `pending` 行并返回 `(key, cfg)`。
   这**本身就是跨进程全局**的小时计数与日费用闸门，多线共享同一数据库天然成立，**不再引入 Redis 配额键或 `BAY_MODEL_HOURLY_SHARED`**。`Director.ask()` 保留原有 `self.config["hourly"]` 提前闸与 `self.next_call = now + 3600 / self.config["hourly"]` 每进程节流（`config["hourly"]` 默认 600，`agency_store.Options` 已限制 `0..600`）；`think()` 在 `result is None` 时把 `feedback["error"]` 经 `clean_fallback()`（§4.3）映射写入 `m.fallback`，展示层据此显示「已用完本小时模型额度」/「当日模型预算不足」。
   - 说明：`self.config["hourly"]` 仍是提前闸，因此 `block_reason` 第 5 条（`hourly == 0`）与第 7/8 条（读 `m.fallback`）不重复；若某线本地提前闸用完但全局还有余量，下个 `next_call` 周期自然重试。
5. **在线名册**：`api.live(req)` 返回单快照的现状保留；`api.py` 新增 `live_all(req)` 聚合 `presence.rooms()` 与 `presence.read(room)`（两种运行模式分支见 §4.2）。`/api/admin/overview` 返回 `world: {...primarySnapshot, rooms: [...]}`；`/api/admin/agents` 与 `/api/admin/npcs` 的 `roster` 改为「按线聚合后的全部 agents 列表」，并保留原字段名。管理后台 `Actors` 行为不变。

### 5.6 满员换线、排队与观战（玩家侧全流程）

**换线与排队的状态机（客户端 `apps/game-web/src/api.ts`）**：

```
admission(room?) ──▶ POST /api/tickets {kind:'player', room?}
   ├─ 200 {ticket, room} → connect(urlFor(room), join{...ticket})
   ├─ 202 {queued:true, queueId, position, room?} → UI 显示排队位置，轮询 GET /api/queue/{queueId} 每 2 s；
   │     └ 200 {ready:true, room, ticket:{...}} → connect 到该 room
   └─ 503 → UI 显示「所有线路均已满，请稍后再试」+ 「观战」按钮
```

- `GET /api/rooms`（公开，无需登录）：返回 `presence.rooms()` 列表及 `recommended`（当前建议线路）；`websocket` URL 前缀从 `endpoints.ws` 推导（保持与现有 `new URL('/ws/town', endpoints.ws)` 一致：线路 `breeze` → `/ws/town`，其他 → `/ws/town/<room>`，由 `roomPath(room)` 纯函数统一）。
- `POST /api/tickets` 扩展如上；`POST /api/queue`（登录，显式入队；内部调用 `presence.queue_add(character, room or '')` 返回 `{queueId, position, size, limit}`；**已在队中返回 200 与原 `queueId/position`，不新增 409**（v2，R10））；`GET /api/queue/{queueId}`（登录，先用 `bay:v2:queue:owner:<queueId>` 反查角色，再用 `bay:v2:queue:<character>` 校验 `queueId` 前缀匹配，轮询时续租两键各 120 s；返回 `queued|ready|expired`）；`DELETE /api/queue/{queueId}`（离开队列：`ZREM` + 删除两键）。
- **自动换线**（`BAY_SHARD_FALLBACK=1` 默认）：客户端在 `disconnected(code)` 收到 `1013` 且关闭前收到过 `{"type":"rejected","reason":"room_full"}` 时：
  1. 记 `reshardAttempt < 2`，调用 `GET /api/rooms` 拿到列表，取「`status=='open'` 且不是当前线」的第一个（按 `BAY_ROOMS` 顺序轮转）；若无且 `BAY_QUEUE_LIMIT` 未满 → 进入排队 UI（`POST /api/tickets` 202 路径或 `POST /api/queue`）；
  2. 调 `POST /api/tickets {kind:'player', room:<next>}` 重新取票（重新走原有 30 s 单次凭证语义）；
  3. `start({type:'join', ticket, v:2})` 连接到 `roomPath(next)`；
  4. 超过 2 次仍满 → 转排队/观战 UI。
- **玩家选线**：进入前 UI（`main.tsx` 的 join 浮层上方）显示线路选择列表：每行「线路 2 · 在线 12/32 · 模型 3/本地规则 6」，选择后 `admission(profile, account, room)` 把 `room` 写入取票；选中 `full` 的线直接禁用。`room.total` 与当前线路名显示在 `presence` 状态栏（`main.tsx:226-230`）：`N 在线 · 线路 breeze`。
- **观战**：`POST /api/tickets {kind:'player', spectate:true}`（需要登录；30 s 单次凭证绑定一个 `room`；**v2 定稿（R19）**：`room` 缺省固定为主线路 `room_list()[0][0]`，可显式指定任意已配置线路（含满线））。WS 入场 `{"type":"join","ticket":...,"v":2,"spectate":true}`：服务端把连接作为观战者（不占用 `residents`，不创建 `Resident`），只订阅该进程线路的 `state` 广播（受限只读载荷，见 §5.7）。**v2 定稿（R4）**：每条观战连接首次收到非 `depart` 命令时回一帧 `{"type":"spectate","readonly":true}`，此后静默丢弃；收到 `{"type":"depart"}` 以 `1000` 关闭。观战渲染沿用现有 `engine.live.sync` 只读渲染路径。
- **排队顺序判定**：`GET /api/queue/{queueId}` 为 `ready` 的前提是该队列记录的 `room`（为空表示任意线）当前有 `online < capacity` 空位（由名册新鲜快照判定），并且 `ZRANK(bay:v2:queue, character) == 0`（队首优先）；此时 API 调用 `store.issue` 签发一张新凭证（绑定该线，内部走 §5.3 第 2 步）并从队列移除（`ZREM` + 删除两键）。同一账号最多一个排队位（`bay:v2:queue:<character>` 覆盖续租）。队列为尽力而为（Redis 非强一致），文档明确「不是公平性承诺」。

### 5.7 观战连接的数据结构（最小改动方案，v2 修订 R4）

**唯一的数据归属**：观战队列挂在 `World` 上（不是 `game.py` 模块级）：

```python
World.spectator_queues: dict[int, asyncio.Queue] = {}   # 键 = id(queue)，值 = maxsize=1 队列
World.spectator_room: str = os.getenv("BAY_ROOM", "breeze")   # 本进程线路即观战目标线路
```

**入场**（`admit()` 返回四元组 `(resident, queue, session, spectate)`，见 §5.3）：观战时 `resident is None, queue is not None, session is None, spectate=True`。`queue = asyncio.Queue(maxsize=1)`，`world.spectator_queues[id(queue)] = queue`。`live()` 发 `{"type":"welcome","v":2,"spectator":true,"places":[...]}`（**不含 `uid`**），进入 `receive_spectator(socket, queue)` 只读循环。

**清理**（v2 补，原 v1 遗漏）：`live()` 的 `finally` 原先只在 `resident` 为真时执行；改为最外层 `finally` 无条件执行 `if spectate and queue is not None: world.spectator_queues.pop(id(queue), None)`。

**广播**（`World.publish(now)` 末尾，复用已算好的 `groups` 与 `self.life.snapshot()`，有观战者时才构造一次只读载荷）：

```python
if self.spectator_queues:
    roster = groups.get(None)   # client.room is None（街区）的全量视图；不存在则退化为全 residents 快照
    readonly = json.dumps(dict(
        v=2, type="state",
        residents=roster if roster is not None else [r.snapshot() for r in self.residents.values()],
        self={"control": "manual", "intent": "观战中", "sequence": 0},
        life=self.life.snapshot(), deepseek=bool(self.brain.key),
        deepseekReason=<public_reason>, ai=<ai>, spectate=True,
    ), separators=(",", ":"), ensure_ascii=False)
    for q in list(self.spectator_queues.values()):
        if q.full(): q.get_nowait()
        q.put_nowait(readonly)
```

观战载荷**完全不含** `self.social / self.economy / self.home / self.history / self.receipts / self.agency / self.memory`（R20）。`publish()` 现有循环 `for client in self.residents.values():` 不动，观战者不进入 `groups` 计算。

**接收**：`receive_spectator(socket, queue)`：`while True: msg = await socket.receive_text()`；解析 `payload`；若是 `{"type":"depart"}` 返回（`live()` 以 `1000` 关闭）；否则若尚未提示过则 `await socket.send_json({"type":"spectate","readonly":true})` 一次，此后静默丢弃。**不需要改 `send_updates`**（观战连接不经过它；v1 的「`send_updates` 里 `resident is None` 需守卫」一句作废）；v2 新增专用 `send_spectator(socket, queue)`：循环 `packet = await queue.get(); await asyncio.wait_for(socket.send_text(packet), 5)`，与 `send_updates` 并列但互不复用。

**拒绝观战**：`spectate=True` 但凭证 `spectate=False` 或凭证无效 → 发 `{"type":"rejected","reason":"spectate_denied"}` 后 `close(code=4011)`。

### 5.8 管理后台按线查看在线与容量

- `Overview.world` 类型扩展（`packages/protocol`）：
  ```ts
  rooms: {
    room: string; online: number; capacity: number;
    status: 'open' | 'full' | 'offline'; wsPath: string;
    deepseek?: boolean; driver?: { model: number; rules: number };
  }[]
  ```
- `GET /api/admin/overview`：`world` 顶层保留现有 `at/residents/life/deepseek`（来自 `live_all` 的主聚合或第一条线），新增 `world.rooms = presence.rooms()`；每条线完整快照在 `world.snapshots[room]` 中给出（管理端只在按线筛选时使用，2.5 s 轮询，数据量小）。
- `apps/admin-web/src/main.tsx`：
  - 概览指标卡新增「在线 / 容量」（`rows.length` / 各线容量之和 + 满线数），并在「实时地图」「在线 Agent」页签上方渲染 `<RoomPicker rooms={data.world.rooms} value={room} onChange={setRoom} />`（默认「全部线路」）；
  - 选中单线后，`rows` 取 `world.snapshots[room].residents` 与 `life.npcs`；「全部线路」时合并并给每人加线路小标签；
  - 「在线 Agent」页签保留原 `Presence` 组件，按线过滤后展示。
- `apps/admin-web/src/Npcs.tsx`：顶部增加「按线容量」小表（来自 `admin/npcs` 响应新增的 `rooms: [...]`），并在 `runtime` 行显示 `driverReason`（`runtime.driverReason`）。
- 新增 `GET /api/admin/rooms`（管理员）：返回与 `/api/rooms` 相同结构 + 每线各 `driverMode` 计数，供后台独立轮询；`Api` 的 `/api/admin/agents` 保持原字段。

### 5.9 部署拓扑（`deploy/compose.yml` + 网关）

- `deploy/compose.yml` 的 `game` 服务改为可多实例：
  - 保留 `game`（主线路，`BAY_ROOM=${BAY_ROOM:-breeze}`，端口 18083→8001）。
  - 新增 `game2` / `game3`（可用 `profiles: ["scale"]` 控制是否启用，默认 `docker compose up` 不启，升级无感），环境 `BAY_ROOM: ${BAY_ROOM_SHARD2:-shard-2}`、`BAY_ROOM_SHARD3`、`BAY_CAPACITY`、`BAY_ROOMS`，端口 18093→8001、18103→8001，共享与 `game` 相同的卷 `../.local/agent:/run/bay:ro`。`x-common` 增加 `BAY_ROOMS: ${BAY_ROOMS:-}`、`BAY_CAPACITY: ${BAY_CAPACITY:-32}`、`BAY_QUEUE_LIMIT: ${BAY_QUEUE_LIMIT:-64}`、`BAY_SHARD_FALLBACK: ${BAY_SHARD_FALLBACK:-1}`（v2：不含 `BAY_MODEL_HOURLY_SHARED`）。
  - 启动顺序：`game2/game3` 依赖 `api` 健康（与 `game` 相同）；`Director` 的系统居民只在主线路创建（见 §5.5）。
- `deploy/gateway.conf`：新增占位符 `__GAME_SHARD_LOCATIONS__`，放在 `/ws/` 块**之前**（nginx 最长前缀匹配，`location /ws/town/shard-2` 优先于 `/ws/`）；**每线只生成一条 `location /ws/town/<room>`（不带尾斜杠；`proxy_pass http://__UPSTREAM__:<port>` 不带尾斜杠，原样透传 URI，见 §5.1 R2）**，内容复制现有 `/ws/` 块的 `Upgrade`/`Connection` 头与 `proxy_read_timeout 1h`、`proxy_send_timeout 1h`、`proxy_buffering off`、`proxy_connect_timeout 5s`。**注意 nginx 指令重复规则**：单源网关已在 server 级显式 `client_body_timeout 60s`、`client_header_timeout 20s`、`error_log … info`（`gateway.conf:57-61`），渲染块不得重复这些服务器级指令，也不得省略 `proxy_read_timeout`（按既有「不许依赖默认值」规则：WebSocket 长连接必须显式 1h，并有注释）。**v2（R13）渲染实现**：`gateway.sh` 不再用 `sed` 做多行替换，改为内嵌 `python3 -` 读取模板做 `str.replace('__GAME_SHARD_LOCATIONS__', blocks)`；房间名须匹配 `^[a-z0-9-]{1,32}$`（否则拒绝渲染）；无分线时替换为 `# no shard locations`；端口来自 `SHARD_PORTS`（`shard-2:18093,shard-3:18103`，缺省按 `BAY_ROOMS` 与基址 18093 起推算）；占位符残留检查排除注释行。渲染后仍执行 `nginx -t` → `systemctl reload nginx`（reload 不中断在途连接）→ `curl -s https://$DOMAIN/api/health` 三步校验。
- 本地开发（vite proxy `/ws` → 18083）多线时在 `vite.config.mjs` 的 `proxy` 里按前缀新增 `/ws/town/shard-2` → `ws://127.0.0.1:18093`（`ws: true`，路径原样透传，见 §5.1 R2）与 `shard-3` → `18103`；单机版不启多线，`backend/app.py` 不改。
- `deploy/README.md` 与 `README.md` 增加「多线扩容」一节：启动第二/第三条线、`BAY_ROOMS` 一致性要求、容量规划建议（32 人/线是因为单进程 15 Hz 广播 O(N) 与 `World.publish` 每帧对每个居民序列化，单线上到 48 前必须压测；见 §8 风险）、回滚方式（停掉多出的 game 容器、`BAY_ROOMS` 清空即回到单线）。

### 5.10 容量规划（inferred）

- 单进程成本主要由 `World.tick()`（15 Hz，逐居民 `advance`/`actions`，6 个常驻 NPC + 32 玩家 = 38 个实体）与 `publish()`（每帧为每个房间组构造一次 residents 全量 JSON，再 `json.loads` 复制给 remote 队列）决定，**不是硬盘或数据库瓶颈**。以 32 人/线为默认容量是保守值；压测（`checks/large.mjs`，见 §7）先验证 32 人/线、再评估 48 人。
- 3 条线 × 32 = 96 并发；继续扩容只需横向复制 `gameN` 容器并在 `BAY_ROOMS` 与网关中登记，无需改代码。
- 模型调用是外部费用瓶颈而非容量瓶颈：全局默认 600 次/小时封顶由 `agency_store.reserve()` 在共享 DB 上统一计数（见 §5.5(4)），与线数无关。

---

## 6. 接口设计（REST / WS / CLI）

### 6.1 REST 新增与扩展（全部向后兼容）

| 方法 | 路径 | 鉴权 | 说明 | 成功响应（要点） |
|---|---|---|---|---|
| GET | `/api/rooms` | 公开 | 所有线路在线/容量/状态/驱动分布与推荐线路 | `{rooms:[{room,online,capacity,status,wsPath,updated,deepseek,driver:{model,rules}}], recommended:"breeze", queue:{size,limit}, shardFallback:true}` |
| POST | `/api/tickets` | 登录 | **扩展** `TicketRequest`：`room?: string`、`spectate?: boolean` | 200 `{ticket, expires_in:30, v:2, room, spectate}`；202 `{queued:true, queueId, position, size}`；503 所有线满且队列满 |
| POST | `/api/queue` | 登录 | 显式入队（全满时；内部 `presence.queue_add`） | 200 `{queueId, position, size, limit}`；**已在队中返回 200 与原 queueId/position（v2 统一，无 409）**；503 队列满 |
| GET | `/api/queue/{queueId}` | 登录 | 轮询排队状态并续租（用 `bay:v2:queue:owner:<queueId>` 反查角色） | 200 `{state:"queued", position, size}`；200 `{state:"ready", room, ticket:{ticket,v,room}}`（签发新凭证并出队）；404 过期/不存在 |
| DELETE | `/api/queue/{queueId}` | 登录 | 主动离队 | 200 `{ok:true}`；404 |
| GET | `/api/rooms` 扩展字段在 `/api/health` | 公开 | `online` 改为各线之和；`rooms` 列表；`live_all()` 见 §4.2 | `{status:"ok", online:12, world_available:true, version:"<VERSION>", rooms:[...]}` |
| GET | `/api/admin/rooms` | 管理员 | 按线容量 + 驱动计数（实现时复用 `presence.rooms()`） | 同 `/api/rooms` + `rooms[].driver` 完整 6 模式计数 |
| GET | `/api/admin/overview` | 管理员 | **扩展** `world.rooms`、`world.snapshots[room]` | 现有字段保留 |
| GET | `/api/health` 实时服 `/health` | 公开 | **扩展** §4.2 字段（`room,capacity,deepseekSource,deepseekReason,agentModels`） | 见 §4.2 |

错误码约定：`400` 参数错误（`room` 不在 `BAY_ROOMS` 中 → 422 中文提示「线路不存在」）；`404` 角色不存在/队列不存在；`409` 状态冲突；`503` 所有线路满且排队满。

### 6.2 WebSocket 协议 v2 的扩展（可选字段，旧客户端可忽略）

**客户端 → 服务端**：

```jsonc
// 入场（原样 + 可选 spectate）
{"v":2,"type":"join","ticket":"…","attach":false,"spectate":false}
// 观战连接：仅 {"type":"depart"} 有效；其余命令首次回一帧 {"type":"spectate","readonly":true}，此后静默丢弃
```

**WS 路由（v2 新增，R2）**：服务端同时提供 `/ws/town`（主线路或本进程线路）与 `/ws/town/{room}`（必须等于本进程 `BAY_ROOM`，否则 `rejected:wrong_room` + `4010`）。客户端按 `roomPath(room)` 拼接：主线路（`BAY_ROOMS` 第一项，默认 `breeze`）→ `/ws/town`，其他 → `/ws/town/<room>`。网关原样透传 URI。

**服务端 → 客户端**：

```jsonc
// welcome（原与新增）
{"type":"welcome","v":2,"uid":"…","places":[…],
 "room":"breeze","capacity":32,"online":12,"spectate":false}

// state（新增 deepseekReason 与 ai；life.npcs[] 新增 driverMode/driverReason）
{"v":2,"type":"state","residents":[…],
 "self":{"…原有字段…","ai":{"mode":"rules","label":"本地规则","reason":"服务端未配置模型密钥",
        "model":"deepseek-flash","configured":false,"global":{"enabled":false,"hourly":600}}},
 "life":{"time":"08:30","shops":[…],
   "npcs":[{"id":"Mia","name":"米娅","driver":"本地规则","driverMode":"rules",
            "driverReason":"服务端未配置模型密钥","…原有字段…"}]},
 "deepseek":false,"deepseekReason":"服务端未配置模型密钥",
 "ai":{"model":"deepseek-flash","configured":false,"auto":false,"hourly":600,"blocked":"后台未开启自动模型调用"}}

// 被拒绝（关闭前最后一帧；随后以对应关闭码断开）
{"type":"rejected","reason":"room_full","room":"breeze","rooms":[…]}
{"type":"rejected","reason":"wrong_room","room":"shard-2"}
```

**关闭码**：

| 码 | 语义 | 前端处理 |
|---|---|---|
| 1000 | 正常离场（`depart`） | 现有行为 |
| 1008 | 入场被拒/协议错误（凭证无效、attach 失败、origin 不允许） | 现有行为；若是 `wrong_room` 不会用 1008 |
| 1013 | 房间满（`room_full`）、无出生点、存储不可用 | 收到 `room_full`（或 `rejected` 帧）→ 自动换线流程；否则原有「小镇已满」 |
| 4001 | 会话失效 | 现有行为 |
| 4002 | 远端托管被撤销 | 现有行为 |
| **4010** | **线路不符（`wrong_room`）**：凭证属于另一条线 | 不销毁凭证（服务端保证），前端立即用凭证记录里的 `room` 重连该线的 `wsPath`（一次） |
| **4011** | **观战连接被拒**（无观战凭证 / 凭证 `spectate=false`） | 显示「无法观战」（先收到 `rejected:spectate_denied`） |

`packages/protocol` 同步类型（v2 修订，R16/R17）：`ServerEvent` 增加 `{type:'rejected'; reason:'room_full'|'wrong_room'|'spectate_denied'; room?: string; rooms?: RoomInfo[]}`、`{type:'spectate'; readonly:true}`，`welcome` 增加可选 `spectator?: boolean; room?: string; capacity?: number; online?: number`，`state` 增加可选 `deepseekReason?: string | null; ai?: TownAi; spectate?: boolean`；`Activity` 增加可选 `ai?: AgentAi`（`mode/label/reason/model/configured/global`），`Town` 增加 `deepseekReason?: string | null; ai?: TownAi`（`model/configured/auto/hourly/blocked`）；新增导出 `DriverMode`、`AgentAi`、`TownAi`、`RoomInfo`、`Queued`。**`request()` 不需要改**（`packages/protocol/index.ts:396-411` 已按 `response.ok` 返回解析后的 body，202 也会正常返回 JSON），只需 `admission()` 按响应字段判别 `ticket` 与 `queued`（R16）。

### 6.3 CLI / 运维命令

| 命令 | 用途 |
|---|---|
| `python -m backend.manage rooms`（新增子命令） | 打印 `BAY_ROOMS` 配置、Redis 名册（若可用）、每线在线/容量/状态，供部署后核对 |
| `python -m backend.manage room <character_id> [<room>]`（新增） | 查看或强制修改 `bay_agent_rooms` 的线路归属（仅离线角色；写 `bay_audit`） |
| `python deploy/set_agent_key.py` | 现有脚本：交互写入 `.local/agent/deepseek.key`（文档补充：可接受 `--print-status` 只校验文件是否可读，不打印密钥内容） |
| `python -m backend.manage migrate-rooms`（新增，幂等） | 为旧库补 `bay_admissions.room/spectate` 列与 `bay_agent_rooms` 表（也由 `ProfileStore` 初始化自动执行） |

---

## 7. 数据模型

### 7.1 关系表变更（SQLAlchemy，`backend/store.py` / `agency_store.py`）

| 表 | 字段 | 类型 | 默认/约束 | 说明 |
|---|---|---|---|---|
| `bay_admissions`（既有） | `room` | `String` | 非空，default `""`；`""` = 通配（升级前旧凭证） | 入场凭证绑定线路 |
| `bay_admissions`（既有） | `spectate` | `Boolean` | 非空，default false | 观战凭证 |
| `bay_agent_rooms`（新） | `character` | `String` PK | 字符 id | 角色→线路归属（含租约） |
| | `room` | `String` | 非空，索引 | 归属线路 |
| | `lease_owner` | `String` | 非空 | `host:pid:uuid` |
| | `lease_until` | `BigInteger` | 非空 | epoch 秒，15 s 租约 |
| | `updated` | `BigInteger` | 非空 | 审计 |

迁移：`ProfileStore.__init__` 中 `metadata.create_all` 建新表；`bay_admissions` 新列通过 `_ensure_admission_columns(engine)` 幂等 `ALTER TABLE`（Postgres 与 SQLite 两分支）。`agency_store.initialize()` 已 `meta.create_all`，新表自动建。

### 7.2 Redis 键（`backend/common.py` 的 `Presence`）

| 键 | 类型 | TTL | 内容 |
|---|---|---|---|
| `bay:v2:town:<room>` | String | 6 s | 既有完整 `world.summary()` + `room` + `capacity` + `driverMode` 字段 |
| `bay:v2:room:<room>` | String | 6 s | `{room, online, capacity, wsPath, updated, deepseek, driver:{model,rules}}` |
| `bay:v2:rooms` | Set | 无（成员长期） | 所有已注册 room id |
| `bay:v2:queue` | ZSet | 无（每次读取时清理过期成员：抽检 `bay:v2:queue:<character>` 不存在则 `ZREM`） | member=character，score=入队时间 |
| `bay:v2:queue:<character>` | String | 120 s（轮询续租） | `<queueId>:<room>`（room 可为空串＝任意线） |
| `bay:v2:queue:owner:<queueId>` | String | 120 s（轮询续租） | `<character>`（由 queueId 反查角色，v2 新增） |

> 注：v1 的 `bay:v2:quota:model:<YYYYMMDDHH>` 已删除（R3，模型小时配额改由共享 DB 的 `usage` 表在 `agency_store.reserve()` 内保证）。

进程内模式（`REDIS_URL` 未设，单机版 / 测试）：`Presence.rooms()` 返回单项 `[{room: BAY_ROOM, online: 从 self.value, capacity: room_capacity(BAY_ROOM), status, ...}]`；队列用进程内字典（§5.2 已定义）。**多线部署必须设 `REDIS_URL`**（`BAY_ROOMS` 含 >1 项且 `REDIS_URL` 为空时，API 与 game 启动日志 warn 一次：「多线模式需要 Redis 名册」）。

### 7.3 内存形状（`backend/world.py` / `backend/game.py`）

```python
World.capacity: int = 32          # 由 room_capacity(BAY_ROOM) 注入
World.spectator_queues: dict[int, asyncio.Queue] = {}   # 键=id(queue)（v2）
World.spectator_room: str = os.getenv("BAY_ROOM", "breeze")
Resident  # 不变

# game.live() 局部：
spectate: bool = False
# game.admit() 返回四元组： (resident | None, queue | None, session | None, spectate: bool)
#   resident is None 且 spectate is True 即观战连接（v2，R4）
```

`Director` 新增：

```python
self.room = os.getenv("BAY_ROOM", "breeze")
self.instance = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
self.primary = self.room == primary_room()   # BAY_ROOMS 第一项或 BAY_ROOM
```

---

## 8. 文件 / 模块变更计划

| 文件 | 动作 | 意图（一行） |
|---|---|---|
| `backend/brain.py` | 改 | 新增 `KeyState`/`key_state()`（区分 env/file/缺失/为空/不可读/禁用）、`public_reason()`、`Brain.apply()`；`secret()` 保持兼容；`Brain.__init__` 先设 `key_state` 再赋值 `key` |
| `backend/life.py` | 改 | `TownLife.talk` 增加 `key not in director.locals` 守卫（非主线路返回「请到主线路找<名字>」，v2/R5）；日程与 `LOCALS` 不变 |
| `backend/common.py` | 改 | `Presence` 扩展房间名册（`publish_room/rooms/read(room)/recommend`）、排队原语（`queue_add/queue_find/queue_position/queue_pop/queue_size/touch_queue`）、进程内降级；`BAY_ROOMS` 解析 `room_list()`、`room_capacity(room)`、`room_path(room)`、`VERSION` 常量（v2） |
| `backend/world.py` | 改 | `TownFull` 异常、`capacity` 参数、`spawn_points()` 动态生成、`summary()/publish()` 增加 `deepseekReason/ai/room/capacity` 与 `life.npcs[]` 驱动字段、观战队列广播、`join` 上限判断 |
| `backend/game.py` | 改 | `run_world` 应用 `key_state` 并打 `bay.ai` 日志、实例 ID、`World(capacity=room_capacity(BAY_ROOM))`；新增路由 `@router.websocket("/ws/town/{room}")`（`room != BAY_ROOM` → `rejected:wrong_room` + 4010，v2）；`admit` 返回四元组并绑定线路消费凭证（`wrong_room` 哨兵）、`spectate`、`TownFull` 先发 `rejected` 帧再 1013；`live()` 处理 4010、`send_spectator`/`receive_spectator`、观战队列清理；`heartbeat` 写房间元数据；`/health` 扩展诊断字段 |
| `backend/director.py` | 改 | `driver_state()`/`block_reason()`/`driver()`（保留旧词表，v2）/`clean_fallback()` 统一驱动与原因；`locals_tick` 写 `driverMode/driverReason`，非主线路补写「主线路居民」；`overview/private` 追加结构字段；`bind(p, force=False)` 走 `claim()` 租约；`sync` 只调度本线托管角色、系统居民仅主线路、`TownFull` 与 claim 失败跳过重试；`ask` 保留本地 `next_call` 节流（全局小时配额由 DB `reserve()` 保证，v2）；`run()` 内每轮 `renew` 并在 `flush` 前校验 `owns(k)`；`m.fallback` 经 `clean_fallback` 固定枚举清洗 |
| `backend/npcs.py` | 改 | `overview()` 响应追加 `rooms`（按线容量/在线）与 `runtime.driverReason` 透传（`runtime` 即 `liveRow`，其字段由 `Director.overview()` 扩展）；`defaults` 不变 |
| `backend/agency_store.py` | 改 | 新增 `bay_agent_rooms` 表与 `claim(force)/renew/owns/room_of/assign_room`；`Policy` 增加可选 `room: str | None = None`；`roster(engine, room=None)` 可按 room 过滤；`reserve()` 行为与文案**不改**（由 `director.clean_fallback` 映射） |
| `backend/store.py` | 改 | `passes` 表新增 `room/spectate`；`_ensure_admission_columns()` 幂等迁移；`issue(..., room=None, spectate=False)`；`consume(ticket, room=None)` 增加「错线不消费」窥视；`dashboard` 不涉及线路 |
| `backend/api.py` | 改 | 新增 `GET /api/rooms`、`POST/GET/DELETE /api/queue*`、`GET /api/admin/rooms`；扩展 `POST /api/tickets`、`/api/health`、`/api/admin/overview|agents|npcs`；`live_all()` 聚合 |
| `backend/models.py` | 改 | `TicketRequest` 增加 `room/spectate`；`Admission` 增加可选 `spectate` |
| `backend/manage.py` | 改 | 新增 `rooms`、`room`、`migrate-rooms` 子命令 |
| `packages/protocol/index.ts` | 改 | 新增 `DriverMode`/`AgentAi`/`TownAi`/`RoomInfo`/`Queued` 类型（v2：`AgentAi` 挂 `Activity`，`TownAi` 挂 `Town`）；`Town`、`Citizen`、`Activity`、`ServerEvent`、`Overview.world` 可选字段扩展；**`request()` 无需改**（已能返回 202 的 JSON 体，v2 修正 R16） |
| `apps/game-web/src/api.ts` | 改 | `admission(profile, account, room?)` 支持选线/观战/排队响应；`roomPath(room)` 统一 WS 路径；`disconnected` 处理 1013 满员自动换线（最多 2 次）、4010 重连、`rejected` 帧；`connect` 记住 `room` 并在状态栏通知 |
| `apps/game-web/src/main.tsx` | 改 | 入场浮层加入线路选择（`GET /api/rooms`）、排队位置与观战按钮；状态栏显示 `N 在线 · 线路 <room>` |
| `apps/game-web/src/Daily.tsx` | 改 | `Delegate` 输出具体未配置/未开启原因；`Daybook` 用 `DriverBadge` 展示每个居民驱动模式与失败原因 |
| `apps/game-web/src/AgentCenter.tsx` | 改 | 动态区显示 `town.self.ai` 的驱动模式与降级原因 |
| `apps/game-web/src/Adventure.tsx` | 改 | 居民概览行追加驱动小标签 |
| `apps/game-web/src/Driver.tsx` | 新 | `DriverBadge` 小组件（约 40 行，`data-driver`/`data-driver-mode` 选择器） |
| `apps/game-web/src/agency.css` | 改 | 驱动标签样式（model/rules/paused/error） |
| `apps/admin-web/src/main.tsx` | 改 | 概览指标新增在线/容量；`RoomPicker` 按线筛选地图与在线列表；「全部线路」合并标签 |
| `apps/admin-web/src/Presence.tsx` | 改 | 可选 `room` 列与驱动 mode 小标签 |
| `apps/admin-web/src/Npcs.tsx` | 改 | 顶部按线容量小表；`runtime.driverReason` 提示；保留现有 `driver` 标签逻辑 |
| `apps/admin-web/src/Agents.tsx` | 改 | 列表支持按线过滤（读 `world.rooms`），补齐 `m.driverMode` 标签色 |
| `deploy/compose.yml` | 改 | `game2/game3`（`profiles:["scale"]`）；`x-common` 透传 `BAY_ROOMS/BAY_CAPACITY/BAY_QUEUE_LIMIT/BAY_SHARD_FALLBACK`；`game/game2/game3` 的 `environment` 补 `${DEEPSEEK_API_KEY:-}`（可选 env 备选）；v2 不再有 `BAY_MODEL_HOURLY_SHARED` |
| `deploy/gateway.conf` | 改 | 新增 `__GAME_SHARD_LOCATIONS__` 占位符；保持已有显式超时与 `error_log info`，不重复声明 |
| `deploy/gateway.sh` | 改 | 用内嵌 `python3 -` 文本替换渲染多线 `location /ws/town/<room>` 块（`SHARD_PORTS`/`BAY_ROOMS`，房间名白名单 `^[a-z0-9-]{1,32}$`，v2/R13）；占位符残留检查排除注释行；保持 `nginx -t` → `reload` → `curl` 三步校验 |
| `.env.example` / `deploy/.env.example` | 改 | 新增多线与模型变量示例（不含真实密钥） |
| `deploy/README.md` / `README.md` | 改 | 「DeepSeek 线上配置步骤」「多线扩容与容量规划」「同线互动约束」「关闭码 4010/4011」 |
| `开发计划.md` | 改 | 勾选并记录本次两项能力（若任务要求） |
| `checks/test_driver_state.py` | 新 | 单测：`key_state()` 六种枚举、`block_reason()` 九条优先级、`driver_state()` 各模式、`public_reason()` 不含路径 |
| `checks/test_capacity.py` | 新 | 单测：`capacity` 生效、`TownFull` 与 `NoSpawn` 区分、`spawn_points` 对 ≥32 无碰撞、`consume` 错线不消费、`issue` 自动选线/全满 202、Redis 不可用降级 |
| `checks/test_rooms.py` | 新 | 多进程（双 `backend.game` 进程 + 临时 SQLite/Redis 或进程内模拟）集成：凭证绑定、4010、满线 1013+`rejected`、观战不占容量、排队 ready、租约竞争只一个进程绑定、跨进程配额不超发 |
| `checks/large.mjs` | 新 | 浏览器/WS 压测脚本：起 2 线×容量 4 的小配置，验证自动换线、排队、观战、管理后台按线显示；不依赖 32 人真实压测 |
| `package.json` | 改 | 新增脚本 `"test:rooms": "node checks/large.mjs"`（或 python unittest 并入 `test:api`） |

---

## 9. 测试与验收标准

### 9.1 自动化测试

| 编号 | 层级 | 用例 | 断言 |
|---|---|---|---|
| T1 | 单测（`test_driver_state.py`） | `key_state()` 六种输入（env、file、缺文件、空文件、多行/短串、`BAY_AGENT_DISABLED=1`） | 返回的 `source`/`reason` 精确匹配 §4.1 枚举；`reason` 不含密钥字符串 |
| T2 | 单测 | `block_reason()` 优先级 | 逐条构造 9 种条件，输出与 §4.3 表一致，且 `ask()` 返回 `False` 时必有对应 reason（除冷却/并发） |
| T3 | 单测 | `driver_state()` 与 `driver()` | `paused/manual/thinking/error/rules(model 关闭)/model(DeepSeek)` 六态；`driver()` 旧词表映射（`model→DeepSeek`、阻断→`本地降级`）；`m.fallback` 被映射为固定枚举而非原文；`checks/test_npcs.py` 既有断言不改仍通过 |
| T4 | 单测（`test_capacity.py`） | `World(data, capacity=2)` 第 3 个 `join` | 抛 `TownFull`（不是 `OverflowError`）；`join` 无出生点仍抛 `OverflowError` |
| T5 | 单测 | `consume(ticket, room=...)` 错线 | 返回 `{"wrong_room": "<正确线路>"}` 且凭证仍可被正确线路消费一次；二次消费返回 `None` |
| T6 | 单测 | `issue()` 选线与 202 | 有空位返回携带 `room` 的 ticket；全满且队列未满返回 202 队列信息；队列满返回 503 |
| T7 | 集成（`test_rooms.py`） | 两进程配置 `BAY_ROOMS=a:1,b:1` 与各自 `BAY_ROOM` | 凭证只被对应进程消费；连 `ws://.../ws/town/b` 到 `game a` 收到 `rejected:wrong_room` + 4010（v2 路由）；错线凭证被 `a` 拒绝时不销毁、随后在 `b` 成功消费一次；满线收到 `rejected:room_full` + 1013；观战者不增加 `residents`、只收到受限载荷、首条非 `depart` 命令回 `spectate:readonly` 一次 |
| T8 | 集成 | 租约竞争 | 同一托管角色在 a、b 两进程启动 `Director.sync()` 时只被一个进程绑定（`bay_agent_rooms.lease_owner` 唯一）；进程 kill 后 15 s 内另一进程接管 |
| T9 | 集成 | 全局小时配额（v2 修订，R3） | 双进程共享同一 DB 且 `Options(hourly=2)`：两进程合计 `agency_store.reserve()` 成功 2 次，第 3 次双方均返回 `None` 且 `feedback["error"]=="达到每小时限额"`；`dayCost` 很小的用例另断言「今日剩余预算不足」；`m.fallback` 分别为「已用完本小时模型额度」/「当日模型预算不足」 |
| T10 | 浏览器（`checks/large.mjs`） | 容量 4 的两线配置，5 个 WS 客户端 + 1 浏览器 | 第 5 个自动换线到 `shard-2`（`/ws/town/shard-2` 路由命中 200 握手成功）；两线满后第 6 个收到排队 UI；排队释放后拿到 `ready` 凭证并入场；`GET /api/queue/{id}` 用 `queue:owner` 反查成功；点击观战能收到 `state` 帧（无 `self.social/economy/home`）但输入被忽略、只提示一次；管理后台「概览」「实时地图」按线筛选显示在线/容量；`Daybook` 每个居民 `data-driver-mode` 存在且与 `life.npcs[].driverMode` 一致 |
| T11 | 浏览器（`npm test`） | 单线默认配置（不设 `BAY_ROOMS`） | 现有 `test.mjs`/`test_api.py`/`test_split` 全绿；WS 帧旧字段语义不变 |
| T12 | 真实模型冒烟（可选，`npm run test:agent-live`） | 配置有效密钥且后台开启自动调用 | 至少 1 条居民决策 `driverMode === "model"`，且 `deepseek === true`；不做 CI 必跑 |

### 9.2 手工验收（线上）

1. 实时服主机按 §4.6 写入密钥并重启 `game`；`curl -s https://aragonworld.online/api/health` 的 `rooms[]` 与 `online` 合理。
2. 登录游戏，打开「日程」：每位居民显示「本地规则 · 后台未开启自动模型调用」；打开「DeepSeek」：`deepseek === true` 后不再显示「尚未配置」。
3. 管理后台「全天托管」→「模型与费用」填单价/日预算并开启自动调用；等待 1–2 分钟，`Daybook` 中至少一位居民出现「模型（DeepSeek）」；将 `config["models"]` 关回后恢复「本地规则」并显示原因。
4. 人为把密钥文件名写错后重启 game：`/health.deepseekReason` 给出「未找到密钥文件 …」，玩家端 `Delegate` 显示「服务端未配置模型密钥」，不会暴露路径。
5. 启动 `game2`/`game3` 与网关渲染：`GET /api/rooms` 列出 3 条线；把主线路 `BAY_CAPACITY` 临时调为 2，连入第 3 个浏览器自动换线到 `shard-2`，状态栏显示线路名。
6. 管理后台「实时地图」「在线 Agent」按线切换，行数与该线在线一致；概览卡显示 `在线/容量` 与满线数。
7. 观战：全部线满时点击「观战」，可看到移动画面；按 WASD 无效果、无报错（`spectate readonly` 提示一次）；控制台确认观战连接的 `state` 帧不含 `self.social/economy/home`。

### 9.3 验收清单（Definition of Done 对照）

- [ ] `GET /health`（实时服）含 `deepseekSource/deepseekReason/room/capacity`；`state` 帧 `deepseek` 与 `deepseekReason` 与配置一致。
- [ ] 玩家端 `Daybook`、`AgentCenter`、`Adventure` 居民行均显示驱动模式（模型/本地规则）与失败原因；`Delegate` 按原因显示对应文案。
- [ ] `BAY_ROOMS`/`BAY_CAPACITY` 生效；满线自动换线；全满可排队或观战；观战不计容量。
- [ ] 凭证绑定线路，错线不消费（4010）；同一角色同一时刻仅一个进程持有（租约）。
- [ ] 全局小时配额跨进程生效；日预算仍由 DB 预留保证。
- [ ] 管理后台可按线看在线与容量、驱动分布。
- [ ] 单机版与未配置多线的部署行为与回归测试全绿。

---

## 10. 风险与缓解

| 风险 | 可能性 | 影响 | 缓解 |
|---|---|---|---|
| 线上密钥文件挂载为空目录（Docker 自动创建）导致仍 `deepseek:false` | 高 | 中 | `key_state()` 明确区分「未找到文件」，`/health` 与启动日志给出文件名；文档写清先在宿主机建文件；`set_agent_key.py` 校验 `.local/agent` 存在 |
| 误以为配置了密钥就会自动调用模型 | 中 | 低（体验） | 保留 `Options.models` 默认 `False`；玩家端与后台明确显示「后台未开启自动模型调用」 |
| 管理后台开启自动调用后费用超支 | 中 | 高 | 日预算与小时计数均由 `agency_store.reserve()` 在共享 DB 串行校验（`locked(c)` / `BEGIN IMMEDIATE`，v2 去掉重复的 Redis 计数）；`/health.agentModels` 可见；文档提示在模型商处同步设置消费上限 |
| 模型失败原因把内部异常或原始响应带进 WS 帧/日志 | 中 | 中 | `m.fallback`/`reserve()` 错误文案统一映射固定枚举；`public_reason()` 折叠文件路径；日志只打 `source/configured/reason` |
| 多线后同线假设被破坏（约见/组队/交易跨线不可用） | 高 | 中 | 明确「互动仅同线」，跨线时返回「对方在另一条线路」；文档显著说明；不承诺跨线实时互动 |
| 凭证窥视与消费之间的竞态 | 低 | 低 | `DELETE … RETURNING` 保证单次；最坏重试一次取票，不会重复入场 |
| `Director.sync()` 遇到满线时 `break` 导致后续托管角色不恢复 | 中 | 中 | 改为跳过并下轮重试；`TownFull` 与 `OverflowError` 分开捕获 |
| 多线系统居民重复（6×N 个模型调用） | 中 | 高 | 系统居民固定只由主线路调度；其他线仅展示静态日程（`driverMode:"paused"`、`driver:"主线路居民"`），不可对话 |
| Redis 不可用或未配置导致名册/队列失效 | 中 | 中 | `REDIS_URL` 为空且多线 → 启动 warn；`Presence` 方法均对 `None` 做单进程降级；Redis 异常时 `GET /api/rooms` 以本地配置兜底 `status:"offline"`，不 500；模型小时配额不依赖 Redis（走 DB，v2） |
| 租约漂移让两条线同时调度同一托管角色（重复发消息/重复扣费） | 低 | 高 | DB 条件更新 `WHERE lease_until < now()` 原子抢租；`renew` 每 0.6 s；`flush` 前若发现租约丢失立即 `unbind` 并停止调度（`Director.run` 顶部检查 `self.owns(k, now)`） |
| nginx 多线 location 与既有 `client_body_timeout`/`error_log` 重复声明，`nginx -t` 失败；或渲染出的 `/ws/town/<room>` 与 `game.py` 路由不匹配导致 404 | 中 | 高 | 渲染块只含 location 级 `proxy_*` 与 `Upgrade` 头，不重复 server 级指令；`gateway.sh` 用内嵌 python 文本替换且校验房间名白名单；`nginx -t` 失败时不 reload；`game.py` 同步新增 `/ws/town/{room}` 路由并原样透传 URI（v2）；保留「改完三步验证」 |
| 单线 32 人已经接近单进程 CPU 极限（inferred，未压测） | 中 | 中 | 以 `BAY_CAPACITY` 可调，`room_capacity()` 为唯一解析入口（v2）；新增压测脚本；线上先按 32 保守，再按 48 评估 |
| 新增 `bay_admissions` 列在旧 SQLite/Postgres 的迁移失败 | 低 | 高 | `_ensure_admission_columns` 幂等且与表创建同路径；`migrate-rooms` 子命令可单独执行；升级前备份；`room=''` 旧行兼容 |
| 前端自动换线循环（两条线互相满员） | 低 | 中 | 客户端最多换线 2 次，之后停到排队/观战 UI；`advisory` 记录当前尝试次数在 `Room.attempt` |

---

## 11. 实施顺序与回滚

**顺序（每步独立可提交、可回滚）**：

1. **模型可观测（无行为变化）**：`brain.KeyState` + `/health` 字段 + `driver_state/block_reason` + `life.npcs`/`summary`/`self.ai` 扩展 + 玩家端 `DriverBadge`/`Delegate` 文案 + 后台 `driverReason`。→ 先让线上「看得见」，再谈配置。
2. **线上配置操作**：文档 + `set_agent_key.py --print-status` + 管理后台开启自动调用的操作核对（不改代码行为）。
3. **容量参数与拒绝语义**：`TownFull`、`World(capacity)`、`spawn_points`、`rejected` 帧、`1013` 分支（单线即可验证）。
4. **凭证线路绑定 + 名册 + `/api/rooms`**：`passes` 新列与迁移、`issue` 选线/202、`consume` 错线不消费、`Presence` 名册、`GET /api/rooms`、4010/4011 关闭码；`game.py` 新增 `/ws/town/{room}` 路由（v2，可与第 7 步部署同步上线）。
5. **跨进程角色归属**：`bay_agent_rooms` 租约、`Director` claim/renew、系统居民仅主线路（全局模型配额沿用既有 DB `reserve()`，v2 无新增机制）。
6. **前端线路 UI、自动换线、排队与观战**：`api.ts`/`main.tsx`/协议类型/`large.mjs`。
7. **部署多线**：`compose.yml` 多实例、`gateway.conf` 占位符与 `gateway.sh` 渲染、`manage.py rooms`、文档、管理后台按线视图。

**回滚**：

- 配置回滚：删除或清空 `.local/agent/deepseek.key` 并重启 `game` → `deepseek:false`，自动回到本地规则（无需改代码）。
- 多线回滚：停 `game2/game3`，清空 `BAY_ROOMS`（api 与 game 均回到单线默认），重渲染网关；`bay_admissions.room/spectate` 与 `bay_agent_rooms` 表保留无副作用（旧代码忽略新列/新表）。
- 前端回滚：新字段均为可选；旧前端在单线配置下无需回滚。若必须回滚前端而服务端已升级，旧前端仍可入场（凭证 `room` 为 `''` 或单线主线路）。

---

## 12. 开放问题（交由评审/部署确认）

1. 线上实时服主机是否已有 `.local/agent/deepseek.key` 或 `DEEPSEEK_API_KEY`？（若已有，则缺口一是 `BAY_ROOM`/挂载路径/权限问题，按 §4.1 的 `deepseekReason` 即可定位。）
2. 线上是否已开通 Redis 供多线名册/排队使用（`compose.yml` 分服版已有 redis 容器；模型小时配额走 DB，不需要 Redis，v2）？单机版不需要。
3. 多线的初始容量与线数：建议先 `BAY_ROOMS=breeze:32,shard-2:32`（2 线 64 人），上线后按压测再增。
4. 排队是否需要公平性（FIFO 严格）还是可接受 Redis 尽力而为？本设计为尽力而为，若需严格公平需在 DB 增加排列表。
5. 系统居民是否需要在所有线都能被互动（本设计只主线路）？若需要，可改为每条线各 seed 一份 NPC 但不启用模型（规则驱动），这是后续可选项。
6. 观战连接是否允许匿名游客？本设计要求登录凭证（`spectate:true`），避免被用于滥连接。

---

## 附录 A：关键伪代码（供实施逐行对照）

### A.1 `Presence.rooms()`（`backend/common.py`，v2 修订 R9）

```python
def rooms(self):
    configured = room_list()   # [(room, capacity)]；room_list 内部已用 room_capacity() 解析容量
    if not self.redis:
        snap = self.value or {}
        online = len(snap.get("residents", []))
        cap = self.capacity
        return [{
            "room": self.room, "online": online, "capacity": cap,
            "status": "open" if online < cap else "full",
            "wsPath": room_path(self.room), "updated": snap.get("at"),
            "deepseek": bool(snap.get("deepseek")),
            "driver": driver_counts(snap.get("agents", [])),
        }]
    result = []
    seen = set()
    for room, capacity in configured:
        seen.add(room)
        raw = self.redis.get("bay:v2:room:" + room)      # 缺失/过期即离线
        meta = json.loads(raw) if raw else None
        if meta:
            result.append(meta)
        else:
            result.append({"room": room, "online": 0, "capacity": capacity,
                           "status": "offline", "wsPath": room_path(room),
                           "updated": None, "deepseek": False,
                           "driver": {"model": 0, "rules": 0}})
    # 只读列出「配置外」的残留房间（曾注册、无 TTL 的成员），不参与选线
    for room in sorted((self.redis.smembers("bay:v2:rooms") or set()) - seen):
        raw = self.redis.get("bay:v2:room:" + room)
        meta = json.loads(raw) if raw else None
        if meta:
            result.append({**meta, "status": "unconfigured"})
    return result
```

（Redis 异常时 `Presence.rooms()` 捕获 `RedisError` 并返回按 `configured` 全 `offline` 的列表，不抛 500；`driver_counts(agents)` 统计 `agent["driverMode"]` 的 `model` 与 `rules` 计数，仅覆盖有 `mind` 的被调度角色。）

### A.2 `POST /api/tickets`（`backend/api.py`）改动骨架

```python
@router.post("/tickets")
def ticket(req: Request, response: Response, body: TicketRequest, user=Depends(auth)):
    presence = req.app.state.presence
    rooms = presence.rooms()
    configured = {r["room"] for r in rooms if r["status"] != "unconfigured"}
    if body.room and body.room not in configured:
        raise HTTPException(422, "线路不存在")
    room = body.room
    char = body.character_id or user["active"]
    if not room and body.spectate:
        room = room_list()[0][0]               # v2 定稿：观战缺省主线路，允许满线
    if not room and not body.spectate:
        room = presence.recommend(char, body.kind)
        if room is None:
            # 全满：排队（§5.6）；队列也满则 503
            return queue_join(req, user)       # 202 {queued:true, queueId, position, size}
    grant = req.app.state.store.issue(user, token(req), body, room=room)
    response.status_code = 200
    return grant                               # 含 room、spectate（§5.3）
```

### A.3 前端 `roomPath` 与 `disconnected`

```ts
export const roomPath = (room: string) =>
  room === primaryRoom ? '/ws/town' : '/ws/town/' + encodeURIComponent(room)

// disconnected(code, info?)
if (code === 1013 && info?.reason === 'room_full' && reshards < 2) {
  reshards += 1
  notify({ phase: 'reconnecting', attempt: 0 })
  void retry({ reshuffle: true })
  return
}
if (code === 4010 && info?.room) {
  void retry({ room: info.room })
  return
}
```

（`primaryRoom` 由 `/api/rooms` 响应给出并缓存在 `api.ts` 模块级变量中；`info` 来自关闭前收到的 `rejected` 帧，存在 `let rejection: Rejected | undefined` 中，`onclose` 时读取。）

---

---

## 评审结论（Review Verdict）

**结论：有条件通过（approved with conditions）。**

本设计（v2）在可行性、完整性、一致性与右尺寸四个维度上经逐节核对源码后，两项核心能力缺口（DeepSeek 驱动可配置可观测 + 多线/跨进程扩容）方向正确、与现有架构（共享 SQL、Redis 快照、进程内 `World`/`Director`、WS v2）兼容，且不引入新的中间件或破坏性协议变更。v1 中 4 项 P0、9 项 P1 已在 v2 正文直接修订完毕（见「评审记录」R1–R13），**没有未解决的 P0/P1**。

### 通过条件（实施时须满足，均为 v2 已写入正文的约束）

1. **`driver()` 旧词表冻结**（R1）：实现 `driver_state()` 时必须保留 `driver()` 返回 `DeepSeek / 本地规则 / 本地降级 / 思考中 / 调度异常 / 已暂停 / 手动`，不得改动 `apps/admin-web/src/Npcs.tsx` 与 `checks/test_npcs.py` 的既有断言；后台与协议优先读 `driverMode`/`driverReason`。
2. **分线 WS 路由必须落地**（R2）：`backend/game.py` 实现 `@router.websocket("/ws/town/{room}")` 且校验 `room == BAY_ROOM`；网关 `proxy_pass` 不带尾斜杠原样透传 URI；部署验证需覆盖 `/ws/town` 与 `/ws/town/<room>` 两条路径。
3. **不新增 Redis 模型配额**（R3）：全局小时/日费用闸只沿用 `agency_store.reserve()`（共享 DB）；`ask()` 只保留 `next_call` 本地节流；`block_reason` 第 7/8 条读 `m.fallback`（经 `clean_fallback` 映射）。
4. **观战契约统一**（R4）：`World.spectator_queues: dict[int, asyncio.Queue]` + `World.spectator_room`；`admit()` 返回四元组 `(resident, queue, session, spectate)`；`live()` 最外层 `finally` 清理；观战只读载荷不含私有 `self` 字段；首条非 `depart` 命令回 `spectate:readonly` 一次。
5. **非主线路系统居民字段写入者**（R5）：由 `Director.locals_tick()` 在非主线路时补写 `life.npcs` 的 `paused/driver/driverMode/driverReason`；`TownLife.talk` 增加 `key not in director.locals` 守卫。
6. **容量唯一解析**（R6）：api 与 game 共用 `common.room_capacity(room)`（`BAY_ROOMS` > `BAY_CAPACITY` > 32）。
7. **租约语义**（R7）：单表 `bay_agent_rooms`；`issue()` 调 `assign_room()` 只改归属不动租约；`Director.bind(p, force=False)`，玩家本人连接 `force=True`；`sync()` 遇到满线或 claim 失败跳过该角色并下轮重试（不 break）；`flush()` 前校验 `owns(k)`。
8. **降级原因枚举完整**（R8）：覆盖 `infer()` 6 类与 `reserve()` 2 类，`今日剩余预算不足 → 当日模型预算不足`（保留「预算」二字以兼容 `checks/test_npcs.py:172`）。
9. **排队/名册接口自洽**（R9/R10/R11）：`queue_add/queue_find/queue_position/queue_pop/queue_size/touch_queue` + `bay:v2:queue:owner:<queueId>`；`consume()` 返回 `room`、`spectate`；`rooms()` 按 A.1 伪代码（去掉恒真条件、补 `unconfigured` 残留房间）。
10. **版本与运行模式分支**（R12）：`common.VERSION = "0.9.1"` 统一来源；`live_all()` 区分单机版与分服版（§4.2）。
11. **网关脚本可执行**（R13）：`gateway.sh` 用内嵌 `python3 -` 文本替换（房间名白名单 `^[a-z0-9-]{1,32}$`，无分线替换为注释），不重复 server 级指令、每个 location 显式 `proxy_read_timeout 1h`，并保持 `nginx -t → systemctl reload nginx → curl` 三步验证。

### 不阻塞通过的 P2 建议

- R14–R23 为建议项（驱动分布仅统计被调度角色、`/api/admin/rooms` 复用 `/api/rooms`、`request()` 无需改、`AgentAi`/`TownAi` 拆分、`Brain.__init__` 赋值顺序、`spectate` 缺省线路定稿、观战载荷瘦身、`开发计划.md` 可选、nginx 前缀匹配、`Social` 同线检查无需逐 action 改），实现时按正文采纳即可。

### 复核签名

- 评审文档：`docs/plans/online-agent-scale/spec.md`（v2）
- 复核范围：当前源码（`backend/`、`packages/protocol/index.ts`、`apps/game-web/src/`、`apps/admin-web/src/`、`deploy/`、`checks/`）
- 未解决 P0/P1：**0 项**

---

（完）
