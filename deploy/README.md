# V0.9.1 部署与迁移

从 V0.2 至 V0.8 升级时保留原有 Compose 项目名 `aragon-v02`、数据库卷和 `.env`。先备份数据库，待在线玩家离开后重建镜像（两套前端在镜像内构建）并更新服务。API 启动时自动补齐 `bay_journals`、`bay_checkpoints`、`bay_rewards`、`bay_life_events`、`bay_relations`、`bay_letters`、`bay_reports`、`bay_wallets`、`bay_stock`、`bay_transactions` 和 `bay_homes` 表。保留角色原位置和手记，升级前的约见不补发印章。请先启动新版 API，再启动单个实时服务进程。实时服务依赖数据库事务完成存档和结算，Redis 继续只保存在线状态。

好友关系、屏蔽、最近 40 条私聊和举报在数据库保存。请限制数据库及其备份的访问权限，私信正文以明文入库。队伍、邀请和共同委托仅保留在当前世界进程。升级前先通知玩家结算并离开，确认 `/api/health` 的 online 为 0。API 和 world 使用相同的 `aragon-api:0.9.1`，游戏端、后台和服务端应一起更新。注册角色首次连入时会载入个人关系，当前仍要求每个世界仅运行一个实时进程。

## 常驻角色升级

V0.9.1 启动世界时，以幂等方式创建一个禁止登录的系统所有者和六名居民的角色与托管配置，保留既有的居民档案、关系和记忆。不要通过用户管理或手工 SQL 激活系统所有者。若要回到 V0.9.0，应停服并配套还原升级前的完整数据库备份和原版程序。旧程序不认识新增的系统角色策略，回滚会丢失备份以后的进度。

管理员在主分服「NPC 管理」确认 6 名居民已运行。「模型与费用」可开启会产生费用的自动调用，按实际单价配置，每日按北京时间零点重置。自动模型关闭、额度不足或请求失败时，角色保持本地自主生活。单机版禁用自动付费调度，手动单次委托沿用原有设置。健康接口的 online 仍表示占用连接名额的居民数量，不含常驻 NPC。

V0.9 API 启动时创建 `bay_agent_*` 系列表，保留旧角色的进度、钱包及手记。玩家默认未授权，第一次开启全天托管才占常驻名额。六名系统居民使用原来的稳定 ID。单镇只启动一个实时世界进程，API 与世界服务共用同一数据库。单机版也会自动建表。

分服更新前先在「全天托管」紧急停止托管并等待在线玩家退出，检查在线数为零后再备份。托管中的角色即使没有浏览器连接也会计入在线数。更新完确认服务版本和后台运行状态，再恢复原来的托管开关。回滚前关闭托管，按目标版本恢复配套数据、旧前端和服务镜像。使用旧版本期间不要单独还原钱包或账本。

自动模型默认关闭。开启前按实际合同填写每百万 Token 输入、输出价格和每日预算，费用单位为元。每个请求在数据库中预留金额，成功后用模型回执校正，失败或缺少用量时保留预留额。估算与服务商实际计费可能存在差异。建议同步在模型服务商处设置消费限制。规则模拟和手动单次 DeepSeek 委托独立于自动调用开关。

## 住宅数据升级

请先在资源服务器发布 `/assets/interior/harbor.glb` 并确认游戏域名可跨域读取，再开放新客户端。分服和单机版分别在 PostgreSQL、SQLite 中创建 `bay_homes`。旧角色首次进屋加载默认陈设，首次调整后按角色 ID 保存布局和版本号。备份和还原时请与角色、进度表一起处理。

访客邀请、当前室内人员和骑行状态随实时进程结束而失效。重新连接的室内角色会回到街区入口。升级后用测试角色收纳家具，退出再进入确认布局保留。

## 经济数据升级

没有钱包记录的老角色从 0 贝币、空背包开始，原有海风印章保持不变。经济数据按角色 ID 保存。报价只在实时服务内保留，升级和重启会使未确认报价失效。已接工作、库存与已确认订单保存在数据库中，数据库备份和恢复应覆盖这三张新增表及原有角色表，避免单独回滚某个钱包。

