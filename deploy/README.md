# V0.2 部署与迁移

## 单机分服

项目根目录包含预构建的 dist/game 和 dist/admin。需要 Docker Compose 及 Python 3.12。用 Windows 的 `BreezeStack.cmd` 或下列命令启动。镜像首次构建会安装 Python 依赖。

```powershell
python deploy/init.py
docker compose -f deploy/compose.yml up -d --build --wait
docker compose -f deploy/compose.yml ps
```

`deploy/init.py` 只在没有 `deploy/.env` 时生成两组随机数据库密码。保存该文件，勿提交或分发。PostgreSQL 使用命名卷 data，修改已有安装的 .env 不会同步更改数据库内的口令。执行 `docker compose -f deploy/compose.yml down` 可停止服务并保留数据。更新前请先备份数据库。项目包排除了机器上的 .env、数据库和测试账号。

| 服务 | 默认本机端口 | 对外入口示例 | 负责内容 |
|---|---:|---|---|
| play | 18080 | play.example.com | 游戏端 |
| admin | 18081 | admin.example.com | 管理端 |
| api | 18082 | api.example.com | 登录、存档、入场、管理 |
| game | 18083 | game.example.com | /ws/town 和 /health |
| assets | 18084 | assets.example.com | /assets/ 路径下的公开静态素材 |
| postgres | 15432 | 仅内网 | 账号、存档、会话、入场凭证、操作记录 |
| redis | 16379 | 仅内网 | 小镇在线快照，约每秒刷新，6 秒后过期 |

## 多主机部署

下列步骤为分机配置，尚未在你的公网服务器执行。每台机器放置同一版本的发行包，执行 `python deploy/init.py`，再按 [hosts.example](hosts.example) 修改本机的 deploy/.env。不要直接使用示例域名或密码。API、游戏网页与管理网页建议放在同一主域下的不同 HTTPS 子域，浏览器使用同站 Cookie。不同主域部署需另行处理浏览器的第三方 Cookie 限制。

1. **数据机** 将 DB_BIND 设为数据机私网地址，仅允许后端的私网连接。启动 `docker compose -f deploy/compose.yml up -d --wait postgres redis`。Redis 与 PostgreSQL 无需公网入口。
2. **业务机** 配置 DATABASE_URL 和 REDIS_URL，使用数据机的实际口令及私网地址。设置 BAY_ORIGINS 为游戏端及管理端的完整来源，逗号分隔，不带末尾斜线。生产 HTTPS 环境设置 BAY_SECURE_COOKIE=1。执行 `docker compose -f deploy/compose.yml up -d --build --no-deps api`。访问 /api/health 验证数据库表已初始化。
3. **实时服** 使用相同数据库、Redis、BAY_ROOM 和 BAY_ORIGINS，执行 `docker compose -f deploy/compose.yml up -d --build --no-deps game`。本版每个房间只运行一个游戏进程，Redis 共享在线快照，不负责分布式模拟。
4. **静态站点** 设置 BAY_API_URL、BAY_WS_URL、BAY_ASSET_URL 为三个公开服务的来源，保留 https 或 wss 协议，不含 /api、/ws 或 /assets。分别在对应主机执行 `docker compose -f deploy/compose.yml up -d --no-deps play`、`docker compose -f deploy/compose.yml up -d --no-deps admin`、`docker compose -f deploy/compose.yml up -d --no-deps assets`。静态资源也可以直接发布到 CDN 的 /assets/ 前缀下。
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

`npm run test:split` 需要已构建的 aragon-api:0.2.0、两套前端产物、本地 Docker、Python 依赖和 Chromium。测试使用随机命名的独立 Compose 项目，19080–19084 端口和临时数据库，结束时只清理该测试项目。验证真实的 PostgreSQL、Redis、跨来源 GLB、注册与角色切换、Python Agent、管理员登录、地图、停用及操作记录。不要在主 Compose 项目上运行带卷清理的命令。
