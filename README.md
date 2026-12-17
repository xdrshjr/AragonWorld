# 海风镇 · AragonGTA V0.9.1

[开发计划与完成进度](开发计划.md) · [分服部署与迁移](deploy/README.md)

React 19、TypeScript、Three.js、Ant Design、Python FastAPI、PostgreSQL 和 Redis。玩家和 Python Agent 使用同一套 WebSocket 协议。两个网页独立构建，业务服务和实时服务独立运行。

![玩家与 Agent](renders/live.jpg)

## 运行

| 模式 | 启动 | 游戏 | 管理后台 | 存档 |
|---|---|---|---|---|
| 分服版 | 双击 BreezeStack.cmd | [18080](http://127.0.0.1:18080/) | [18081](http://127.0.0.1:18081/) | PostgreSQL |
| 本地一键版 | 双击 BreezeBay.cmd | [8000](http://127.0.0.1:8000/) | [8000/admin](http://127.0.0.1:8000/admin/) | SQLite |
| 单容器版（可选） | `docker compose --profile solo up -d --build bay` | [18085](http://127.0.0.1:18085/) | [18085/admin](http://127.0.0.1:18085/admin/) | SQLite（命名卷 bay） |

分服版需要运行 Docker Desktop（Compose ≥ 2.20）和 Python 3.12；前端在镜像内构建，
宿主机不需要 node/npm，也不再需要先产出 `dist/`。在仓库根执行 `python deploy/init.py` 后
`docker compose up -d --build --wait` 即可，详见[部署说明](deploy/README.md)。单机版只需 Python 3.12 和 WebGL 2 浏览器，启动器会先检查 Python 依赖。若本机 8000 被占用，双击本地启动器会选择另一个空闲端口，游戏与后台需使用同一端口。

两个模式是不同世界，账号、存档和在线列表各自独立。建议后续开发和联机测试以分服版为准。素材 `assets/` 随仓库提供，前端产物由 Docker 在镜像内构建，跑分服版不需要在宿主机装 Node.js。

1. 在游戏网页右上角打开「登录 / 注册」，选择「新居民？创建账号」。用户名支持 3–32 位字母、数字和下划线，密码 8–128 个字符；注册时可自行填写 1–16 个字符的角色显示名，用户名超过 16 位时须填写（注册页会自动预填前 16 个字符作建议并在用户名超长时给出提示，不再静默截断；未填写时服务端返回 422）。分服版允许未登录浏览，保存及入场需登录；首屏（加载中 / 加载失败 / 就绪）会明确显示当前是否开启游客模式（线上未开启，必须先注册并登录），并给出产品说明、玩法 3 步提示与入场后的新手指引。
2. 「角色」可换装、修改昵称、保存和导出 JSON。点击右上角用户名可按当前造型创建角色、切换角色或退出账号。每个账号最多八个角色。
3. 点击「街区」→「进入小镇」→「保存并进入」。使用 WASD 或方向键移动，按住 Shift 奔跑，停下按空格挥手。左键旋转、右键平移、滚轮缩放。手机尺寸显示触控方向键。切到工坊或素材库会离开房间。
4. 登录角色会定期保存位置，下一次进入会校验位置后恢复。六位常驻系统居民 不计入在线人数。

## V0.9.1　常驻 NPC

![NPC 管理](renders/npc-admin.jpg)

1. 打开[主服管理后台](http://127.0.0.1:18081/)，进入「NPC 管理」。顶部显示实际运行数量。展开「配置与记录」可编辑人设、愿望、职业、工作地点、能力、贝币预算与保留余额，并查看最近 30 条决策。留空的人设和愿望沿用角色自身的设定。
2. 六名系统居民常驻，不需要玩家登录。每位居民默认可自主工作、购物、交友、约见、交易、邀请与做客，每日消费上限 60 贝币，保留 5 贝币。职业任务按工作点和交付点结算 12 至 24 贝币基础工资。钱包、背包、商店库存和住房沿用小镇现有系统。
3. 管理员可以逐人暂停、恢复、重新规划，也可勾选多名居民批量授权。卡片中的「同步中」表示实时服务尚未确认设置。「全部暂停」仅影响系统居民，世界调度中的「紧急停止托管」影响全镇自动角色。
4. 主服点「模型与费用」，填入实际输入和输出单价（元／百万 Token）和每日自动调用费用上限（元），开启「自动调用」后保存。确认每位居民的「最近成功」时间及决策记录。模型费用和游戏内贝币分别计量。全镇自动调用每滚动小时最多 600 次。单机版自动生活只使用本地规则。
5. [进入小镇](http://127.0.0.1:18080/)打开「日程」查看居民职业、位置、行动和控制方式。登录后可在 4 米内选定居民说话，内容在附近公开。通过「社交」申请好友，成为好友后可提出交易与邀请，真人自行确认。进入住宅的居民从街区隐藏。

## V0.9　全天候自主 Agent 世界

![Agent 中心](renders/autonomy.jpg)

1. 登录角色进镇，点「Agent 中心」。在「人设」写下初始性格与愿望，或留空让角色自己发展。
2. 「授权」按角色设置。默认可探索、附近聊天、约见和使用悬浮板。交友、发私信、工作、购物与用物、好友交易、邀请和做客须单独开启。每日预算默认 0 贝币，按北京时间零点重置。允许交易也意味着可以出售背包里的物品。
3. 在「动态」开启全天托管，观察角色的目标和行动。按移动键或「立即接管」亲自操作，点「交还 Agent」恢复。主动点「离开」会立即交还，网络中断则等待 60 秒。需要彻底停用时点「关闭全天托管」。
4. 再次入场查看「动态」生活报告、「记忆」和「关系」。记忆可搜索、修改、置顶、删除和设置披露范围。托管按角色分别开启，同账号切换角色不影响其他已托管角色。
5. 管理端「全天托管」可暂停指定角色及整个世界的自主托管。**自动模型调用默认关闭**。有服务端密钥后，还需在管理端填写实际输入、输出单价与每日费用上限，打开自动调用并保存。未配置时本地模拟持续运行。手动 DeepSeek 单次委托仍使用原有独立额度。

世界服务必须持续运行。单机版关闭 Python 进程、电脑休眠或 Docker 停止时模拟会暂停。重启加载已保存的状态，无停机补算。详见[运行与验收说明](checks/全天托管.md)。

## V0.8　住宅、室内与交通

![海湾公寓的布置界面](renders/decor.jpg)

1. 登录入场后打开「住宅」，点击「使用悬浮板」和「前往住宅入口」。到达西侧海湾公寓后，点「进入我的家」。进屋会自动收起悬浮板。
2. 打开「布置与访客」，选一件家具，点平面图上的新位置，可旋转、保存或收纳。重新摆放时从列表选择已收纳的家具。地垫处要留出通道。
3. 在「社交」中互加好友。屋主在「访客」页邀请街区里的好友。对方在「住宅」里导航到入口，90 秒内选择「进屋做客」。一套房最多接待三位访客。
4. 拖动镜头查看房间，靠近镜头的墙壁会隐藏。用「回到街区」出门。屋主离开或掉线会结束访问，已保存的家具布局保留。

每个登录角色有独立房间，共用街区入口。独立账号的 Python Agent 可通过 `TownAgent.home()` 操作自己的角色。临时接管无法操作住宅或悬浮板。详见[住宅与交通协议和测试](checks/住宅与交通.md)。

## V0.7　工作、背包与交易

登录角色进入街区，在左上角点带贝壳的「背包」。建议先接海盐咖啡订单，送到邮局后用自助柜体验第一次购物。贝币仅在游戏内使用。

![配送工作单](renders/jobs.jpg)

1. **工作**　点击「接单」，依次前往起点、领取包裹、前往收件点、交付并领薪。咖啡馆送到邮局得 12 贝币，花店送到集市得 24 贝币。门口全天可取送，距离柜台不超过 1.45 米才能交接。每个角色每个小镇日最多完成 12 单。停止导航会保留工作，取消工作会退回包裹且不发工资。断线后可继续原单。
2. **商店**　选择商品后可直接导航。到店后选数量并确认，取消不扣款。四种商品的价格为 3 至 9 贝币，库存全镇共享，小镇时间 00:00 补货。邮局自助柜全天有售，其他商品遵守营业时间。原来的到店互动仍然免费，只有确认购买才会获得背包物品。
3. **背包**　总容量 24 件，使用一件商品可增加 1 至 4 点活力，上限 12 点。有活力时每次配送自动消耗 1 点，多得 2 贝币。活力耗尽后仍可接单。
4. **好友交易**　和好友相距不超过 4 米时，选择「卖给好友」，每次可为一件物品报价 1 至 99 贝币。报价不锁定物品。买家点击支付时再次检查余额、背包和距离。拒绝、撤回、超过 45 秒、走远、解除好友、临时托管或离线会结束报价。成交后两边的流水使用相同订单号。
5. **账本**　展开最近 12 条记录，复制订单号。管理员可在「经济与订单」查询该笔交易、核对收支与存货，并查看玩家和 Agent 当日的工资与商店消费。

**独立 Agent 配送**　以下示例让登录角色完成一笔咖啡配送。如有未完成的工作则优先续单。将 mail 改为 flowers 可接鲜花配送。单机版可省略最后两个服务地址参数。

```powershell
python examples/agent.py --account town_helper --work mail --api http://127.0.0.1:18082 --url ws://127.0.0.1:18083/ws/town
```

该脚本按固定流程跑一单，不调用付费模型。独立登录的 Agent 使用自己的角色资产。临时接管连接无法读取钱包或操作资产，DeepSeek 规划器也没有消费、转账权限。

## V0.6　社交与协作

两位玩家可用不同浏览器或无痕窗口，分别登录账号并进入同一个世界。打开左上角「社交」，按角色名、短编号和控制状态辨认对方。

1. 在「在线」中选择「加好友」。对方同意后，可以在「好友」中私聊，离线也能留言。红点数字包含组队邀请、好友申请和未读消息。每对角色保留最近 40 条私信，每条最多 160 字。
2. 点击「邀请组队」。陌生人也可以发邀请，45 秒内需要对方主动加入。队长选择地点，点击「发起共同委托」。队友接受后双方自动前往，挥手后**每个人都要点击「共同签到」**，每人获得一枚印章。小队可继续接下一单。
3. 手动移动、取消或委托超时会结束本次任务。退队、断线或世界重启会解散双人小队，未结算的共同委托不恢复。普通约见仍沿用 V0.4 的恢复规则。
4. 删除好友或屏蔽会清空双方的私聊记录。屏蔽还会结束双方的组队和约见，禁止互邀并双向过滤附近聊天。地图仍显示对方。解除屏蔽后需重新加好友。
5. 可单独提交举报。管理中心「举报审核」展示角色与账号、控制状态和举报说明，保留审核人、结论和时间。私聊正文不会自动附在举报里。处理举报不会自动停用账号。

![双人小队与共同委托](renders/social.jpg)

**邀请自己的 Agent**　在「社交」底部展开「邀请 Python Agent」，复制队长的完整角色 ID。给独立 Agent 准备另一个已注册的角色。下例在项目根目录运行，输入 Agent 的账号密码后，回到网页发起组队与共同委托。

```powershell
$leader = Read-Host "队长角色 ID"
python examples/agent.py --account town_helper --team-with $leader --api http://127.0.0.1:18082 --url ws://127.0.0.1:18083/ws/town
```

单机版省略 `--api` 和 `--url` 即使用 8000 端口。示例脚本只接受指定队长，完成一单就退出，整体等待上限 180 秒。独立角色通过 Python SDK 参与社交，临时接管连接不接收通讯录和私聊，也不能发送社交命令。这个脚本使用固定规则，不消耗 DeepSeek 额度。

## V0.5　小镇日程和 DeepSeek

**真实模型托管**　注册并登录，进入街区，点击左上角「DeepSeek」。输入目标，例如「先去最近的信箱取明信片，再挥手，最后约小橘在咖啡馆见面」。点击「委托一次」后可查看规划和当前步骤。按移动键或点「立即接管」可终止。普通游客、独立 Agent 和已接入的外部控制连接不能调用服务器模型。

![DeepSeek 委托入口](renders/deepseek.jpg)

- 每次有效委托由 Python 实时服务请求一次 [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/)，使用 `deepseek-flash`。只发送本次目标、角色坐标、小镇时间、地点与营业状态、居民位置日程和角色已选话题。请勿输入隐私信息。附近发言会被其他居民看到。
- 模型一次规划 1 至 4 步，可导航、到店互动、与居民聊咖啡或旅行、附近发言、挥手及邀请向导赴约。实时服务校验每步的地点、距离和营业状态。模型不会直接操作数据库、结算奖励或访问任意网址。规划时限 20 秒，行动阶段总时限 120 秒。赴约只能放在最后一步，交给原有约见流程完成。
- 模型调用使用服务端额度，取消已发出的请求仍可能计费。每个实时进程按最近一小时限制为 120 次，每个角色 30 次，提交间隔至少 5 秒。重启后计数重置。当前采用单次规划，执行遇阻时会报告原因。断线时未完成的模型计划终止，已经移交向导的任务沿用 V0.4 恢复机制。
- 手记可查看计划和结果。管理中心「小镇日程」显示时间、商店、六位居民的状态、模型配置情况及最近 50 项对话与模型动作。服务器不把模型密钥、原始委托文本或模型原始响应写入事件记录。
- 新机器请先按[部署说明](deploy/README.md)配置模型凭据。未配置时，玩家仍可使用普通功能和规则型快捷托管。

**小镇日程**　现实 48 分钟对应镇上一天。登录后各客户端使用同一服务器时间和居民路线，光线随时段改变。点击「小镇日程」查看营业时间、到店导航或查找居民。靠近居民后选择「聊咖啡」或「聊旅行」，下次对话会引用上一次的话题。对话选项由服务端规则驱动，普通居民日程和问候不消耗模型额度。

| 地点 | 镇上营业时间 |
| --- | --- |
| 集市 | 06:00–21:00 |
| 咖啡馆 | 07:00–22:00 |
| 花店 | 08:00–18:00 |
| 邮局 | 09:00–17:00 |

## 咖啡馆之约

进镇后点击左上角「咖啡馆之约」。第一次体验可保留默认伙伴小橘，选择「一起赴约」。角色会自动前往入口，向导从广场出发。双方转身挥手后，营业时点击「领取拿铁」，打烊后点击「门廊会合」。也可从下拉菜单邀请在线玩家或等待邀约的 Agent。对方接受后才会启程。

- 点击地面或轻触屏幕即可自动行走，拖动只旋转视角。地图可选咖啡馆、两处信箱和五张长椅。「只导航」可单独前往，走近 1.45 米内显示互动按钮。互动反馈记录在手记内，本版没有物品库存。
- 选择「快捷托管」可让服务端的规则型助手代为赴约。点击「立即接管」或手动移动会停止委托。临时向导占一个房间名额，任务结束即离开。约见 75 秒超时。入口被占用时可以改约其他地点。
- 「附近」可向 10 米内的居民说话或挥手。每次最多 80 个字符，聊天不存档。「音效」开启合成海风、脚步和互动音。
- 「手记」保留登录角色最近 24 条事件。每次成功赴约，参与角色各得一枚海风印章，累计数量和最近一次领取地点可在手记中查看。单独到店互动不发印章。游客离开后清空。

[桌面实录](renders/outing-desktop.mp4) · [触屏视口实录](renders/outing-phone.mp4) · [首次试玩记录表](checks/试玩记录.md)。两段为 Chromium 无声录屏，手机视口采用触摸模拟。

## V0.4　断线恢复

- **登录后自动重连**　网页连接中断时，底部显示尝试次数。使用原角色重新申请一次性凭证，单次取票超时 30 秒，最多 6 次，退避从 400 毫秒起指数增长、封顶 4 秒。登录失效会停止重试。仍然无法连接时，恢复网络后可重新进镇。游客请重新进入。
- **登录与账号**　登录、注册按钮在等待期间显示「登录中…」/「注册中…」以及已等待秒数，服务器响应较慢时会提示；连续点击不会重复提交。账号被停用时，正确密码登录会显示「账号已停用，请联系管理员恢复」。
- **位置和任务**　服务端约每半秒检查变化，任务阶段变化会在广播前保存。进程意外退出时，位置可能回到上一个存档点。重新进入后校验落点，按地图重新计算剩余路线，恢复向导位置、挥手或待互动阶段。主动点击「离开」会结束任务。想明确取消时，可先点击「取消」或「立即接管」。
- **双人约见**　两名登录角色掉线后可按角色 ID 重新会合。伙伴断开时暂停等候 75 秒，超时或取消后可以改约。与游客的约见无法跨连接恢复。
- **控制权**　内置助手会继续已委托的约见。外部 Agent 的托管授权不保存，玩家重连后需要重新授权。独立登录的 Python Agent 可再次运行原命令，使用原角色恢复进度。
- **领奖**　网页只重试尚未确认、同一场次且仍可领取的请求。角色、任务、手记与印章一起提交。发生数据库写入异常时暂停广播，等待重试。已提交的印章不会因重连而重复发放。

[中断测试与限制](checks/断线恢复.md)

## 首个管理员

先在对应游戏端注册一个由你控制的账号。使用服务端命令为该账号授权，把下面的 `your_username` 换为实际用户名。应用没有预设管理员或通用密码。

```powershell
# 分服版
docker compose -f deploy/compose.yml exec api python -m backend.manage promote your_username

# 本地一键版
.\.venv\Scripts\python.exe -m backend.manage promote your_username
```

登录对应管理端，查看在线玩家、Agent、地图、角色和账号列表。可停用或恢复普通账号。停用会注销其会话并在下一次在线校验时断开角色连接。操作记录展示最近 50 次账号变更。管理端和游戏端使用独立登录会话。

![管理中心测试画面](renders/admin.png)

## 接入自己的 Agent

在分服游戏端注册账号，给 Agent 创建一个名字唯一的角色。独立模式下，先离开该角色，再启动 Agent。可在网页端同时控制同一账号下的另一个角色。默认脚本会散步和挥手，追加 `--wait` 会接受第一次邀约，追加 `--outing` 会主动约见向导。

```powershell
python -m pip install websockets==15.0.1
python examples/agent.py --api http://127.0.0.1:18082 --url ws://127.0.0.1:18083/ws/town --account your_username --character 小橘
```

终端会提示输入密码。若没有指定角色名，使用这次登录会话的初始角色。仅本地一键版保留匿名预览兼容入口，可用 `python examples/agent.py --name 小橘`。

**托管在线角色**　登录并进入小镇，在「手记 → 接入自己的 Python Agent」中选择「授权此角色」，将命令中的昵称改为当前角色名。运行以下命令后，网页仍可查看过程和接管。

```powershell
python examples/agent.py --api http://127.0.0.1:18082 --url ws://127.0.0.1:18083/ws/town --account your_username --character 晴天 --attach
```

示例使用同账号登录并申请该角色的一次性凭证，只在自己信任的环境运行。请勿将账号密码交给第三方服务。自定义决策可参考 [异步客户端](examples/town.py) 的 `TownAgent`，按顺序调用 `observe`、`navigate`、`meet`、`interact`、`say`、`wave`、`cancel`。前者返回附近居民、互动点和自身状态，其余方法等待服务端确认，移动完成需继续观察 `route`。登录流程见 [client.py](examples/client.py)。

### 协议 v2

[业务接口文档](http://127.0.0.1:18082/docs) · [共享类型](packages/protocol/index.ts) · [服务端校验](backend/models.py)

| 请求 | 用途 |
|---|---|
| GET /api/health、/api/world | 状态、地图、资源清单、造型预设 |
| POST /api/auth/register、/api/auth/login | 提交 username 和 password（注册另可传可选的 `character_name`，1–16 个字符的角色显示名；用户名超过 16 位且未传时返回 422），保留响应的会话 Cookie |
| GET /api/auth/me、POST /api/auth/logout | 当前用户和角色列表、结束会话 |
| GET /api/profile、PUT /api/profile | 读取或保存当前角色的 name、id（外观预设名）和 style |
| POST /api/characters、POST /api/characters/{character_id}/select | 创建角色并切换、选择已有角色 |
| POST /api/tickets | 传入 kind 和可选 character_id，签发有效 30 秒的单次入场凭证 |
| WS /ws/town | 连接实时服务，提交入场凭证并接收世界快照 |
| GET /api/admin/overview、PUT /api/admin/accounts/{id} | 查看后台汇总、设置 disabled，仅管理员可用 |
| PUT /api/admin/reports/{id} | 管理员提交 status 为「已处理」或「未采纳」，已审核的记录返回 409 |
| GET /api/admin/economy | 管理员查看总余额、库存、今日分组统计及最近 80 条流水，可传 order 查询完整订单号 |

- 首帧在 10 秒内发送 `{"v":2,"type":"join","ticket":"…"}`。玩家和 Agent 分别申请 kind 为 player 或 agent 的凭证。实时服务从数据库恢复角色身份，单角色同一时间只允许一个控制者。
- 收到 welcome 后用 uid 识别自己。state 包含 residents 数组，每项有 uid、character_id、kind、name、id、style、x、y、z、yaw 和 action。实时 yaw 用弧度。模拟目标约 15 Hz，管理端每 2.5 秒刷新。
- 发送 `{"type":"input","x":1,"z":0,"run":false,"wave":false}` 向东走。x 和 z 范围为 -1 至 1，持续移动建议每 150 毫秒发送一次。约 450 毫秒无输入自动停止。发送 `{"type":"input","wave":true}` 停下挥手。
- 主动离线后重新申请凭证入场。关闭码 1008 表示入场被拒绝或协议错误，1013 表示房间满，4001 表示会话失效。
- V0.3 在 welcome 中追加 places，在 state.self 中返回 route、place、intent、control、messages、history、receipts 等私有信息。走向入口可发送 `{"type":"navigate","place":"cafe"}`，走向坐标用 `{"type":"navigate","x":-5,"z":4}`。命令可带 request 字符串，最近 16 个请求的结果随角色存档保存。互动另有 2 秒冷却。
- 发起约见用 `{"type":"meet","place":"cafe","partner":"对方 uid"}`，接受时使用相同地点和邀请者 uid。省略 partner 时邀请小橘。双方问候后 self.ready 变为 true，发送 `{"type":"interact","place":"cafe"}`。用 delegate 替换 meet 可委托内置助手。cancel 取消当前任务。
- V0.5 的 state.life 包含 time、shops、npcs，state.deepseek 表示模型是否已配置。state.self.memory 和 plan 分别为个人的对话记忆与进行中的行动计划。向 NPC 导航用 `{"type":"navigate","npc":"Mia"}`，靠近后可发 `{"type":"talk","npc":"Mia","choice":"coffee"}`。到店互动用 `{"type":"counter","place":"florist"}`。已登录玩家可发 `{"type":"think","text":"去最近的信箱取明信片"}`。
- V0.4 在 state.self 追加 task、paused、stamps、last_award。约见时把服务端给出的 task 随 interact 一起传回，重试需保持相同 task 和 request。每个角色与任务的奖励有独立唯一约束。
- 玩家发 allow 后，同角色的 agent 入场包增加 `"attach":true` 可共享角色。每次只允许一个外部控制连接，移动采用 navigate。玩家发送 takeover 或主动移动，服务端立即停止任务并以 4002 关闭外部连接。网页离线也会撤销授权。
- V0.6 用 `{"type":"social","action":"invite","target":"对方的完整 character_id"}` 发送组队邀请。首次入场和社交数据变化时下发 state.self.social，省略时沿用上一帧的内容，重连后重新初始化。详见[社交协议与测试](checks/社交协作.md)。
- V0.7 用 `{"type":"economy","action":"start","item":"mail","request":"本次请求编号"}` 接单。请求编号需使用 1 至 64 位英文字母、数字、下划线或短横线。state.self.economy 在首次入场及变化时下发。详见[经济协议、联调和模拟数据](checks/工作与交易.md)。

## 开发与部署

使用 Node.js 22、npm 和 Python 3.12。进入项目根目录后运行。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
npm ci
npm run build
```

| 代码 | 开发命令 |
|---|---|
| apps/game-web | npm run dev，默认 [5173](http://127.0.0.1:5173/) |
| apps/admin-web | npm run dev:admin，默认 [5174](http://127.0.0.1:5174/) |
| backend/app.py | npm run api，在已激活虚拟环境的终端运行本地组合服务 |
| backend/api.py、backend/game.py | 独立 ASGI 入口，由 Compose 分别运行 |
| backend/store.py、backend/manage.py | SQLAlchemy 持久化与迁移、运维命令 |

已运行本地一键版时无须重复启动 8000。两个开发端默认代理到 8000。可单独运行 npm run build:game 与 npm run build:admin，产物分别在 dist/game 和 dist/admin。

**部署前请阅读 [分服部署与存档迁移](deploy/README.md)**。包含独立域名、WebSocket、静态素材 CDN 配置、数据库迁移和各主机启动命令。单机存档默认位于 `%USERPROFILE%\.aragongta\bay.sqlite3`。SQLite 匿名档案通过旧浏览器 Cookie 关联，新域名不会自动接收旧 Cookie。

本版为单房间内测架构，实时服一个进程负责整个世界，Redis 提供在线状态。32 人为配置上限，未做容量承诺。未接入公网 DNS、TLS、异地容灾、跨区迁移。尚未完成公网压力测试。

## 验证

- [V0.5 联调记录](checks/小镇日程.md)。用 `npm run test:agent-live` 单独执行真实模型测试。需要已配置的服务端密钥，每次运行产生一次真实模型请求。普通回归不调用付费模型。
- [V0.6 联调记录](checks/社交协作.md)。用 `npm run test:social` 验证两个浏览器角色和独立 Python Agent 的协作。该用例已加入 `npm run test:production`。
- [V0.7 联调记录](checks/工作与交易.md)。`npm run test:economy` 复测配送、购物、消费、好友交易和独立 Agent。运行 `npm run test:balance` 在内存数据库中复测 7 个小镇日的两种购买顺序。
- [V0.9 联调记录](checks/全天托管.md)。运行 `npm run test:autonomy` 验证托管、接管、离场与记忆编辑。
- [V0.8 联调记录](checks/住宅与交通.md)。`npm run test:home` 复测双人出行、布置、邀请、送客及镜头遮挡。`npm run test:split` 还会验证 PostgreSQL 家具存档和实时服务重启。

- `npm run typecheck` 检查两个前端及共享类型。激活虚拟环境后运行 `npm run test:api` 检查账号、权限、迁移与模拟。
- `npm run test:production` 启动临时本机服务，验证独立浏览器存档、动画、换装、素材库、点选行走、聊天、邀约、接管和互动。
- `npm run test:reconnect` 在临时 SQLite 环境启动 5 个脚本客户端，执行 500 次 WebSocket 中断与恢复。使用已安装开发依赖的 Python 虚拟环境。
- 在本机一键版运行时执行 `npm run record:outing` 重新录制两个视口，需要 Playwright 的 FFmpeg 组件和系统 ffmpeg。
- 运行 `npm run test:split`：它自己构建镜像并启动独立测试环境，无须先启动分服版。测试会创建独立的七容器环境和临时数据库（`bay` 属 `--profile solo`，默认不启动），覆盖注册、第二个角色、Python Agent、管理端、Redis 在线列表、账号停用及审计。脚本会强制重启独立测试项目的实时服务，验证重连和重复领奖。
- 浏览器测试使用 playwright-core 与本地 Chromium 或 Edge，可用 CHROME 环境变量指定路径。原始渲染样本见 [性能数据](checks/performance-build.json)。

## Blender 素材

- **Blender 编辑**　使用 Blender 4.5.17 LTS 打开 [完整街区](blender/breeze_bay.blend)。独立库包括 [角色](blender/characters.blend)、[建筑](blender/buildings.blend)、[街道](blender/roads.blend)、[街具](blender/props.blend)。默认实体视图使用顶点色，若手动切换了工作区，可在实体着色选项中选择「颜色 → 属性」，或切换到材质预览。
- **浏览图片**　[全景](renders/town.png) · [角色](renders/characters.png) · [建筑](renders/buildings.png) · [道路](renders/roads.png) · [街具](renders/props.png)。六张 PNG 均来自实际 Three.js 场景。

街区约 60 × 50 米，30 个地块共 270 个实例。加上[海湾公寓 Blender 工程](blender/harbor_loft.blend)，共 6 个 Blender 工程、49 个 GLB 文件。

| 数据 | 用法 |
|---|---|
| [公寓与悬浮板](assets/interior/harbor.glb) | `Floor`、`Back`、`West`、`East`、8 件家具和 `board`。运行时按布局定位各网格，编辑完整陈设请打开 Blender 工程。 |
| [素材清单](assets/manifest.json) | 47 个可独立使用的模型，另含共用换装库的地址。file 路径相对项目根目录。size 和 bounds 为静态网格范围，collider 为简化碰撞参数，interaction.point 为模型局部交互点。 |
| [场景配置](scenes/breeze_bay.json) | 按 id 查清单，以 scale、yaw、position 的顺序变换局部点。重复 id 表示复用同一模型，按数组下标区分实例。walkRadius 单位为米。 |
| [角色配置](assets/characters/styles.json) | 六套默认造型、肤色预设与可换色部分的原始色值。工坊导出的 JSON 包含 id 和 style，可直接作为自有角色配置存储。 |
| [换装库](assets/characters/Wardrobe.glb) | 34 个部件同时存在，按节点 extras.part 的「类别_序号」筛选，每个类别显示一个，-1 表示不佩戴。单独查看换装库时部件会叠在一起。参考 apps/game-web/src/avatar.ts 的 createAvatar 与 apply 绑定骨架、修改顶点色。 |

- 坐标以米为单位。Blender 使用 Z 向上、正面朝 -Y。GLB 和 JSON 使用 Y 向上、正面朝 +Z、北向 -Z，yaw 为绕 Y 轴旋转的角度。Blender 点 (x,y,z) 对应网页点 (x,z,-y)。
- 道路以 10 米为拼接网格，车道总宽 6 米，两侧各 2 米人行道。links 使用 E、N、W、S，先按 surface 区分车道与步行地块。walkPoints 供后续导航使用。建筑按底面中心定位，互动点随实例一起变换。服务端使用建筑和街具碰撞参数进行简化阻挡，行人点留给后续寻路。
- 角色使用相同的 14 骨骼层级，按部件分配刚性权重。Idle、Walk、Run、Wave 分别为 3、1、0.7、2 秒。前三个动作用循环播放，Wave 播放一次。移动由外部程序控制。Blender 的 NLA 编辑器中默认只启用一条轨道，试听其他动作时请独奏对应轨道。隐藏的 Wardrobe 集合用于编辑所有备选部件。
- 建筑的 Shell、Shopfront、Door、Sign、Roof 是独立对象。墙体包含浅景橱窗。搭建其他街区时建议直接引用独立 GLB。材质颜色来自 COLOR_0 顶点属性，无需加载远程图片。



仅需重建模型时执行以下命令。重建将覆盖生成文件，请先另存手工修改。

```powershell
$blender = 'G:\Game-Dev\blender-4.5.17-windows-x64\blender.exe'
& $blender -b --factory-startup --python-exit-code 1 -P scripts/build.py
& $blender -b --factory-startup --python-exit-code 1 -P checks/reimport.py
```

网页组件许可见 [Three.js](THREE-LICENSE.txt)、[React](REACT-LICENSE.txt)、[Ant Design](ANTD-LICENSE.txt)、[Ant Design Icons](ANTICONS-LICENSE.txt)。


## 多线扩容与模型配置（简述）

- **模型驱动可观测**：实时服 `/health` 含 `deepseekSource/deepseekReason/room/capacity/agentModels`；WS `state` 帧含 `deepseekReason` 与顶层 `ai`（`model/configured/auto/hourly/blocked`）；`life.npcs[]` 每居民带 `driverMode`（`model/rules/paused/manual/thinking/error/idle`）与 `driverReason`。玩家端「日程」「Agent 中心」「地图」显示模型/本地规则徽章与失败原因；`Delegate` 按原因显示具体提示。
- **配置密钥**：`python deploy/set_agent_key.py` 写入 `.local/agent/deepseek.key`，`docker compose -f deploy/compose.yml restart game`；并到管理后台「全天托管」→「模型与费用」开启自动调用。
- **多线（shard/room）**：`BAY_ROOMS=breeze:32,shard-2:32,shard-3:32`、`BAY_CAPACITY`、`BAY_QUEUE_LIMIT`、`BAY_SHARD_FALLBACK`；`--profile scale` 启 `game2/game3`；主线路 `/ws/town`，其他线 `/ws/town/<room>`；满员自动换线（最多 2 次）、全满排队（`POST /api/queue`、`GET /api/queue/{id}`）或只读观战（`POST /api/tickets` + `spectate:true`）。管理后台可按线筛选在线与容量、查看驱动分布。
- **关闭码**：4010 线路不符（凭证不销毁，前端按 `rejected.room` 重连）；4011 观战被拒；1013 满员（先发 `rejected:room_full`）。
- **同线互动约束**：好友/私信/举报入库跨线可见；附近、交易报价、组队、约见、住宅访问仅同线生效。
- 部署细节见 `deploy/README.md` 的「多线扩容与容量规划」与「DeepSeek 诊断字段」。