管理端「经济与订单」仅允许管理员访问。可用完整订单号查询，核对买卖双方的金额和物品变化。当前没有直接修改资产的后台接口。小镇日按 2880 秒划分，部署前请核对服务器时钟。生产环境需建立交易表保留、对账和争议处理流程。

## DeepSeek 服务端配置

在**实时服务所在的机器**上进入项目根目录，运行 `python deploy/set_agent_key.py` 并按提示输入新密钥。脚本关闭输入回显，以本机明文文件 `.local/agent/deepseek.key` 保存。该目录已被 Git 忽略，发行包和镜像不含密钥。Docker Compose 只把这个目录以只读形式挂载到 game 容器。生产环境请将读取权限限定在运行服务的账号，并优先采用平台的机密挂载。

- 修改密钥后重启本地 Python 服务或执行 `docker compose -f deploy/compose.yml restart game`。更换已公开的密钥时请在提供商控制台撤销旧密钥。
- 独立 Python 进程还支持环境变量 `DEEPSEEK_API_KEY`，优先于文件。自定义文件路径用 `BAY_AGENT_KEY_FILE`。设置 `BAY_AGENT_DISABLED=1` 可完全关闭模型调用。不要向游戏网页或后台网页配置密钥。
- 实时服务需能通过 HTTPS 到达 `api.deepseek.com`，使用 [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) 的 JSON 输出模式。管理页「已配置」只代表已读到配置，真实调用可用 `npm run test:agent-live` 验证本机 Python 环境。所有登录角色共用当前实时服的模型额度，开放注册前请核对预算。
- 在 Linux 以非特权用户启动容器时，请确保运行用户可以只读访问挂载文件。不要把密钥放在启动命令、Vite 配置或日志里。

## Docker 快速开始

源码即可启动，宿主机不需要 node/npm，也不需要先构建 `dist`：游戏端与管理端都在
`deploy/web.Dockerfile` 的 node 阶段里用 `npm run build` 现构建，nginx 镜像只装产物。
后端镜像是 `deploy/backend.Dockerfile`，单容器一键版是 `deploy/solo.Dockerfile`。

需要 Docker Compose **2.20 或更高**（仓库根 `compose.yml` 用的是 `include`）。构建上下文
由根目录 `.dockerignore` 白名单决定，只送进前端源码、`backend/`、`requirements.txt` 和后端
启动必读的三个 JSON；GLB 素材走只读挂载，不进镜像。

```powershell
python deploy/init.py
docker compose up -d --build --wait
docker compose ps
```

也可以在仓库根用不依赖 `include` 的老写法，两者读同一份服务定义：

```powershell
docker compose -f deploy/compose.yml up -d --build --wait
```

Compose 版本低于 2.20 时只能用后一种写法（`BreezeStack.cmd` 走的就是它）。

`python deploy/init.py` 会同时写出仓库根 `.env` 和 `deploy/.env`，两处口令一致，因此两个
入口插值结果相同；两个文件都已存在时它不改动任何内容。若只有 `deploy/.env`（旧安装），
它会用里面的口令补齐根 `.env`，不会给已有的 PostgreSQL 卷换口令。变量含义见
`.env.example`，`.env` 不要提交或分发。

前端地址仍由 nginx 的 envsubst 注入 `/config.js`，改 `BAY_API_URL` / `BAY_WS_URL` /
`BAY_ASSET_URL` 后重建 play 与 admin 容器即可，不必重新构建前端。

```powershell
docker compose up -d --no-deps --force-recreate play admin
```

这条命令只让 nginx 重新读取 `config.js` 里的地址。改了 `apps/` 下的前端源码则要加 `--build` 重新构建镜像，宿主机不再挂载 `dist`：

```powershell
docker compose up -d --build --no-deps play admin
```

### 单容器一键版（可选）

只需演示或内网试用时，可以只跑一个容器：SQLite 落命名卷 `bay`，在线快照在进程内，不启用
PostgreSQL 与 Redis。

```powershell
docker compose --profile solo up -d --build bay
```

