# 海风镇 · AragonGTA V0.2

[开发计划与完成进度](开发计划.md) · [分服部署与迁移](deploy/README.md)

React 19、TypeScript、Three.js、Ant Design、Python FastAPI、PostgreSQL 和 Redis。玩家和 Python Agent 使用同一套 WebSocket 协议。两个网页独立构建，业务服务和实时服务独立运行。

![玩家与 Agent](renders/live.jpg)

## 运行

| 模式 | 启动 | 游戏 | 管理后台 | 存档 |
|---|---|---|---|---|
| 分服版 | 双击 BreezeStack.cmd | [18080](http://127.0.0.1:18080/) | [18081](http://127.0.0.1:18081/) | PostgreSQL |
| 本地一键版 | 双击 BreezeBay.cmd | [8000](http://127.0.0.1:8000/) | [8000/admin](http://127.0.0.1:8000/admin/) | SQLite |

分服版需要运行 Docker Desktop 和 Python 3.12，首次启动构建后端镜像。单机版只需 Python 3.12 和 WebGL 2 浏览器，启动器会先检查 Python 依赖。若本机 8000 被占用，双击本地启动器会选择另一个空闲端口，游戏与后台需使用同一端口。

两个模式是不同世界，账号、存档和在线列表各自独立。建议后续开发和联机测试以分服版为准。已打包 dist 与 assets，单纯体验游戏无需 Node.js。

1. 在游戏网页右上角打开「登录 / 注册」，选择「新居民？创建账号」。用户名支持 3–32 位字母、数字和下划线，密码 8–128 个字符。分服版允许未登录浏览，保存及入场需登录。
2. 「角色」可换装、修改昵称、保存和导出 JSON。点击右上角用户名可按当前造型创建角色、切换角色或退出账号。每个账号最多八个角色。
3. 点击「街区」→「进入小镇」→「保存并进入」。使用 WASD 或方向键移动，按住 Shift 奔跑，停下按空格挥手。左键旋转、右键平移、滚轮缩放。手机尺寸显示触控方向键。切到工坊或素材库会离开房间。
4. 角色正常断开时保存位置。下一次进入会校验位置后恢复。六个展示 NPC 不计入在线人数。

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

在分服游戏端注册账号，给 Agent 创建一个名字唯一的角色。先离开要托管的角色，再启动 Agent。可在网页端同时控制同一账号下的另一个角色。Python 示例按固定路径散步和挥手，决策逻辑在 [agent.py](examples/agent.py)，登录与申请入场的实现见 [client.py](examples/client.py)。

```powershell
python -m pip install websockets==15.0.1
python examples/agent.py --api http://127.0.0.1:18082 --url ws://127.0.0.1:18083/ws/town --account your_username --character 小橘
```

终端会提示输入密码。若没有指定角色名，使用这次登录会话的初始角色。仅本地一键版保留匿名预览兼容入口，可用 `python examples/agent.py --name 小橘`。

### 协议 v2

[业务接口文档](http://127.0.0.1:18082/docs) · [共享类型](packages/protocol/index.ts) · [服务端校验](backend/models.py)

| 请求 | 用途 |
|---|---|
| GET /api/health、/api/world | 状态、地图、资源清单、造型预设 |
| POST /api/auth/register、/api/auth/login | 提交 username 和 password，保留响应的会话 Cookie |
| GET /api/auth/me、POST /api/auth/logout | 当前用户和角色列表、结束会话 |
| GET /api/profile、PUT /api/profile | 读取或保存当前角色的 name、id（外观预设名）和 style |
| POST /api/characters、POST /api/characters/{character_id}/select | 创建角色并切换、选择已有角色 |
| POST /api/tickets | 传入 kind 和可选 character_id，签发有效 30 秒的单次入场凭证 |
| WS /ws/town | 连接实时服务，提交入场凭证并接收世界快照 |
| GET /api/admin/overview、PUT /api/admin/accounts/{id} | 查看后台汇总、设置 disabled，仅管理员可用 |

- 首帧在 10 秒内发送 `{"v":2,"type":"join","ticket":"…"}`。玩家和 Agent 分别申请 kind 为 player 或 agent 的凭证。实时服务从数据库恢复角色身份，单角色同一时间只允许一个控制者。
- 收到 welcome 后用 uid 识别自己。state 包含 residents 数组，每项有 uid、character_id、kind、name、id、style、x、y、z、yaw 和 action。实时 yaw 用弧度。模拟目标约 15 Hz，管理端每 2.5 秒刷新。
- 发送 `{"type":"input","x":1,"z":0,"run":false,"wave":false}` 向东走。x 和 z 范围为 -1 至 1，持续移动建议每 150 毫秒发送一次。约 450 毫秒无输入自动停止。发送 `{"type":"input","wave":true}` 停下挥手。
- 主动离线后重新申请凭证入场。关闭码 1008 表示入场被拒绝或协议错误，1013 表示房间满，4001 表示会话失效。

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

本版为单房间内测架构，实时服一个进程负责整个世界，Redis 提供在线状态。32 人为配置上限，未做容量承诺。未接入公网 DNS、TLS、异地容灾、跨区迁移和自动重连。尚未完成公网压力测试。

## 验证

- `npm run typecheck` 检查两个前端及共享类型。激活虚拟环境后运行 `npm run test:api` 检查账号、权限、迁移与模拟。
- `npm run test:production` 启动临时本机服务，验证独立浏览器存档、动画、换装、素材库、移动、挥手及退出。
- 先启动一次分服版，然后运行 `npm run test:split`。测试会创建独立的七容器环境和临时数据库，覆盖注册、第二个角色、Python Agent、管理端、Redis 在线列表、账号停用及审计。
- 浏览器测试使用 playwright-core 与本地 Chromium 或 Edge，可用 CHROME 环境变量指定路径。原始渲染样本见 [性能数据](checks/performance-build.json)。

## Blender 素材

- **Blender 编辑**　使用 Blender 4.5.17 LTS 打开 [完整街区](blender/breeze_bay.blend)。独立库包括 [角色](blender/characters.blend)、[建筑](blender/buildings.blend)、[街道](blender/roads.blend)、[街具](blender/props.blend)。默认实体视图使用顶点色，若手动切换了工作区，可在实体着色选项中选择「颜色 → 属性」，或切换到材质预览。
- **浏览图片**　[全景](renders/town.png) · [角色](renders/characters.png) · [建筑](renders/buildings.png) · [道路](renders/roads.png) · [街具](renders/props.png)。六张 PNG 均来自实际 Three.js 场景。

街区约 60 × 50 米，30 个地块共 270 个实例。

| 数据 | 用法 |
|---|---|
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