入口是 <http://127.0.0.1:18085>，后台在同一端口的 `/admin`。`BAY_GUESTS=1` 开放匿名预览，
改成 `0` 就必须注册登录。它和分服版是不同世界，账号与存档互不相通，旧的
`~/.aragongta/bay.sqlite3` 也不会自动搬进卷里。不加 `--profile solo` 时这个服务不会被创建。

## 单源 HTTPS 网关（域名部署）

分服版默认只在回环端口上发布（play 18080 / admin 18081 / api 18082 / game 18083 /
assets 18084）。要让外网通过域名走一个 HTTPS 入口，在宿主机上加一层 nginx 单源网关：
把 `deploy/gateway.conf` 里的占位符替换后装进 nginx，并自动申请 Let's Encrypt 证书。

全部入口收成一个源 `https://<域名>`：

| 路径 | 上游 | 说明 |
|---|---|---|
| `/` | play 18080 | 游戏端 |
| `/admin/` | admin 18081 | 管理端，转发时去掉 `/admin` 前缀 |
| `/api/` | api 18082 | 业务 API |
| `/ws/` | game 18083 | 实时世界 WebSocket（需 Upgrade） |
| `/assets/` | assets 18084 | 静态素材 |

一条命令装好（需要域名已完成解析、已按上文起好七个容器、80/443 已放行）：

```bash
sudo bash deploy/gateway.sh
```

先只校验环境、不改任何文件：

```bash
bash deploy/gateway.sh --check-only
```

脚本会在证书缺失时用 ACME webroot 自动签发，之后重装完整配置并 reload nginx。

### 为什么用单源网关而不是直接暴露多个端口

前端从 `/config.js` 的 `window.BAY_CONFIG` 读三处地址，留空则回落到 `location.origin`。
把 `BAY_API_URL` / `BAY_WS_URL` / `BAY_ASSET_URL` 都设为 `https://<域名>` 后：

- 浏览器里只有 **一个来源**，不需要配置 CORS 或跨站 Cookie；后端 `allowed()` 校验
  `Origin` 等于同源 `https://<Host>`，天然满足。
- `apps/game-web/src/api.ts` 会把 `https:` 自动转成 `wss:`，WebSocket 直接复用同一域名。
- 不再需要同时映射五个对外端口，也绕开了部分浏览器对非标端口/混合内容的限制。

对应 `.env` 需要设成下面这样（`BAY_SECURE_COOKIE=1` 强制 Cookie 仅在 HTTPS 发送）：

```text
BAY_API_URL=https://<域名>
BAY_WS_URL=wss://<域名>
BAY_ASSET_URL=https://<域名>
BAY_ORIGINS=https://<域名>
BAY_SECURE_COOKIE=1
```

### 证书与续期

- 证书由 Let's Encrypt 签发，覆盖主域名与 www 子域；80 端口的
  `/.well-known/acme-challenge/` 留给 HTTP-01 校验与续期。
- `certbot renew` 由系统自带的 `certbot.timer` 调度，到期后自动续期并 reload nginx，
  无需手工介入。
- 网关配置在 `/etc/nginx/sites-available/<域名>`，来自 `deploy/gateway.conf` 的渲染结果；
  改完模板后重跑 `sudo bash deploy/gateway.sh` 即可更新。

## 单机分服

需要 Docker Compose（≥ 2.20 可直接用仓库根入口）与 Python 3.12（只用于 `init.py` 和迁移
命令；构建镜像本身不需要 node）。用 Windows 的 `BreezeStack.cmd` 或上节命令启动。

`deploy/init.py` 在缺少 `.env` 时生成两组随机数据库密码，并同时写到仓库根与 `deploy/`，两处口令一致。保存这两个文件，勿提交或分发；只有一边存在时它会用已有口令补齐另一边，不会替换数据库内的口令。PostgreSQL 使用命名卷 data，修改已有安装的 .env 不会同步更改数据库内的口令。执行 `docker compose -f deploy/compose.yml down` 可停止服务并保留数据。更新前请先备份数据库。项目包排除了机器上的 .env、数据库和测试账号。

| 服务 | 默认本机端口 | 对外入口示例 | 负责内容 |
|---|---:|---|---|
| play | 18080 | play.example.com | 游戏端 |
| admin | 18081 | admin.example.com | 管理端 |
| api | 18082 | api.example.com | 登录、存档、入场、管理 |
| game | 18083 | game.example.com | /ws/town 和 /health |
| assets | 18084 | assets.example.com | /assets/ 路径下的公开静态素材 |
| postgres | 15432 | 仅内网 | 账号、存档、会话、入场凭证、操作记录 |
| redis | 16379 | 仅内网 | 小镇在线快照，约每秒刷新，6 秒后过期 |
| bay | 18085 | 仅本机演示 | 单容器一键版：SQLite 落命名卷 bay、在线快照在进程内，需加 `--profile solo` 才会创建 |

## 多主机部署

下列步骤为分机配置，尚未在你的公网服务器执行。每台机器放置同一版本的发行包，执行 `python deploy/init.py`，再按 [hosts.example](hosts.example) 修改本机的 deploy/.env。不要直接使用示例域名或密码。API、游戏网页与管理网页建议放在同一主域下的不同 HTTPS 子域，浏览器使用同站 Cookie。不同主域部署需另行处理浏览器的第三方 Cookie 限制。

1. **数据机** 将 DB_BIND 设为数据机私网地址，仅允许后端的私网连接。启动 `docker compose -f deploy/compose.yml up -d --wait postgres redis`。Redis 与 PostgreSQL 无需公网入口。
2. **业务机** 配置 DATABASE_URL 和 REDIS_URL，使用数据机的实际口令及私网地址。设置 BAY_ORIGINS 为游戏端及管理端的完整来源，逗号分隔，不带末尾斜线。生产 HTTPS 环境设置 BAY_SECURE_COOKIE=1。执行 `docker compose -f deploy/compose.yml up -d --build --no-deps api`。访问 /api/health 验证数据库表已初始化。
3. **实时服** 使用相同数据库、Redis、BAY_ROOM 和 BAY_ORIGINS，执行 `docker compose -f deploy/compose.yml up -d --build --no-deps game`。本版每个房间只运行一个游戏进程，Redis 共享在线快照，不负责分布式模拟。
4. **静态站点** 设置 BAY_API_URL、BAY_WS_URL、BAY_ASSET_URL 为三个公开服务的来源，保留 https 或 wss 协议，不含 /api、/ws 或 /assets。分别在对应主机执行 `docker compose -f deploy/compose.yml up -d --build --no-deps play`、`docker compose -f deploy/compose.yml up -d --build --no-deps admin`、`docker compose -f deploy/compose.yml up -d --no-deps assets`。静态资源也可以直接发布到 CDN 的 /assets/ 前缀下。
5. **域名与入口** 在各主机的 HTTPS 入口将域名转发到表中对应本地端口。实时入口需转发 WebSocket Upgrade，保留 Origin。证书、DNS、网络规则和备份由部署环境提供。默认端口仅绑定回环地址。如反向代理在其他主机，需按私网拓扑调整 BAY_BIND。
6. **验证** 检查两站 /config.js 均使用对应公开地址，API 的 /api/health 返回 world_available=true。用两个不同用户和一个 Agent 联机并验证管理地图。账号权限提升命令在业务机运行。

前端读取各自的 config.js，可不重新编译切换服务地址。重新创建 play 和 admin 容器即可应用新的环境变量。使用第三方静态网站托管时，在站点根目录自行配置 `window.BAY_CONFIG={api:'https://api.example.com',ws:'wss://game.example.com',assets:'https://assets.example.com'}`。本地开发还支持 VITE_API_URL、VITE_WS_URL 和 VITE_ASSET_URL。运行时非空配置优先。

## 迁移旧版 SQLite

迁移工具只读取 v0.1 的 profiles 表，不复制 v0.2 的账号、会话或权限。源文件以只读模式挂载，先校验每个 Profile 和时间戳，再在目标事务中写入。已存在的 owner 跳过，不覆盖 PostgreSQL 中的内容。建议在旧服务停止写入后执行，源文件应为完整的 SQLite 快照。

```powershell
docker compose -f deploy/compose.yml run --rm --no-deps -v "${HOME}/.aragongta/bay.sqlite3:/legacy.sqlite3:ro" api python -m backend.manage migrate /legacy.sqlite3
```

迁移只保留原有匿名存档关联。浏览器仍持有旧 bay_owner 且访问同一主机名时，注册账号将获得该存档的副本。改为新的公网域名后浏览器不会自动转移本机 Cookie。请保留原存档及导出的 JSON。两个运行环境的账号不会自动互相复制。

## 验收命令

`npm run test:split` 会自己先执行 `docker compose build`，再 `up -d --wait --no-build` 复用同一批镜像，因此不需要预先构建 `aragon-api:0.9.1` 或前端产物；运行时只需要本地 Docker、Python 依赖（`.venv`）和 Chromium。`deploy/test.yml` 用了 `!override` 标签，这条测试需要 Compose ≥ 2.24（`include` 本身只要求 2.20）。测试使用随机命名的独立 Compose 项目，19080–19084 端口和临时数据库，结束时只清理该测试项目。验证真实的 PostgreSQL、Redis、跨来源 GLB、注册与角色切换、Python Agent、托管与手记、三阶段断网与实时服务强制重启、重复领奖、管理员登录、地图、好友私信、举报审核、工资、重启后背包恢复及订单重放、室内重启与家具恢复、停用及操作记录。不要在主 Compose 项目上运行带卷清理的命令。

## 静态资源压缩、内容指纹与缓存（首页加载可靠性）

首页加载失败与弱网放大器相关改动（见 `docs/plans/homepage-load-resilience/spec.md`）：

- **nginx 压缩**：`deploy/web.conf` 打开 `gzip on` + `gzip_static on`（优先预压缩 `.gz`，缺 `.gz` 时动态 gzip 兜底）+ `gzip_vary on`；`deploy/gateway.conf` 对未被上游压缩的 `/api/` JSON 兜底压缩。`gzip_types` 同时包含 `text/javascript` 与 `application/javascript`（nginx 1.28 的 `.js` 为 `text/javascript`）。不手写 `Vary`，由 `gzip_vary on` 统一产出。
- **预压缩产物**：`vite.config.mjs` 的 `precompress` 插件在构建期用 `zlib.gzipSync(level 9)` 为 ≥1 KB 的 `.js/.css/.html/.json/.svg/.wasm` 写出同目录 `.gz`；`web.Dockerfile` 的 `COPY --from=build` 自动带上，无需改 Dockerfile。
- **缓存头**：`/client/*`（含 `three`、`react` 等带 hash chunk）与 `/admin/client/*` 为 `public, max-age=31536000, immutable`；`/index.html`、`/` 为 `no-cache`；`/config.js` 为 `no-store`；`/client/` 缺失文件返回 404（不回退 HTML）。
- **GLB 内容指纹**：`scripts/fingerprint.py` 为 49 个 GLB 生成 `<name>.<sha256前8位>.glb` 副本并在 `assets/manifest.json` 写入 `hash`/`url`/`wardrobe_url`/`interior.harbor.url`。副本为生成物（`.gitignore` 忽略），**更新 GLB 资产后、`docker compose up` 之前必须执行**：

  ```powershell
  python scripts/fingerprint.py
  ```

  `deploy/init.py`（`python deploy/init.py`）与 `preview.py` 启动前也会幂等调用它；`--check` 只校验不写，供 CI 使用。因为 assets 容器只读挂载 `../assets`，带指纹文件必须在宿主机生成。`manifest.json` 的 `hash`/`url` 字段进入版本控制，清单与实际指纹一起提交。
- **素材站缓存**：`deploy/assets.conf` 对 `^/assets/.+\.[0-9a-f]{8}\.glb$` 返回 `public, max-age=31536000, immutable` + CORS `*`；`/assets/manifest.json` 为 `no-cache` + gzip；未指纹旧路径保留 `max-age=300` 兼容。
- **网关超时**：`deploy/gateway.conf` 显式写出 `client_body_timeout 60s`、`client_header_timeout 20s`、`send_timeout 300s`、各 location 的 `proxy_connect_timeout 5s` / `proxy_read_timeout` / `proxy_send_timeout`（`/`、`/admin/` 为 60s，`/api/` 为 **75s**，`/assets/` 为 600s，`/ws/` 为 1h），并把 `error_log /var/log/nginx/aragonworld.error.log info;` 提级，保证 408/`client timed out` 可查（遵循长期运维要求：超时不得依赖默认值）。`/api/` 取 75s 是因为登录 HTTP 客户端超时已放宽到 60s（线上实测登录 26.7 s、取票 7–9 s），网关必须比客户端更宽，否则客户端看到无解释的失败。上线后用 `sudo logrotate -d /etc/logrotate.d/nginx` 干跑确认轮转规则并观察日志首日体量。

## 认证与取票耗时观测（auth-latency-reconnect）

- **argon2id 参数**：`backend/store.py` 的 `make_hasher()` 从环境变量读取，默认取 OWASP 推荐下限：

  | 变量 | 默认 | 说明 |
  |---|---|---|
  | `BAY_ARGON2_TIME_COST` | `2` | 迭代次数；宿主机 CPU 富余可调高 |
  | `BAY_ARGON2_MEMORY_COST` | `19456` | 内存（KiB），19 MiB |
  | `BAY_ARGON2_PARALLELISM` | `1` | 并行度 |
  | `BAY_AUTH_LOG` | `INFO` | `bay.auth` 日志级别；`OFF` 关闭计时日志 |

  这些变量经 `deploy/compose.yml` 的 `x-common.environment` 透传给 api/game 容器；在 `deploy/.env` 设值后 `docker compose up -d --build --no-deps api game` 生效。登录成功后若旧哈希参数更弱，会按新参数自动重哈希（`check_needs_rehash`）。
- **Server-Timing**：`/api/auth/*` 与 `/api/tickets` 响应带 `Server-Timing: app;dur=…, session;dur=…`；`bay.auth` 日志输出 `auth.timing mode=login|register hash_ms=… db_ms=…` 与 `ticket.timing issue_ms=…`，可用 `docker compose logs api` 查看。
- **耗时探针**：`python checks/auth_probe.py --url https://<域名>`（默认 `BAY_PROBE_URL` 或 `http://127.0.0.1:8000`），每类请求跑 10 轮并输出 min/median/p95/max 与 Server-Timing 分段。停用账号项需要 `BAY_PROBE_ADMIN_USER`/`BAY_PROBE_ADMIN_PASSWORD`，否则跳过并标注。

### 上线后验证（curl）

```bash
# 0) 认证/取票分段耗时（Server-Timing；仅 /api/auth/* 与 /api/tickets 返回该头）
curl -s -D - -o /dev/null -X POST https://aragonworld.online/api/auth/login -H 'Content-Type: application/json' -d '{"username":"你的用户名","password":"你的密码"}'
curl -s -D - -o /dev/null -X POST https://aragonworld.online/api/tickets -H 'Content-Type: application/json' -d '{"kind":"player"}'
# 1) JS/CSS/清单压缩（应看到 content-encoding: gzip 与 vary: Accept-Encoding）
curl -sI -H 'Accept-Encoding: gzip' https://aragonworld.online/client/<game-index>.js | grep -iE 'content-encoding|vary'
curl -sI -H 'Accept-Encoding: gzip' https://aragonworld.online/admin/client/<admin-index>.js | grep -iE 'content-encoding|vary'
curl -sI -H 'Accept-Encoding: gzip' https://aragonworld.online/assets/manifest.json | grep -iE 'content-encoding|vary'
# 2) 长/短缓存
curl -sI https://aragonworld.online/client/<game-index>.js | grep -i cache-control
curl -sI https://aragonworld.online/assets/buildings/cafe.<hash>.glb | grep -iE 'cache-control|access-control-allow-origin'
# 3) 缺失 chunk 必须 404（不能回退 HTML）
curl -s -o /dev/null -w '%{http_code}\n' https://aragonworld.online/client/not-exist.js
# 4) 网关超时可查
tail -n 20 /var/log/nginx/aragonworld.error.log
```

### CDN 缓存规则建议

- 同源前置 CDN（不改 `base`，不引入跨域）：`/client/*`、`/admin/client/*`、`/assets/**/*.<8hex>.glb` 缓存 1 年并尊重源站 `immutable`；`/index.html`、`/assets/manifest.json`、`/config.js`、`/api/*`、`/ws/*` 不缓存或仅协商缓存。
- 若改为跨域 CDN，可后续新增 `VITE_PUBLIC_BASE` 并在 `config.js.template` 暴露（不在本次范围）；`BAY_ASSET_URL` 指向 CDN 已由 `endpoints.assets` 支持，无需改代码。


## 5. 多线扩容与容量规划

- 环境变量：`BAY_ROOMS=breeze:32,shard-2:32,shard-3:32`（api 与所有 game 进程必须一致）、`BAY_CAPACITY`（单线容量，默认 32）、`BAY_QUEUE_LIMIT`（全满时排队上限，默认 64）、`BAY_SHARD_FALLBACK`（满员时客户端是否自动换线，默认 1）。
- 容量唯一解析：`BAY_ROOMS` 中该线容量 > `BAY_CAPACITY` > 32（`common.room_capacity`）。api 名册、`/api/rooms` 与 game `World` 共用同一函数。
- 启动第二/第三条线：`docker compose -f deploy/compose.yml --profile scale up -d game2 game3`（端口 18093 / 18103），然后 `sudo bash deploy/gateway.sh` 重渲染网关（`SHARD_PORTS` 默认 `shard-2:18093,shard-3:18103`，房间名白名单 `^[a-z0-9-]{1,32}$`）。改完按「nginx -t → systemctl reload nginx → curl」三步验证；每个 location 显式 `proxy_read_timeout 1h`、`proxy_send_timeout 1h`、`proxy_connect_timeout 5s`、`proxy_buffering off`，不重复 server 级指令。
- 线路路由：主线路走 `/ws/town`，其他线路走 `/ws/town/<room>`；凭证绑定线路，错线不消费（关闭码 4010）；满员先发 `rejected:room_full` 再以 1013 关闭；观战为只读连接（4011 表示观战被拒），不占容量。
- 系统居民固定只由主线路调度；其他线路的 `life.npcs` 展示为「主线路居民」（`driverMode:"paused"`），不能对话。托管角色按线路归属（`bay_agent_rooms` 15 秒租约，同一角色同一时刻只被一个进程持有）。
- **同线互动约束**：好友关系/私信/举报入库、跨线可见；「附近」、交易报价、组队邀请、约见、住宅访问仅同线生效。
- 容量规划（inferred，未压测）：单进程成本主要是 `World.tick()`（15 Hz，O(N)）与 `publish()` 每帧序列化；默认 32 人/线为保守值，上 48 前必须压测。3 条线 × 32 = 96 并发，继续扩容只需横向复制 gameN 容器并在 `BAY_ROOMS` 与网关登记。
- 模型全局小时/日费用闸由共享 DB 的 `agency_store.reserve()` 保证（不依赖 Redis），与线数无关。
- 回滚：停掉多出的 game 容器（`docker compose -f deploy/compose.yml stop game2 game3`），清空 `BAY_ROOMS` 并重渲染网关即回到单线；`bay_admissions.room/spectate` 与 `bay_agent_rooms` 保留无副作用。

## 6. DeepSeek 诊断字段

- 实时服 `GET /health` 返回 `room/capacity/shards/deepseek/deepseekSource/deepseekReason/agentModels/version`；`deepseekReason` 精确枚举（例如「未找到密钥文件 /run/bay/deepseek.key」），便于排查挂载/权限/空文件/格式无效。
- WS `state` 帧的 `deepseekReason` 与 `ai.blocked` 只含公开短句（不暴露文件路径）；`life.npcs[].driverMode/driverReason` 给出每个居民实际驱动模式与降级原因。
- `python deploy/set_agent_key.py --print-status` 只校验文件是否存在/可读，不打印密钥内容。
- 仅配置密钥不会自动产生付费调用：`agency_store.Options.models` 默认 `False`，需在管理后台「全天托管」→「模型与费用」填写单价/日预算并开启「自动调用」。
