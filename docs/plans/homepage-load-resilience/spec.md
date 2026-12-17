# 海风镇首页加载可靠性与静态资源传输优化 · 设计文档

- **版本**：**v2**（2026-12-17 评审修订；v1 为初稿）
- **状态**：已评审（有条件通过，见文末「评审结论」）
- **日期**：2026-12-17
- **范围**：`deploy/`（nginx 传输层）、`vite.config.mjs`、`apps/admin-web/`、`apps/game-web/`、`assets/` 清单与指纹构建、`scripts/`、`checks/`、`packages/protocol/`
- **不在范围**：后端业务 API 语义、WebSocket 协议字段（`/ws/town` 帧格式不变）、数据库表结构（本需求不需要迁移）

---

## 评审记录

评审依据：逐节对照源码、部署配置与实测资产数据（`apps/game-web/src/{main,engine,residents,api}.ts(x)`、`apps/admin-web/src/main.tsx` 597 行、`vite.config.mjs`、`deploy/{web,assets,gateway}.conf`、`assets/manifest.json` 47 资产 + 49 GLB、`checks/reimport.py`、`checks/split.mjs`、`.claude-index/index.md`、`CLAUDE.md`）。P0/P1 已全部在正文修订，P2 记录在案（不阻塞批准）。

| 编号 | 级别 | 位置 | 问题 | 处理 |
|---|---|---|---|---|
| P0-1 | **P0** | 4.5.1 / 4.5.2 / §10 | 超时语义自相矛盾：实现写 `AbortSignal.timeout(20000)` 是**总时长**超时，风险表却宣称「按无进度而非总时长计算，有进度就继续等」。实测出口 6–15 KB/s 时 harbor 2.97 MB 需 200–500 s、Wardrobe 1.95 MB 需 133–333 s、cafe 0.8 MB 需 53–133 s，20 s 总超时会把正常下载误杀，慢网下修复方案必然失败 | 改为**空闲超时**（流式读取，20 s 无新字节才 abort，另设 900 s 总上限）；看门狗同步按字节/完成进度刷新 |
| P0-2 | **P0** | 8.4 / §3 | 验收不可达且自相矛盾：8.4 要求 5 次都在 30 s 内 `ready`，但就绪前需 42 个街区 GLB 8.56 MiB + 5 个路块 0.14 MiB + Wardrobe 1.95 MiB ≈ 10.65 MiB，按实测 6–15 KB/s 需 12–30 分钟。不先解决出口带宽/CDN，30 s 硬指标不可能达成 | 8.4 改为 5/5 成功且无错误跳转为硬标准、记录实测耗时，30 s 仅作优化目标；把「出口带宽/CDN 前置」列为上线前置条件；可见 42 个资产先装载即 `mountWorld()` |
| P1-1 | P1 | 4.5.3 | 把 `room(view)` 改 `async` 与现有同步调用冲突（`api.ts:190,251` 同步使用返回值），文件清单也漏了 `api.ts`；Harbor 延迟后进入住宅可能读到空家具 | 保持 `room()` 同步：内部保存 `pendingView`，室内未就绪返回 `false`，`ensureInterior()` 完成后重放并调用 `home()`；`api.ts` 无需改 |
| P1-2 | P1 | 4.5.3 / §5 | `engine.ts` 已 757 行，逼近 `CLAUDE.md` 800 行硬上限；新增 `loadStage/mountWorld/mountAvatar/ensureInterior` 未说明如何不超限 | 明确资产加载抽到 `assets.ts`/`load.ts`，engine 目标 ≤760 行并给出拆分点；验收加行数检查 |
| P1-3 | P1 | 4.4 / §5 | `checks/reimport.py` 用 `glob('*/*.glb')` 断言 49（第 15、30 行），指纹副本会让它变成 98 并断言失败 | 修改 `reimport.py` 排除 `*.<8hex>.glb`，补入文件变更表 |
| P1-4 | P1 | 4.3 | `Presence` 自相矛盾：一处说留在 `main.tsx` 导出复用，一处说改成独立文件懒加载；tab 3 与 tab 0/1 都在用 | 明确 `Presence` 静态 import（tabs 0/1/3 复用），不单独懒加载；`Residents` 类型放 `Presence.tsx` 避免循环依赖；懒加载页签为 2/4/5/6/7/8/9 共 7 个，同步修 8.2/A8 |
| P1-5 | P1 | 4.3 | 事实错误：`apps/admin-web/src/main.tsx` 实为 **597 行**（不是约 820 行），不是为压 800 行阈值而拆；`lazyWithRetry` 代码片段是无效 TypeScript（`<T extends keyof JSX.IntrinsicElements>`） | 更正行数与拆包动机（减少首屏 JS）；替换为正确签名 |
| P1-6 | P1 | 4.1.1 / 4.1.2 | `gzip_types` 漏 `text/javascript`（nginx 1.28 的 `.js` MIME 可能是 `text/javascript`）；`gzip_vary on` 与手写 `add_header Vary` 重复 | 两个 JS 类型都列入；统一由 `gzip_vary on` 产出 `Vary`，删除手写重复项 |
| P1-7 | P1 | 4.1.3 | 网关超时理由不一致：`client_body_timeout 60s` 与默认相同，注释却说「不能在默认 60s 被掐断」；`/assets/` 300 s < 最坏单文件（harbor 2.97 MB@6 KB/s≈500 s）；未区分 `proxy_read_timeout` 与 `send_timeout` 语义 | 60 s 显式写出并说明请求体都很小（≤4 MB，多为 JSON）；`/assets/` 的读写超时提到 600 s 并分语义解释；补 `proxy_connect_timeout 5s`；`/ws/` 保持 1h |
| P1-8 | P1 | 3 / 4.1 / 9 | 需求「three.js 等第三方依赖利用长期缓存与 CDN 分发」只停留在 README 建议，没有落到方案 | 明确同源前置 CDN 方案（不改 `base`，`/client/*` immutable + `three` 带 hash 永久缓存）与 CDN 缓存规则、上线验证；跨域 CDN 的 `VITE_PUBLIC_BASE` 列为可选项 |
| P1-9 | P1 | 4.5.2 / 6.2 | 断点语义与 G5 不一致：说「已成功的 API 响应保留」，实现却 boot 失败重跑整个 `Promise.all`；`request` 加 `timeout` 也未说明剥离选项与合并外部 `signal` | boot 按字段缓存 world/profile/me，`resume` 只补失败项；`api.ts` 传 10 s 超时；`request` 明确解构 `timeout`、合并 `AbortSignal` |
| P1-10 | P1 | 5 / 8.1 A3 | `checks/admin-chunks.mjs` 声称「读取 dist 产物断言页签 chunk 延迟加载（网络请求时序）」，静态扫描做不到 | 静态体积/产物断言放 `admin-chunks.mjs`；网络时序断言放 Playwright（`split.mjs` 或新增 `admin-lazy.mjs`） |
| P1-11 | P1 | 4.4 / 8.1 A2 | 若 `validate.mjs` 强制校验指纹副本，未跑 fingerprint 的本地 `npm test` 会直接失败，与现有回归冲突 | `validate.mjs` 只对存在的 `url` 校验；严格完备性由 `checks/fingerprint.mjs` 与 `--check` 承担，CI/发布先跑 fingerprint |
| P1-12 | P1 | 4.5.3 / 5 | 未写清 `AssetLoader` 缓存与 `engine.files` 的共享关系、`dispose` 后迟到 Harbor、library 访问尚未加载的路块 | 明确 `loadStage` 把结果并入同一个 `files` 对象、按 id 去重；`disposed` 后丢弃迟到结果并释放；`pick()` 对未加载 id 做防护（先等待或提示） |
| P2-1 | P2 | 4.3 | `.claude-index/index.md` 的页签顺序过期（把 NPC 写在第 5 位），以源码 10 个页签索引为准 | 已按源码核对，表中索引正确，无需改代码 |
| P2-2 | P2 | 4.3 | `lazyWithRetry` 重试 `import()` 时浏览器可能复用失败的模块记录，单靠延迟重试不保证生效 | 重试 URL 追加 `?retry=${n}`（Vite 支持），并在实现时验证 |
| P2-3 | P2 | 4.7 | 示例「17/49，3 个 GLB 失败」与「files 已有 44 个」数字不一致 | 示例改为「44/49，3 个失败」 |
| P2-4 | P2 | §10 | 「React StrictMode 双挂载」与本项目不符（当前 `createRoot(...).render(<App/>)` 未包 StrictMode） | 保留 `dispose()` 清理即可，删除错误前提 |
| P2-5 | P2 | 9 | `error_log` 提级 `info` 后未给出可执行的轮转检查命令 | 在 9 节补 `logrotate -d` 与磁盘检查项 |
| P2-6 | P2 | 4.5.2 / 6.3 | `canResume` 写「除 aborted 外均为 true」，但 `kind` 联合类型里没有 aborted | 删除该括注，`canResume` 恒为 true |
| P2-7 | P2 | 4.5.1 | `AbortSignal.timeout` / `AbortSignal.any` 在旧浏览器缺失，未写最低浏览器基线 | 明确实现用手动 `AbortController + setTimeout`（不依赖新 API），或声明 Chrome/Safari 最低版本 |

---

## 1. 背景与根因

从 `https://aragonworld.online/` 打开游戏端，2026-12-17 00:30–00:50 连续 5 次访问（含点击「重试」）全部无法进入海风镇：

1. 页面停在「正在装载海风镇 17/49 ~ 43/49」60–130 秒，全程没有任何超时提示或更细的进度反馈；
2. 随后统一跳到「加载失败，确认 Python 服务已启动。Failed to fetch」；
3. 「重试」按钮执行 `location.reload()`，整页重来，之前已经下完的 GLB 全部丢弃；
4. CDP 记录到最后一刻成片 `Network.loadingFailed`，`errorText = net::ERR_HTTP2_PROTOCOL_ERROR`。

经核对源码与部署配置，确认下面是**叠加根因**而非单一 bug：

| # | 根因 | 证据（源码/线上） |
|---|---|---|
| R1 | 传输未压缩。`deploy/web.conf` 没有任何 `gzip`/`gzip_static` 指令，只有 nginx 默认的 `text/html` gzip；`/client/*.js` 与 `/admin/client/*.js` 均无 `Content-Encoding` | 线上响应头；`deploy/web.conf` 仅 11 行 |
| R2 | 静态资源传输量过大。游戏端 `three-DvXZE8aK.js` 610 520 B（39.1 s），管理端 `index-ByuXVdOx.js` 787 067 B（66.9–77.2 s）；GLB 49 个共 13.35 MB | `vite.config.mjs` 只拆了 `three` 与 `react-dom`，`apps/admin-web/src/main.tsx` 静态 import `Agents`/`Npcs`/`EconomyPanel` 且 `antd` 整体进入入口 chunk |
| R3 | 首页首屏等待全部 49 个 GLB（含仅进住宅才需要的 `assets/interior/harbor.glb` 2.90 MB 和换装用 `Wardrobe.glb` 2.00 MB），且全部一次性 `Promise.all`，没有任何分阶段与超时 | `apps/game-web/src/engine.ts:668-692` `init()` |
| R4 | 加载失败无超时、无进度阶段、无错误分类；任何异常统一拼成「确认 Python 服务已启动。`e.message`」 | `apps/game-web/src/main.tsx:78-80`；`packages/protocol/index.ts:371` 的 `request()` 直接抛 fetch 的 `TypeError: Failed to fetch` |
| R5 | 「重试」= `location.reload()`，无断点恢复；HTTP/2 协议错误和弱网重传能力为零 | `apps/game-web/src/main.tsx:160` |
| R6 | 缓存策略不完整。`deploy/web.conf` 只对 `/client/` 用 `expires 30d`（非 `immutable`），`index.html` 未显式 `no-cache`；`deploy/assets.conf` 对 GLB 仅 `max-age=300` 且无内容指纹；`deploy/gateway.conf` 未显式设置任何超时、`error_log` 为默认级别，超时类故障（408/client timed out）在日志中不可查 | `deploy/web.conf:9`、`deploy/assets.conf:6`、`deploy/gateway.conf:39-110` |

`ERR_HTTP2_PROTOCOL_ERROR` 的来源判断：单条 HTTP/2 连接上长时间慢速响应（600 KB JS 在 15 KB/s 出口要 40 s，GLB 串行占满同一条连接），任一响应被网关/上游超时或进程关闭就会在浏览器侧表现为 `ERR_HTTP2_PROTOCOL_ERROR`，并连带失败其余在途流。因此必须同时做**减小传输量、缩短单连接占用、给足并显式化超时、可重试可续传**，只改错误文案无法解决。

---

## 2. 目标与非目标

**目标**

- G1 游戏端与管理端所有 JS/CSS/JSON/HTML 响应带 `Content-Encoding: gzip`（优先预压缩 `.gz`，无 `.gz` 时动态 gzip 兜底），并带 `Vary: Accept-Encoding`。
- G2 管理端按页签懒加载拆分，构建产物中不再存在 787 KB 级别的单文件包。
- G3 所有 GLB 使用内容指纹 URL（`name.<sha256前8位>.glb`），用于长缓存（一年 `immutable`）；`manifest.json` 短缓存/协商缓存，变更即失效。
- G4 游戏端首页加载改为分阶段、可观测进度（阶段名 + 已完成/总数 + 字节 + 耗时）、有单文件超时与整体停滞看门狗；错误文案按网络错误/HTTP 状态/超时分类，不再误报「Python 服务未启动」。
- G5 「重试」从断点继续：不刷新页面，已成功的 API 响应与已下载的 GLB 保留，只重试失败/缺失的部分。
- G6 部署侧超时配置显式化且可查（网关 `client_*`/`proxy_*`/`send_timeout` 全部写明，`error_log` 提级 `info`）。

**非目标**

- 不改后端业务接口与 WS 协议；不做资产格式二次压缩（如 Draco/meshopt）——列为后续优化；
- 不引入新的第三方运行依赖（gzip 用 Node 内置 `zlib` 与 nginx 内置模块）；
- 不把 brotli 模块编译进 nginx 作为本需求的强制项（`nginx:1.28-alpine` 默认不含 brotli；保留 `.br` 扩展位，见 4.1）。

---

## 3. 总体方案

```
构建期                     部署期                         运行期（浏览器）
──────                     ──────                         ────────────────
vite build                 deploy/init.py 调 fingerprint    game-web 加载会话
 ├ 按页签懒加载 chunk       ├ 生成 49 个带 hash 的 GLB 副本    ├ 阶段状态机 + 超时 + 看门狗
 ├ manualChunks 拆分       ├ 写 manifest v2 (url/hash)     ├ 逐文件 fetch（超时/重试）
 └ precompress 写 *.gz     └ 缓存头/压缩/超时写入 nginx 配置   ├ 断点续传（失败文件重试）
                                                        │  └ 准确错误分类 + 重试按钮
                                                        └ admin-web 按页签 lazy + Suspense
```

**请求路径（线上单源网关）**

```
浏览器 → [CDN/宿主机 nginx gateway.conf] → play/admin/assets 容器内 nginx（web.conf/assets.conf）
        ↑ Accept-Encoding: gzip, br          ↑ gzip_static on / gzip on / immutable 缓存头
```

**关键决策**

1. **不修改 GLB 源文件名，生成带哈希的副本**：`assets/manifest.json` 的 `file` 字段保持 `assets/buildings/cafe.glb`（Blender 管线、`checks/validate.mjs`、`scripts/town.py`、重新回导脚本全部兼容），新增 `hash` 与 `url` 字段供前端请求使用。生成物（`assets/**/*.<8hex>.glb`）加入 `.gitignore`，由脚本幂等生成并在启动/部署前自动执行。
2. **预压缩在 Vite 构建阶段完成**（`closeBundle` 钩子用 `zlib.gzipSync(level 9)` 生成同目录 `.gz`），镜像里直接带上，nginx 用 `gzip_static on` 零 CPU 直接出 `.gz`，未预压缩或动态内容用 `gzip on` 兜底。
3. **管理端按页签 `React.lazy` + `Suspense`**，每个页签拆成独立 chunk，加载失败时由 `lazyWithRetry` 重试一次并在页签级别给局部重试按钮（不整页刷新）。
4. **首页加载抽成独立会话对象 `LoadSession`**（不放在 React state 里，避免重渲染丢失），`engine.init()` 拆为可重入的分阶段函数：已成功的 GLB 保存在内存 map 中，重试只补缺失项。
5. **`harbor.glb` 延迟到首帧渲染后后台加载，进住宅前等待其完成**；`Wardrobe.glb` 在角色与换装阶段加载，`bay.state.ready` 在街区可交互时置真（此时 `loaded = 48`，室内补完后为 `49`）。

---

## 4. 技术设计

### 4.1 nginx 传输层与超时

#### 4.1.1 `deploy/web.conf`（play 与 admin 共用）

替换为（关键差异以注释说明）：

```nginx
# 传输压缩：优先预压缩的 *.gz（Vite 构建期生成），没有 .gz 时动态 gzip 兜底。
# 不压缩 .glb（已是二进制），不压缩小于 1 KB 的响应以免虚增头部。
gzip on;
gzip_vary on;
gzip_proxied any;
gzip_comp_level 6;
gzip_min_length 1024;
gzip_static on;
gzip_types text/plain text/css text/javascript application/javascript
           application/json image/svg+xml application/wasm;

server {
  listen 80;
  root /usr/share/nginx/html;

  location = /config.js {
    alias /etc/nginx/conf.d/config.js;
    default_type application/javascript;
    add_header Cache-Control "no-store";
  }

  # Vite 产物文件名带内容 hash：缓存一年且声明 immutable。
  # 显式 try_files，避免不存在的旧 chunk 回退成 index.html 触发 MIME 错误。
  location /client/ {
    try_files $uri =404;
    add_header Cache-Control "public, max-age=31536000, immutable";
  }

  # index.html 必须协商缓存，才能在新版本发布后取到新的 chunk 入口。
  location = /index.html {
    add_header Cache-Control "no-cache";
  }

  location / {
    try_files $uri $uri/ /index.html;
    add_header Cache-Control "no-cache";
  }
}
```

> 修订（v2）：`gzip_types` 同时列出 `text/javascript` 与 `application/javascript` —— nginx 1.28 的 mime.types 把 `.js` 映射为 `text/javascript`，只写 application/javascript 时 `.js` 不会命中 `gzip_types`（动态 gzip 兜底失效，只剩 `gzip_static` 生效，若镜像缺 `.gz` 就直接裸传）。`Vary: Accept-Encoding` 统一由 `gzip_vary on` 产出（gzip_static/gzip 命中时都会设置），不再手写 `add_header Vary`，避免重复头。
>
> 说明：`try_files $uri $uri/ /index.html;` 替代原来的 `=404` 仅用于 `/`；`/client/` 缺失 chunk 必须 404 而不是返回 HTML，否则浏览器解析报 `Unexpected token '<'`，且会掩盖真实网络错误。`gzip_static` 在 `.gz` 不存在时自动回退原文件，是安全的。若未来换成带 brotli 模块的 nginx 镜像，只需生成 `.br` 并加 `brotli_static on; brotli_types ...;`，本设计不需要改应用代码。

#### 4.1.2 `deploy/assets.conf`

```nginx
server {
  listen 80;
  root /usr/share/nginx/html;

  # 清单每次协商，保证新指纹立即生效（响应体很小，压缩传输）。
  # gzip_vary on 由 gzip 模块统一产出 Vary: Accept-Encoding，不再手写。
  location = /assets/manifest.json {
    add_header Access-Control-Allow-Origin "*";
    add_header Cache-Control "no-cache";
    gzip on;
    gzip_vary on;
    gzip_types application/json;
    try_files $uri =404;
  }

  # 带内容指纹的 GLB：永久缓存。
  location ~* ^/assets/.+\.[0-9a-f]{8}\.glb$ {
    add_header Access-Control-Allow-Origin "*";
    add_header Cache-Control "public, max-age=31536000, immutable";
    try_files $uri =404;
  }

  # 不带指纹的旧路径（源文件、未改名的 GLB）保留兼容，短缓存。
  location /assets/ {
    add_header Access-Control-Allow-Origin "*";
    add_header Cache-Control "public, max-age=300";
    gzip on;
    gzip_vary on;
    gzip_types application/json;
    try_files $uri =404;
  }
}
```

#### 4.1.3 `deploy/gateway.conf`（宿主机 HTTPS 网关）

按项目既有运维要求，**所有超时显式写出并注释理由，超时类失败必须可查**：

- 在 `443` 主 server 块顶部加：

```nginx
    # 显式写出超时，不依赖 nginx 默认值。本域请求体都是小 JSON（≤4 MB，多为几百字节），
    # 60 s 足以覆盖慢上行；关键是「写出来」以便审阅，而不是靠默认值碰运气。
    client_body_timeout 60s;
    client_header_timeout 20s;
    # send_timeout 约束「两次写往客户端的成功写操作之间」的最长等待，不是总时长；
    # 它必须大于 /assets/ 单文件在最慢出口上的分块间隔，故取 300s。
    send_timeout 300s;

    # 408 / client timed out 在默认 error 级别会被吞掉，本 vhost 单独提级到 info。
    error_log /var/log/nginx/aragonworld.error.log info;

    # 上游未压缩的内容（如 /api/ JSON）在网关兜底压缩；已带 Content-Encoding 的不重复压缩。
    gzip on;
    gzip_vary on;
    gzip_proxied any;
    gzip_min_length 1024;
    gzip_types application/json text/javascript application/javascript text/css text/plain image/svg+xml;
```

- 各 `location` 明确设置（均在 `proxy_protocol` 头之后）：

| location | 追加指令 | 理由 |
|---|---|---|
| `/`（play） | `proxy_connect_timeout 5s; proxy_read_timeout 60s; proxy_send_timeout 60s;` | 静态文件本地回环；`proxy_read_timeout` 是「两次读上游之间的空闲上限」，不是总时长，大文件持续有字节流动就不会触发。60 s 远大于上游本机 nginx 的响应间隔 |
| `/admin/` | 同上 | 同上 |
| `/api/` | `proxy_connect_timeout 5s; proxy_read_timeout 60s; proxy_send_timeout 60s;` | API 响应都很小；超时必须大于前端 `request` 的默认 15 s 超时（本次新增 `timeout` 参数，boot 用 10 s） |
| `/ws/` | 保持 `proxy_read_timeout 1h; proxy_send_timeout 1h;`，补 `proxy_connect_timeout 5s;` | 长连接，已有显式值；补连接超时避免上游宕机时请求挂 60 s |
| `/assets/` | `proxy_connect_timeout 5s; proxy_read_timeout 600s; proxy_send_timeout 600s;` | 单文件最大 harbor.glb 2.97 MB，按实测 6 KB/s 出口约 500 s，必须 ≥ 最坏单文件传输时间；超时按「空闲间隔」计算而非总时长，取值 600 s 覆盖最慢档并留余量。GLB 总计 13.35 MB 由 49 个文件分摊，每个文件各自计时 |

- **超时语义说明（v2 修订，消除原表混用说法）**：
  - `proxy_read_timeout`：上游两次成功读之间的最长空闲，不是整个响应总时长；持续收到字节的慢下载不会触发。
  - `proxy_send_timeout`：向上游发送请求的两次成功写之间上限（此处请求很小，设为与大文件下载同档，保持不变）。
  - `send_timeout`：向客户端两次成功写之间的最长空闲，必须 ≥ 最慢分块间隔。
  - 这三个值都**大于**浏览器端 `AssetLoader` 的空闲超时（20 s），所以正常情况下是浏览器先报「网络连接中断/加载超时」并进入可续传的错误态，而不是被网关静默掐断（这正好修复了原 `ERR_HTTP2_PROTOCOL_ERROR` 的可见性）。
- 网关不改动上游的 `Content-Encoding` / `Cache-Control`（nginx proxy 默认透传，**禁止**写 `proxy_set_header Accept-Encoding ""`，否则会剥掉上游压缩协商）。

### 4.2 构建：拆包与预压缩（`vite.config.mjs`）

1. **`manualChunks` 扩展**（保留现有规则，新增稳定第三方分组）：

```js
manualChunks(id) {
  if (id.includes('/node_modules/three/')) return 'three'
  if (id.includes('/node_modules/react-dom/')) return 'react-dom'
  if (id.includes('/node_modules/react/') || id.includes('/node_modules/scheduler/')) return 'react'
  // antd 及其 rc-* 依赖不强行塞进同一个超大 vendor 块，交给 Rollup 按动态 import 自动切分。
}
```

- `three` 517–610 KB 是独立文件且文件名带 hash，配 4.1.1 的 `immutable` 后跨版本复用；
- `react`/`react-dom` 合并到两个小文件，避免循环依赖告警；
- `antd` 不手工归为单块：入口只引 `Alert/Button/Input/Table/Tag` 等，其余组件随 `React.lazy` 页签进入各自 chunk。若构建后仍出现 > 350 KB 的共享 chunk，则追加细化规则：`antd/es/table` → `antd-table`、`antd/es/form` → `antd-form`、`antd/es/select` → `antd-select`、`@ant-design/icons` → `antd-icons`。

2. **预压缩插件 `precompress()`**（放在 `vite.config.mjs` 内，零新依赖）：

```js
import { gzipSync } from 'node:zlib'
import { readdirSync, readFileSync, writeFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

function precompress(out) {
  return {
    name: 'bay-precompress',
    apply: 'build',
    closeBundle() {
      const walk = (dir) => {
        for (const name of readdirSync(dir)) {
          const file = join(dir, name)
          if (statSync(file).isDirectory()) { walk(file); continue }
          if (name.endsWith('.gz') || !/\.(js|css|html|json|svg|wasm)$/.test(name)) continue
          if (statSync(file).size < 1024) continue
          writeFileSync(file + '.gz', gzipSync(readFileSync(file), { level: 9 }))
        }
      }
      walk(out)
    },
  }
}
```

- `out` 取 `resolve(admin ? 'dist/admin' : 'dist/game')`；`deploy/web.Dockerfile` 的 `COPY --from=build /src/dist/...` 会自动带上 `.gz`，Dockerfile 无需修改；
- 本地 `npm run build` 同样产出 `.gz`，方便 `npm run preview` 或本机 nginx 验证。

### 4.3 管理端按页签懒加载

当前 `apps/admin-web/src/main.tsx` 实为 **597 行**（v2 更正：v1 写成约 820 行有误），静态 import `Npcs`/`Agents`/`EconomyPanel` 三个面板模块且 `antd` 整体进入入口 chunk，加载时一次性下载 `index-ByuXVdOx.js`（787 KB）。改造目标不是压 800 行阈值（597 行本来就没超 `CLAUDE.md` 的阈值，拆出后会更小），而是**减少首屏 JS 体积**：

1. **拆分页签组件**（把 `main.tsx` 中内联的 JSX 按页签拆出）：

   | 页签索引 | 页签 | 新/现有组件文件 | 加载方式 |
   |---|---|---|---|
   | 0「概览」、1「实时地图」 | 概览指标、`MapView`、`Presence` | `MapView` 留在 `main.tsx`；`Presence` 抽到 `apps/admin-web/src/Presence.tsx` 并静态 import（tabs 0/1/3 都要用） | 入口（首屏可见） |
   | 2「账号与角色」 | 账号表格 + 搜索 + 停用 | 新建 `apps/admin-web/src/Accounts.tsx` → `Accounts({ data, filter, setFilter, toggle })` | `React.lazy` |
   | 3「在线 Agent」 | `Presence rows={agents}` | 复用 `Presence.tsx`（静态 import） | 入口（不必懒加载） |
   | 4「操作记录」 | 最近 50 条账号操作 | 新建 `apps/admin-web/src/Logs.tsx` → `Logs({ data })` | `React.lazy` |
   | 5「小镇日程」 | 商店状态 / 居民表 / 近期对话 | 新建 `apps/admin-web/src/Life.tsx` → `Life({ data })` | `React.lazy` |
   | 6「举报审核」 | 举报表 + 审核按钮 | 新建 `apps/admin-web/src/Reports.tsx` → `Reports({ data, review, identify })` | `React.lazy` |
   | 7「经济与订单」 | 已有 `EconomyPanel` | `lazy(() => import('./EconomyPanel').then(m => ({ default: m.EconomyPanel })))` | `React.lazy` |
   | 8「全天托管」 | 已有 `Agents` | `lazy(() => import('./Agents').then(m => ({ default: m.Agents })))` | `React.lazy` |
   | 9「NPC 管理」 | 已有 `Npcs` | `lazy(() => import('./Npcs').then(m => ({ default: m.Npcs })))` | `React.lazy` |

    **v2 修正（P1-4）**：v1 一处说 `Presence` 留在 `main.tsx` 导出复用、另一处说改成独立文件懒加载，自相矛盾。定稿为 **`Presence` 抽到 `Presence.tsx` 并静态 import**（tabs 0/1/3 都要用，首屏就要渲染，懒加载它没有收益）；懒加载页签为 **2/4/5/6/7/8/9 共 7 个**。`Residents` 类型（`Overview['world']['residents']`）也移到 `Presence.tsx` 导出，`MapView` 与 `Presence` 都从那里 import，避免 `main.tsx` ↔ `Presence.tsx` 循环依赖。

   注意：`MapView` 仍留在 `main.tsx`（首页「实时地图」首屏就要画）；`identify`、`toggle`、`review`、`date` 等纯函数通过 props 传入子组件，避免子组件重复依赖 `main.tsx`。

2. **`lazyWithRetry`**（新建 `apps/admin-web/src/lazy.ts`）：

```ts
import { lazy, type ComponentType, type LazyExoticComponent } from 'react'
export function lazyWithRetry<T extends ComponentType<any>>(
  loader: () => Promise<{ default: T }>,
): LazyExoticComponent<T>
```

   实现要点：内部缓存首次成功的模块；失败后延迟 400 ms 重试 1 次（重试时给 import URL 追加 `?retry=N`，绕开浏览器对失败模块记录的缓存，见 P2-2）；仍失败则抛错，由页签容器外层的 `TabErrorBoundary` 捕获并显示「此页签加载失败 · 重新加载本页签」按钮，点击后清空该 lazy 缓存重新 `import()`，不刷新整个页面。（v2 已删除 v1 中无效的 TypeScript 签名 `<T extends keyof JSX.IntrinsicElements>(...)`。）

3. **渲染结构**：`Dashboard` 中每个 `tab === n && ...` 分支外包一个 `<Suspense fallback={<Spin />}>`；页签数据（`data`）仍由 `Dashboard` 每 2.5 s 轮询获得，懒加载组件只接收 props。`<Suspense>` 的 fallback 保持与现有 `.board` 布局兼容，避免切页签时页面跳动。

4. 预期产物：`index-*.js` 从 787 KB 降到入口外壳 + antd 基础组件（目标准入门槛见 8.2），每个页签生成独立 `Accounts-*.js` / `Life-*.js` / `Reports-*.js` / `Logs-*.js` / `Agents-*.js` / `Npcs-*.js` / `EconomyPanel-*.js` 等 chunk；点击页签时才请求对应 chunk（`checks/split.mjs` 中 `getByRole('button', { name: '小镇日程' })` 等已有用例可继续覆盖；「点击前不请求、点击后才请求」的网络时序由浏览器侧断言，见 8.1 A3/P1-10）。

### 4.4 GLB 内容指纹与长缓存

1. **脚本 `scripts/fingerprint.py`**（新文件，标准库 `hashlib/json/pathlib/shutil`，无新依赖）：

   - 读取 `assets/manifest.json`，收集 47 个 `assets[*].file` + `wardrobe` + 固定路径 `assets/interior/harbor.glb`，共 49 个 GLB；
   - 对每个文件计算 `sha256`，取前 8 位十六进制作 `hash`；输出副本路径 = 原目录 + `<stem>.<hash>.glb`（例如 `assets/buildings/cafe.1a2b3c4d.glb`）；
   - 若副本已存在且内容一致则跳过写入；扫描并删除同目录下不再被引用的旧 `*.<8hex>.glb`（防止指纹文件无限累积）；
   - 更新 `assets/manifest.json`（`ensure_ascii=False, indent=2`，与 `scripts/town.py` 一致）：
     - 每个 asset 增加 `hash`、`url`；
     - 顶层增加 `wardrobe_url`；
     - 顶层增加 `interior: { harbor: { file, hash, url } }`；
     - 顶层增加 `"fingerprint": "sha256-8"` 标记格式版本；
   - 保持原有 `file`、`wardrobe`、`styles`、`assets` 其它字段完全不变（所有现存校验器按 `file` 读源文件，继续通过）；
   - 幂等：对同一份资产重复执行结果不变；`--check` 模式只校验不写，供 CI 与验收脚本调用（不一致返回非零退出码）。

2. **运行时机**：
   - `deploy/init.py`（每次 `BreezeStack.cmd` 前执行）调用 `scripts/fingerprint.py`；
   - `preview.py` 启动前同样调用（幂等且只做 hash，49 个约 13 MB 文件耗时 < 0.2 s）；
   - `deploy/README.md` 写明：更新 GLB 资产后、`docker compose up` 之前执行 `python scripts/fingerprint.py`（因为 assets 容器只读挂载 `../assets`，带指纹文件必须在宿主机生成）；
   - 把 `assets/**/*.[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f].glb` 加入 `.gitignore`（生成物不提交）。`assets/manifest.json` 的 `url`/`hash` 字段会进入版本控制，因此清单与实际指纹必须一起提交。

3. **前端消费**：
   - `packages/protocol/index.ts` 的 `Asset` 增加可选字段 `hash?: string; url?: string`；`Catalog['manifest']` 增加 `wardrobe_url?: string; interior?: { harbor?: { file: string; hash?: string; url?: string } }`；`fingerprint?: string`。
   - `apps/game-web/src/engine.ts` 的资源地址统一走一个小函数：
     ```ts
     const assetUrl = (file: string) => new URL('/' + file, endpoints.assets).href
     ```
     - 资产：`asset.url ?? asset.file`；`Wardrobe` 用 `manifest.wardrobe_url ?? manifest.wardrobe`；`Harbor` 用 `manifest.interior?.harbor?.url ?? 'assets/interior/harbor.glb'`。
   - `apps/admin-web` 不直接用 GLB，只读 `catalog.manifest.assets[v.id].type/label`，无需改动。

### 4.5 游戏端分阶段加载、超时、进度与断点恢复

#### 4.5.1 新模块 `apps/game-web/src/assets.ts`

负责从 URL 取 GLB 并解析，替代 `GLTFLoader.loadAsync`：

```ts
export type AssetEntry = { id: string; url: string; bytes?: number }
export type AssetProgress = { id: string; loaded: number; total: number; bytesDone: number; bytesTotal: number }
export type AssetLoader = {
  load(entries: AssetEntry[], onProgress: (p: AssetProgress) => void): Promise<Record<string, GLTF>>
  loadedIds(): string[]
  dispose(): void
}
export function createAssetLoader(options: {
  signal: AbortSignal
  idleTimeoutMs?: number  // 空闲超时：连续无新字节才计时，默认 20000
  totalTimeoutMs?: number // 单文件总时长硬上限，默认 900000（15 min）
  retries?: number        // 单文件重试次数，默认 2
}): AssetLoader
```

- **v2 修订（P0-1）：超时语义从「总时长」改为「空闲超时」。** v1 写的 `AbortSignal.timeout(20000)` 是整次请求 20 s 必杀；按线上实测出口 6–15 KB/s：`harbor.glb` 2.97 MB 需 200–500 s、`Wardrobe.glb` 1.95 MB 需 133–333 s、`cafe.glb` 0.8 MB 需 53–133 s —— 20 s 总超时会把所有正常慢下载误杀成「加载超时」，慢网下修复方案必败。定稿：
  - 用 `fetch(url, { signal })` 拿到 `response.body.getReader()` 后**流式读取**，每收到一块字节就重置 `idleTimer`；`idleTimeoutMs`（默认 20 s）内没有收到任何新字节才 abort 并抛 `LoadError('timeout')`。
  - 另设 `totalTimeoutMs`（默认 900 s）防止无限挂起；正常慢网两档都远未触达。
  - 定时器用**手动 `AbortController` + `setTimeout`**（不依赖 `AbortSignal.timeout` / `AbortSignal.any`，兼容旧浏览器，P2-7）；外部传入的 `signal` 通过 `addEventListener('abort', ...)` 联动到同一个 controller。
- **请求**：响应 `!ok` 抛 `LoadError('http', { status, url })`；流式读完后拼成 `ArrayBuffer`，交给单个复用的 `GLTFLoader.parseAsync(buffer, baseDir)` 解析（`baseDir` 为 URL 目录，兼容 glTF 内嵌缓冲；本项目 GLB 均为单文件）。
- **重试**：每个文件最多 `1 + retries` 次（默认共 3 次）；失败后等待 500 ms / 1500 ms 再试；重试与首次使用同一个总 `AbortSignal`，用户取消立即停。全部失败时在错误对象上汇总 `failed: { id, url, reason }[]`，但**不丢弃已成功的条目**。
- **进度**：维护 `entries` 数量进度与字节进度（有 `Content-Length` 时用响应头，缺失时用 `manifest` 无法提供字节，退化为计数进度）；**每读到一块字节就回调一次 `onProgress`（带 `bytesDone`）**，供 `load.ts` 的看门狗刷新 `lastProgressAt`（见 4.5.2 第 5 条，P0-1）。
- **缓存**：内部 `Map<string, GLTF>`，再次调用 `load()` 时跳过已存在的 `id`，只请求缺失项——这是断点恢复的基础。`loadStage` 将结果按 id 写入 `engine.files`（同一对象引用，不重复存），P1-12。
- **错误类型**：`class LoadError extends Error { kind: 'timeout' | 'network' | 'http' | 'parse' | 'aborted'; status?: number; url?: string }`。`fetch` 抛出的 `TypeError`（浏览器 "Failed to fetch" / CDP `net::ERR_HTTP2_PROTOCOL_ERROR` / `net::ERR_CONNECTION_RESET` 等）统一归为 `kind: 'network'`，保留 `cause` 原文供折叠详情显示。`aborted` 只用于 `dispose()`/用户取消，不作为 `LoadFailure.kind`（P2-6）。

#### 4.5.2 新模块 `apps/game-web/src/load.ts`（加载会话与错误分类）

```ts
export type LoadPhase = 'boot' | 'town' | 'wardrobe' | 'interior' | 'ready' | 'error'
export type LoadSnapshot = {
  phase: LoadPhase
  label: string            // 例如「正在装载海风镇——建筑与街景」
  loaded: number           // 已完成 GLB 数
  total: number            // 固定 49
  bytesDone: number
  bytesTotal: number
  elapsedMs: number
  slow: boolean            // 超过 8 s 无新进度
  error?: LoadFailure
}
export type LoadFailure = {
  kind: 'timeout' | 'network' | 'http' | 'parse' | 'boot'
  title: string            // 面向用户的短句，见下表
  detail: string           // 含 HTTP 状态/资源名等定位线索
  technical: string        // 原始错误信息（折叠显示）
  canResume: boolean       // 是否可断点继续；当前所有 kind 均为 true（v2：删除 v1 的「除 aborted 外」括注，kind 联合里并无 aborted）
}
export function createLoadSession(canvas, deps): LoadSession  // { snapshot, subscribe, start, resume, restart, dispose }
export function describeLoadFailure(error: unknown, context: { url?: string; loaded: number; total: number }): LoadFailure
```

**阶段划分**（`total` 固定 49 = 47 manifest 资产 + Wardrobe + Harbor）：

| 阶段 | 内容 | 进度区间 | 说明 |
|---|---|---|---|
| `boot` | 三个 API 并发，结果**逐字段缓存**（v2，P1-9）：`world`（必需，`loadWorld`）、`profile`（`readProfile`）、`me`（`me`）。`world` 必须成功，另两项失败沿用现有行为（profile 可空、`me` 失败按未登录处理） | API 阶段（进度条显示「正在连接海风镇…」的不确定态） | 请求各自 10 s 超时（`request` 新增 `timeout` 参数，见 6.2）；`resume` 只重跑失败的字段，不重拉已成功的 `world` |
| `town` | 47 个 manifest 资产，**按可见性排序**：`scenes/breeze_bay.json` 用到的 42 个 id 先发，未被引用的 5 个（`corner/cross/end/tee/walk`，约 140 KB）后发。42 个可见资产 8.56 MiB 先装载完成即 `mountWorld()`；5 个路块随后 | 0 → 47 | 完成后立即 `town(map.instances)`，用户可最快看到街区；`window.bay` 仍要到 `ready` 才挂 |
| `wardrobe` | `Wardrobe.glb`（约 2.0 MB / 1.95 MiB） | 47 → 48 | 完成后创建 preview 角色头像、`live` 居民系统，`ready = true`，`window.bay` 可访问 |
| `interior` | `harbor.glb`（约 2.9 MB / 2.83 MiB） | 48 → 49 | `ready` 后由 `setTimeout(..., 0)` 后台加载；进住宅（`view.owner` 出现）前 `await interiorPromise`（实现细节见 4.5.3，`room()` 保持同步） |

**顺序与可重入**：

1. `start()`：`boot` → 创建 `engine` → `engine.loadStage('town')` → `engine.loadStage('wardrobe')` → 组装场景并 `ready` → 后台 `engine.ensureInterior()`。
2. 任一文件最终失败或停滞看门狗触发 → snapshot 进入 `phase: 'error'`，`error` 为分类结果；`engine` 实例与已加载 GLTF 保留在内存中。
3. `resume()`：从当前阶段继续（`boot` 失败只重跑失败的 API 字段；`town`/`wardrobe`/`interior` 失败只请求 `AssetLoader` 中尚未成功的条目，成功后接着往下走），**不调用 `location.reload()`**，页面 URL、React 根节点、已创建 WebGL 上下文全部保留。
4. `restart()`：只在用户主动点「重新开始」时调用——`dispose()` 引擎与 loader 后回到初始状态（不刷页面）。
5. **停滞看门狗（v2 修订，P0-1）**：`load.ts` 内部每 1 s 检查 `now - lastProgressAt`；**`lastProgressAt` 在两类事件时刷新：`AssetLoader` 每读到一块字节的 `onProgress`（`bytesDone` 增长），或任一文件完成**。`> 8000 ms` 置 `slow = true`（UI 提示「网络较慢，仍在继续加载…」）；`> 25000 ms` 既无字节增长也无文件完成，才 `abort` 当前请求并进入 `error`（`kind:'timeout'`，`title` 为「加载超时」）；单文件的空闲超时 20 s（见 4.5.1）也归为 `timeout`。用户点「重试」时重新计时。**判据一致**：有字节流动就继续等，与 4.5.1 的「空闲超时」、§10 风险表的说法完全对齐——慢网（6 KB/s 下 harbor 需 ~500 s）不会被误杀。
6. `dispose()`（React effect 清理/组件卸载）：abort 全部请求、dispose 引擎、取消看门狗定时器。`disposed` 后迟到的 `ensureInterior()` 结果直接释放（`disposeObject`）并丢弃，不再修改场景。

**错误分类表 `describeLoadFailure`（必须在 UI 中完全取代原「确认 Python 服务已启动」）**：

| 触发 | `title` | `detail` 示例 | `technical` |
|---|---|---|---|
| `LoadError.kind === 'timeout'` 或看门狗 | 加载超时 | 「超过 20 秒没有收到『海风咖啡馆』的模型数据（已加载 17 / 49）。」 | `TimeoutError: ...` |
| `LoadError.kind === 'network'`（`TypeError: Failed to fetch`、`net::ERR_HTTP2_PROTOCOL_ERROR`、`ERR_CONNECTION_RESET`、`ERR_NETWORK_CHANGED`） | 网络连接中断，加载未完成 | 「浏览器与服务器的连接被中断（可能是网络波动或代理断开了大文件传输）。已完成 17 / 49，可点击重试从断点继续。」 | 原始 message 与 URL |
| `kind === 'http'` 且 `status >= 500` | 服务器暂时不可用 | 「服务器返回 HTTP 502（资源：`assets/buildings/cafe.<hash>.glb`）。请稍后重试。」 | `HTTP 502` |
| `kind === 'http'` 且 `status === 404` | 资源缺失 | 「找不到资源 `...`（HTTP 404），可能是发布了旧版本页面。」 | `HTTP 404` |
| `kind === 'parse'` | 资源解析失败 | 「模型文件内容不完整（`cafe.<hash>.glb`）。」 | 原始解析错误 |
| boot 阶段 API 失败 | 无法连接服务器 | 「无法连接海风镇服务（`GET /api/world` 失败：HTTP 503 / 网络中断）。」 | 原始错误 |

> 文案只描述真实原因；确实需要提示本地开发环境时用独立的开发判断（`import.meta.env.DEV`）显示「开发环境请确认 `npm run api` 已启动」，**生产构建中不出现任何「Python 服务」字样**。

#### 4.5.3 `engine.ts` 改造点

- `init()` 拆成：
  - `mountWorld()`：在 `town` 资产就绪后调用（原 `init()` 中 `town(map.instances)` 到 `preview = make(outfit)` 之前的部分）；
  - `mountAvatar()`：在 `Wardrobe` 就绪后调用（`make`、`preview`、`live = createResidents(...)`、`change('town')`、`gallery`、`ready = true`、`requestAnimationFrame(loop)`）；
  - `loadStage(stage, entries)`：调用 `createAssetLoader(...).load(entries)`，把结果并入现有 `files` 映射（**同一对象引用**，不复制）；`hooks.progress` 改为带阶段信息的回调。
  - **行数约束（v2，P1-2）**：`engine.ts` 当前 757 行，距 `CLAUDE.md` 800 行硬上限只剩 43 行。定稿要求：**资产请求/超时/重试/进度全部留在 `assets.ts`，阶段状态机与看门狗全部留在 `load.ts`**，`engine.ts` 只保留 `loadStage/mountWorld/mountAvatar/ensureInterior` 四个薄封装（新增净行数 ≤ 40，最终 ≤ 800 行）；若逼近 800，把 `town()` 里的纯几何合批辅助（原 306–412 行的 `batch`/`block`）抽到新模块 `apps/game-web/src/geometry.ts`。验收加行数检查（A9）。
- `Harbor` 处理（**v2 修订，P1-1**：`room()` 必须保持同步）：
  - 新增 `let interior: Promise<void> | null = null`；`ensureInterior()` 首次调用时发起加载，完成后执行原 `init()` 中「把 `Harbor.scene` 子对象塞进 `apartment`/`walls`/`furniture`」的逻辑，并调用 `live.setBoard(kit.getObjectByName('board')!)`；重复调用返回同一个 promise。
  - **`room(view)` 保持同步**（`apps/game-web/src/api.ts:190` 的 `const changed = engine.room(home)`、`:251` 的 `if (engine.room()) engine.home()` 都同步使用返回值，改成 async 会造成 `Promise` 真值恒真与未捕获拒绝）。实现：`room(view)` 内部把入参存到 `pendingView`；若 `view?.owner` 且室内尚未就绪，先调 `ensureInterior()` 后**返回 `false`**（不改变 owner）；`ensureInterior()` 完成时，若 `pendingView` 存在则重放 `room(pendingView)` 并 `home()`。`files.Harbor` 缺失时不得访问 `files.Harbor.scene`（当前 706 行在 init 里直接解引用，必须等 `ensureInterior` 完成后才解引用）。
  - `api.ts` **无需修改**（v1 文件清单漏了 `api.ts`，正因保持同步所以不必动）。
  - `pick(id)` 防护（P1-12）：库里展示若 `files[id]` 尚不存在（5 个未被场景引用的路块仍在后台加载），先 `await loader.ensure(id)` 再渲染，或直接 `return` 等下次进度刷新——不得对 `undefined.scene` 解引用。
- `residents.ts` 改造（配合 Harbor 延迟）：
  - `createResidents(..., board: T.Object3D | null, ...)` 增加返回方法 `setBoard(board: T.Object3D)`；
  - `sync()` 新建角色时 `const ride = board ? board.clone() : new T.Group()`，`p.board.visible = person.riding && !!boardReady`；
  - `setBoard(board)` 遍历已有 `people`，用新 board 克隆替换 `p.board` 并保留 `visible` 状态。
- `state.loaded`：保持计数含义（已成功加载 GLB 数），`ready` 时 = 48，室内后台加载完 = 49；`hooks.stats` 中 `loaded` 同步更新。
- `dispose()`：除原有清理外，abort `AssetLoader`、清 interior promise 标志；迟到的 `ensureInterior()` 结果（`disposed === true`）调用 `disposeObject` 后丢弃。

### 4.6 `main.tsx` 与 `Loading.tsx`（游戏端 UI）

- 新建 `apps/game-web/src/Loading.tsx`：

```tsx
export function Loading({ snapshot, onRetry, onRestart }: {
  snapshot: LoadSnapshot
  onRetry: () => void
  onRestart: () => void
}): JSX.Element
```

  结构（保留稳定选择器 `#loading`，新增 `data-*` 供测试）：
  ```tsx
  <div className="glass" id="loading" data-phase={snapshot.phase} data-loaded={snapshot.loaded} data-total={snapshot.total}>
    <span className="loading-label">{snapshot.label}</span>
    <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={snapshot.total} aria-valuenow={snapshot.loaded}>
      <i style={{ width: `${percent}%` }} />
    </div>
    <small>{snapshot.loaded} / {snapshot.total} · {MB} / {totalMB} · 已用 {秒}s</small>
    {snapshot.slow && <small className="slow">网络较慢，仍在继续加载…</small>}
    {snapshot.error && (
      <div role="alert" className="load-error">
        <strong>{snapshot.error.title}</strong>
        <p>{snapshot.error.detail}</p>
        <button id="retry" onClick={onRetry}>重试（从断点继续）</button>
        <button id="restart" onClick={onRestart} className="plain">重新开始</button>
        <details><summary>技术详情</summary><code>{snapshot.error.technical}</code></details>
      </div>
    )}
  </div>
  ```
- `main.tsx` 的 `useEffect`：创建 `LoadSession`（存 `useRef`），订阅 snapshot 更新 React state（用 `useSyncExternalStore` 或普通 `setState` 节流即可；进度回调高频时用 `requestAnimationFrame` 合并）；卸载时 `session.dispose()`；删除现有 `location.reload()` 重试逻辑；`catalog && profile` 渲染主界面的判断保持不变（`catalog` 在 boot 阶段拿到即可，但 Loading 会一直覆盖直到 `ready`——按现状 `catalog` 仅在 `phase === 'ready'` 才 set，保持等价）。
- `Loading` 的 `snapshot` 用 `useSyncExternalStore(subscribe, snapshot)` 订阅（`LoadSession` 的 `subscribe`/`snapshot` 签名正好匹配）；进度高频更新在 `load.ts` 内做「每帧最多 emit 一次」合并，避免 React 每块字节重渲染。
- 样式：`apps/game-web/src/style.css` 增加 `.progress`（细进度条，600 ms 过渡）、`.load-error`、`#retry` 主色按钮，760 px 断点下的换行适配。
- `window.bay` 与 `window.bayLoad`：`ready` 后设置 `window.bay = instance`；始终挂 `window.bayLoad = { snapshot: () => session.snapshot(), retry: () => session.resume(), restart: () => session.restart() }` 供验收脚本读取（不影响现有 `checks/*.mjs` 的 `window.bay?.state?.ready` 等待逻辑）。

### 4.7 关键操作时序（正常 / 失败续传）

```
[正常]
main.tsx                         load.ts                     engine.ts              网络
  │ start()                        │                           │                    │
  ├─ boot: loadWorld/profile/me ──┤                           │                    ├─ GET /api/world (timeout 10s)
  │                               ├─ 创建 engine               │                    │
  │                               ├─ stage town ──────────────► loadStage('town')    ├─ 47 个 GLB（按可见性排序，空闲 20s 超时/重试2）
  │◄── 进度 17/49「建筑与街景」─────┤                           ├─ mountWorld()      │
  │                               ├─ stage wardrobe ──────────► loadStage('wardrobe')├─ Wardrobe.glb
  │◄── 48/49 → ready ─────────────┤                           ├─ mountAvatar()     │
  │                               ├─ 后台 ensureInterior ──────► Harbor.glb          │
  │◄── 49/49 ─────────────────────┤                           │                    │

[断网 → 重试续传]（v2 修正：数字对齐）
  │◄── 44/49，5 个 GLB 失败 ───────┤ error: network「网络连接中断…」                    ✗ ERR_HTTP2_PROTOCOL_ERROR
  │ 用户点 #retry                  │                           │                    │
  ├─ session.resume() ────────────► loadStage 只请求缺失的 5 个 ◄── files 中已有 44 个保留
  │◄── 恢复进度 44/49→…→49/49      │ 未发生导航（location 不变） │                    │
```

> 修正（v2，P2-3）：v1 示例里「17/49，3 个 GLB 失败」与「files 中已有 44 个保留」数字对不上；改为 44/49、5 个失败，二者一致。

---

## 5. 文件 / 模块变更计划

| 文件 | 操作 | 意图（一句话） |
|---|---|---|
| `docs/plans/homepage-load-resilience/spec.md` | 新增 | 本设计文档 |
| `deploy/web.conf` | 修改 | play/admin 容器内 nginx：gzip + gzip_static + `immutable` 长缓存 + index no-cache + `/client/` 缺失 404 |
| `deploy/assets.conf` | 修改 | 素材容器 nginx：指纹 GLB 一年 immutable、manifest no-cache、CORS 保留、JSON gzip |
| `deploy/gateway.conf` | 修改 | 网关：显式 `client_*`/`proxy_*`/`send_timeout`、`error_log ... info`、API JSON 兜底 gzip |
| `deploy/README.md` | 修改 | 写明指纹生成步骤、缓存/压缩验证 curl 命令与 CDN 缓存规则建议 |
| `deploy/init.py` | 修改 | 初始化流程调用 `scripts/fingerprint.py`（失败即中止并提示） |
| `scripts/fingerprint.py` | 新增 | 生成 49 个 GLB 的内容指纹副本并写 manifest v2（`hash`/`url`/`wardrobe_url`/`interior`），支持 `--check` |
| `scripts/town.py` | 不修改 | 继续产出 `file` 等原有字段；fingerprint 后处理附加字段（若需要，仅在 build 文档注明顺序） |
| `vite.config.mjs` | 修改 | manualChunks 补 `react`/`react-dom` 稳定分组；新增 `precompress` 插件产出 `.gz` |
| `packages/protocol/index.ts` | 修改 | `Asset` 增加 `hash?/url?`；`Catalog.manifest` 增加 `wardrobe_url?/interior?/fingerprint?`；`request` 支持 `timeout` 参数并抛 `ResponseError`/超时错误 |
| `apps/game-web/src/assets.ts` | 新增 | fetch+超时+重试+解析 GLB 的 `createAssetLoader`，带计数/字节进度与内存缓存（断点续传基础） |
| `apps/game-web/src/load.ts` | 新增 | `LoadSession` 阶段状态机、停滞看门狗、`describeLoadFailure` 错误分类 |
| `apps/game-web/src/Loading.tsx` | 新增 | 进度条（阶段、N/49、字节、耗时、慢网提示）与错误面板（断点重试 / 重新开始 / 技术详情） |
| `apps/game-web/src/engine.ts` | 修改 | `init` 拆为 `loadStage('town'/'wardrobe')` + `mountWorld/mountAvatar` + `ensureInterior()`；资源 URL 改为 `url ?? file`；Harbor 延迟加载；`room()` **保持同步**（内部 `pendingView`）；行数 ≤ 800 |
| `apps/game-web/src/geometry.ts` | 可选新增 | P1-2 的溢出预案：若 `engine.ts` 逼近 800 行，把 `town()` 的 `batch`/`block` 辅助抽到这里 |
| `apps/game-web/src/residents.ts` | 修改 | `createResidents` 接受可空 board 并提供 `setBoard()`，支持 Harbor 延迟到达 |
| `apps/game-web/src/main.tsx` | 修改 | 用 `LoadSession` 替换 `mount()` 与 `location.reload()` 重试；渲染 `<Loading/>`；挂 `window.bayLoad` |
| `apps/game-web/src/style.css` | 修改 | 加载进度条与错误面板样式 |
| `apps/admin-web/src/main.tsx` | 修改 | 页签改为 `React.lazy` + `Suspense`；`Presence`/`identify` 等拆到子模块；静态 import `Presence.tsx`（597 行 → 更低） |
| `apps/admin-web/src/lazy.ts` | 新增 | `lazyWithRetry`（正确 TS 签名；重试 URL 追加 `?retry=N`）与页签级错误重试辅助 |
| `apps/admin-web/src/Presence.tsx` | 新增 | 从 `main.tsx` 拆出的在线列表组件 **+ `Residents` 类型导出**；`main.tsx` 静态 import（tab 0/1/3 共用，**不懒加载**，P1-4） |
| `apps/admin-web/src/Accounts.tsx` | 新增 | 「账号与角色」页签独立组件（`React.lazy`） |
| `apps/admin-web/src/Life.tsx` | 新增 | 「小镇日程」页签独立组件（`React.lazy`） |
| `apps/admin-web/src/Reports.tsx` | 新增 | 「举报审核」页签独立组件（`React.lazy`） |
| `apps/admin-web/src/Logs.tsx` | 新增 | 「操作记录」页签独立组件（`React.lazy`） |
| `checks/fingerprint.mjs` | 新增 | 校验 49 个 GLB 均有 8 位 hash 的 `url`、磁盘存在且内容 sha256 匹配、清单字段齐全 |
| `checks/headers.mjs` | 新增 | 对 play/admin/assets 三端校验 Content-Encoding、Vary、Cache-Control 与 404 行为 |
| `checks/loading.mjs` | 新增 | Playwright 拦截/中止 GLB 模拟断网，验证进度、超时、文案、断点重试不刷新与最终就绪 |
| `checks/admin-chunks.mjs` | 新增 | 静态读取 `dist/admin` 产物：断言无超大单文件、≥6 个页签级 chunk、`.gz` 产物存在（**不做网络时序**，P1-10） |
| `checks/admin-lazy.mjs` | 新增（可选，或并入 `split.mjs`） | Playwright 断言首屏不请求页签 chunk、点击页签后才请求（网络时序，P1-10） |
| `checks/test.mjs` | 修改 | `loaded` 断言改为等待 `49`（就绪时 48、室内后台补到 49）；其余回归保持；加 `engine.ts` 行数 ≤ 800 断言（A9） |
| `checks/validate.mjs` | 修改 | 只对**已存在**的 `url` 指纹副本做 `gltf-validator` 校验；缺失时不报错（由 `checks/fingerprint.mjs` 与 `--check` 承担完备性，P1-11） |
| `checks/reimport.py` | 修改 | 两处 `glob('*/*.glb')`（第 15、30 行）改为排除 `*.<8hex>.glb`，否则指纹副本会让断言 49 变成 98（P1-3） |
| `checks/首页加载.md` | 新增 | 线上 5 次连续访问与上述命令的验收记录 |
| `.gitignore` | 修改 | 忽略带指纹的 `.glb` 生成物 |
| `package.json` | 修改 | 增加 `fingerprint`、`test:headers`、`test:loading`、`test:online` 脚本 |
| `preview.py` | 修改 | 启动前调用 `scripts/fingerprint.py`（幂等），保证本机一键版也有指纹文件 |

---

## 6. 接口设计

### 6.1 构建脚本 CLI

```
python scripts/fingerprint.py            # 生成/更新指纹副本与 manifest v2
python scripts/fingerprint.py --check    # 只校验：缺失或指纹不匹配 return 1
```

输出示例：`fingerprint: 49 models, 49 up-to-date, manifest updated`。

### 6.2 `packages/protocol` 变更

```ts
export type Asset = {
  id: string; label: string; file: string; size: number[]; type: string; triangles: number
  hash?: string      // sha256 前 8 位十六进制
  url?: string       // 带指纹的相对路径，如 assets/buildings/cafe.1a2b3c4d.glb
}
export type Catalog = {
  styles: Styles
  manifest: {
    assets: Record<string, Asset>
    wardrobe: string
    wardrobe_url?: string
    fingerprint?: string
    interior?: { harbor?: { file: string; hash?: string; url?: string } }
  }
  map: { instances: Instance[] }
}
export async function request<T>(
  path: string,
  options: RequestInit & { timeout?: number } = {},
): Promise<T>
```

- `timeout` 默认 15000 ms；超时抛 `new ResponseError(0, '请求超时')`（`status = 0` 表示未拿到 HTTP 响应，便于上层区分），网络中断仍抛 fetch 的 `TypeError`（由 `describeLoadFailure` 分类）。
- **v2 实现约定（P1-9）**：实现里先 `const { timeout = 15000, signal: external, ...init } = options`（`timeout` 不能透传给 `fetch`），用内部 `AbortController` + `setTimeout(timeout)` 定时 abort，并把 `external` 的 abort 通过 `addEventListener('abort', ...)` 联动到同一个 controller；请求结束（成功/失败/超时）时 `clearTimeout`。若因外部 `signal` 取消则原样抛出外部 signal 的 reason；若因 `timeout` 触发则抛 `ResponseError(0, '请求超时')`。
- 调用方（`apps/game-web/src/api.ts` 的 `loadWorld`/`readProfile`/`me`）传入 `{ signal, timeout: 10000 }`，与服务端 10 s 预算一致。

### 6.3 前端加载接口

```ts
export type LoadSession = {
  snapshot(): LoadSnapshot
  subscribe(listener: (s: LoadSnapshot) => void): () => void
  start(): Promise<void>
  resume(): Promise<void>          // 断点续传；不刷新页面
  restart(): void                  // 释放重建
  dispose(): void
}
export type LoadSnapshot = {
  phase: 'boot' | 'town' | 'wardrobe' | 'interior' | 'ready' | 'error'
  label: string
  loaded: number
  total: number
  bytesDone: number
  bytesTotal: number
  elapsedMs: number
  slow: boolean
  error?: {
    kind: 'timeout' | 'network' | 'http' | 'parse' | 'boot'
    title: string
    detail: string
    technical: string
    canResume: boolean
  }
}
```

`window.bayLoad`（只读调试/验收入口）：`{ snapshot(): LoadSnapshot; retry(): Promise<void>; restart(): void }`。
`window.bay` 形状保持不变（`state.ready`、`state.loaded`、`state.mode`、`controls`、`results` 等现有字段不变）。

### 6.4 HTTP 响应头契约

| 路径 | Content-Encoding | Cache-Control | 其它 |
|---|---|---|---|
| `/index.html`、`/` | gzip（若客户端支持） | `no-cache` | `Vary: Accept-Encoding`（由 `gzip_vary on` 产出） |
| `/client/*.js`、`/client/*.css` | `gzip`（或 `br`，若部署 brotli） | `public, max-age=31536000, immutable` | `Vary: Accept-Encoding`；缺失文件 404 |
| `/admin/client/*.js`、`/admin/client/*.css` | `gzip` | `public, max-age=31536000, immutable` | 同上 |
| `/config.js` | — | `no-store` | 现有保持不变 |
| `/assets/<dir>/<name>.<8hex>.glb` | 不压缩（二进制） | `public, max-age=31536000, immutable` | `Access-Control-Allow-Origin: *` |
| `/assets/manifest.json` | `gzip` | `no-cache` | CORS `*` |
| `/api/*` | `gzip`（网关兜底，>1 KB 的 JSON） | `no-store`（后端既有中间件） | — |

> 修订（v2，P1-6）：`Vary: Accept-Encoding` 一律由 `gzip_vary on` 产出，不手写 `add_header Vary`（见 4.1.1/4.1.2）；`gzip_types` 需同时包含 `text/javascript` 与 `application/javascript`。

### 6.5 环境/常量（不新增必填环境变量）

- `apps/game-web/src/assets.ts`：`FILE_IDLE_TIMEOUT_MS = 20000`（空闲无新字节才计时，v2，P0-1）、`FILE_TOTAL_TIMEOUT_MS = 900000`、`FILE_RETRIES = 2`；
- `apps/game-web/src/load.ts`：`STALL_TIMEOUT_MS = 25000`、`SLOW_HINT_MS = 8000`、`BOOT_TIMEOUT_MS = 10000`；
- 均允许用 `import.meta.env.VITE_LOAD_TIMEOUT_MS` / `VITE_LOAD_RETRIES` 覆盖（可选，默认值即上线值）。
- **浏览器兼容（P2-7）**：`assets.ts`/`load.ts` 不依赖 `AbortSignal.timeout`/`AbortSignal.any`，统一用 `AbortController` + `setTimeout`（手写），兼容 Chrome/Edge 88+、Safari 15+、Firefox 90+。

---

## 7. 数据模型

### 7.1 `assets/manifest.json` v2 增量字段

```jsonc
{
  "units": "metres",
  "axes": "Y up, +Z front, north -Z, yaw in degrees about Y",
  "fingerprint": "sha256-8",
  "wardrobe": "assets/characters/Wardrobe.glb",
  "wardrobe_url": "assets/characters/Wardrobe.8f3a1c02.glb",
  "styles": "assets/characters/styles.json",
  "interior": {
    "harbor": {
      "file": "assets/interior/harbor.glb",
      "hash": "c91d4e77",
      "url": "assets/interior/harbor.c91d4e77.glb"
    }
  },
  "assets": {
    "cafe": {
      "id": "cafe", "label": "海风咖啡馆", "type": "buildings",
      "file": "assets/buildings/cafe.glb",
      "hash": "5b2e9a10",
      "url": "assets/buildings/cafe.5b2e9a10.glb",
      "triangles": 12140, "bounds": [], "size": [], "origin": [0, 0, 0],
      "collider": {}, "interaction": {}
    }
  }
}
```

不变式：`file` 永远是源文件相对路径且文件必须存在（`validate.mjs` / `test.mjs` 继续使用）；`url` 必须存在且 `sha256(url内容)[:8] === hash`；哈希对应 GLB 的完整字节内容（不是 manifest 自身）。

### 7.2 内存加载状态（`LoadSession` 内部）

```ts
state = {
  booted: boolean,
  engine: Engine | null,
  assets: AssetLoader | null,           // Map<id, GLTF> 缓存 47+1+1 个模型
  files: Record<string, GLTF>,          // 与 engine.files 同一对象（共享，不重复存）
  stagesDone: Set<'town' | 'wardrobe' | 'interior'>,
  lastProgressAt: number,               // performance.now()
  startedAt: number,
  error: LoadFailure | null,
}
```

### 7.3 错误对象

```ts
type LoadFailure = {
  kind: 'timeout' | 'network' | 'http' | 'parse' | 'boot'
  title: string
  detail: string
  technical: string
  canResume: boolean
}
```

---

## 8. 测试与验收标准

### 8.1 单元/静态检查（本地可跑）

| 编号 | 验收项 | 检查方式 | 通过条件 |
|---|---|---|---|
| A1 | 指纹与清单 | `node checks/fingerprint.mjs` + `python scripts/fingerprint.py --check` | 49 个 GLB 均有 `hash`/`url`，副本存在且 sha256 前 8 位相等，`wardrobe_url`、`interior.harbor.url` 存在，重复执行无变更 |
| A2 | 原有资产回归 | `node checks/validate.mjs`（或 `npm test` 前半） | 0 errors；47 个 manifest asset 数量与三角面限制断言不变（`validate.mjs` 只校验已存在的 `url` 副本，P1-11） |
| A3 | 管理端无超大单包 | `node checks/admin-chunks.mjs`（静态 `dist/admin/client` 扫描）+ `checks/admin-lazy.mjs` 或 `split.mjs`（Playwright 网络时序） | **不存在 ≥ 350 KB（原始字节）的单个 JS 文件**；`index-*.js` ≤ 250 KB；存在 ≥ 6 个页签级 lazy chunk；Playwright 首屏仅请求 `index` + react/antd 基础 chunk，点击页签后才请求 `Npcs`/`Agents`/`EconomyPanel` 对应 chunk（P1-10：静态扫描管体积，浏览器管时序） |
| A4 | 预压缩产物 | `admin-chunks.mjs` / 构建断言 | `dist/game/client`、`dist/admin/client` 中每个 >1 KB 的 `.js/.css/.html` 均有同名 `.gz`，且大小小于原文件 |
| A5 | 类型检查 | `npm run typecheck` | 0 错误（含 protocol 新增可选字段与 lazy 组件 props） |
| A6 | 现有回归 | `npm test`、`npm run test:api` | 全绿；`checks/test.mjs` 的 `loaded` 断言按 4.5.2 调整为等待 49（就绪先到 48，后台补到 49）；`checks/reimport.py` 排除指纹副本后仍断言 49（P1-3）；`engine.ts` 行数 ≤ 800（A9） |
| A7 | 断网续传行为 | `node checks/loading.mjs`（Playwright） | ① 拦截并 abort 第 3 个 GLB 请求：页面显示阶段名与 `n/49`，`#loading[data-phase=error]` 出现；② 错误文案**不包含**「Python 服务未启动」「Failed to fetch」作为主标题，包含「网络连接中断」与「已加载 n / 49」；③ 触发 20 s **空闲**超时路径（route 永不响应、无任何字节到达）时出现「加载超时」，而「慢速持续有字节流动超过 20 s」**不得**出现「加载超时」（P0-1）；④ 点击 `#retry` 后页面无 `framenavigated` 事件、`location.href` 不变、已成功请求次数不增加（网络请求仅补缺失的 GLB）；⑤ 最终 `window.bay.state.ready === true` 且 `loaded === 49` |
| A8 | 懒加载页签 | `checks/split.mjs` 中管理端页签用例 + `admin-lazy.mjs` | 「账号与角色 / 操作记录 / 小镇日程 / 举报审核 / 经济与订单 / 全天托管 / NPC 管理」（页签 2/4/5/6/7/8/9，共 7 个）点击后正常渲染，切页签时按需拉取对应 chunk；`Presence`（tab 3）为静态 import 无需懒加载；单页签 chunk 加载失败时局部错误边界可重试 |
| A9 | 文件行数阈值（`CLAUDE.md`） | `node checks/admin-chunks.mjs` 或单独脚本 | `apps/game-web/src/engine.ts` ≤ 800 行；`apps/game-web/src/{assets,load}.ts`、`apps/game-web/src/Loading.tsx`、`apps/admin-web/src/*.tsx` 均 ≤ 800 行（P1-2） |

### 8.2 构建门槛（管理端拆分）

- `dist/admin/client` 中所有 `*.js`：最大单文件 ≤ 350 KB；
- 入口初始依赖（`index-*.js` + `react-*.js` + 其静态 import 的 antd 基础 chunk）合计 ≤ 450 KB（原始），gzip 后 ≤ 160 KB；
- 每个页签（索引 2/4/5/6/7/8/9）至少对应一个独立 chunk，体积与页签复杂度正相关；
- 对比基线：原 `index-ByuXVdOx.js` 787 067 B 必须消失（不再出现同名/同尺寸单文件）。

### 8.3 部署层验证（对线上 `https://aragonworld.online/` 或本地 compose + 网关）

```bash
# 1) JS 压缩
curl -sI -H 'Accept-Encoding: gzip' https://aragonworld.online/client/<game-index>.js   | grep -i 'content-encoding: gzip'
curl -sI -H 'Accept-Encoding: gzip' https://aragonworld.online/admin/client/<admin-index>.js | grep -i 'content-encoding: gzip'
curl -sI -H 'Accept-Encoding: gzip' https://aragonworld.online/assets/manifest.json    | grep -i 'content-encoding: gzip'

# 2) 长缓存与短缓存
#    /client/*、/admin/client/*、带指纹 GLB：public, max-age=31536000, immutable
#    /index.html、/assets/manifest.json：no-cache
#    /config.js：no-store
curl -sI https://aragonworld.online/client/<game-index>.js | grep -i cache-control
curl -sI https://aragonworld.online/assets/buildings/cafe.<hash>.glb | grep -iE 'cache-control|access-control-allow-origin'

# 3) 不存在的 chunk 必须 404（不能返回 HTML）
curl -s -o /dev/null -w '%{http_code}\n' https://aragonworld.online/client/not-exist.js   # 期望 404

# 4) 网关超时可查：故意发一个慢请求后检查 /var/log/nginx/aragonworld.error.log（info 级别有记录）
```

对应自动化脚本 `checks/headers.mjs` 断言上表全部条目（本机起 compose 或指定 `BAY_URL`）。

### 8.4 线上 5 次连续访问验收

新建 `checks/online.mjs`：无缓存上下文（或 `page.reload` 清空缓存）+ CDP 记录 network，连续 5 次打开 `https://aragonworld.online/`：

1. 每次记录：首次有意义绘制/加载提示出现时间、`#loading` 每阶段进度更新次数、`window.bay.state.ready` 时间、`window.bay.state.loaded === 49` 时间、总下载字节、JS 是否带 `Content-Encoding: gzip`；
2. **硬标准（v2 修订，P0-2）**：5 次全部成功 —— 无错误跳转、`window.bay.state.ready === true` 且 `loaded === 49`，进入街区可见（可点击「进入小镇」或在游客模式直接位于街区）；5/5 成功方可判定通过（保留旧版本对照基线：0/5）。**不再把「30 s 内 ready」写成硬门槛**：就绪前必须落地 42 个街区 GLB 8.56 MiB + 5 个路块 0.14 MiB + Wardrobe 1.95 MiB ≈ 10.65 MiB，按线上实测出口 6–15 KB/s 需约 12–30 分钟，30 s 目标在未解决出口带宽或 CDN 前不可能达成（原 v1 此处自相矛盾，已更正）；
3. 每次记录实测耗时，作为优化对照；**30 s 内 ready 作为优化目标**，需同时满足：出口带宽提升 / CDN 前置 / 二次访问命中长缓存（`/client/*` immutable，二次访问近零传输）；
4. 结果写入 `checks/首页加载.md`（含每次耗时、传输字节、压缩后大小对比、控制台有无 `ERR_HTTP2_PROTOCOL_ERROR`）。
5. **上线前置条件（P0-2）**：若出口带宽仍为 6–15 KB/s 且 CDN 未前置，不得宣称「30 s 内可进入小镇」；须先落实 4.1/CDN 前置方案（见 §9 前置条件）再以 30 s 为目标验收。

### 8.5 验收对照（对应任务 Acceptance）

| 需求 Acceptance | 对应验收项 |
|---|---|
| 游戏端与管理端 js 响应带 Content-Encoding（gzip/brotli） | 8.3-1 + `checks/headers.mjs`（A4 保证预压缩产物存在） |
| GLB 文件带内容指纹且配置长缓存头 | A1 + 8.3-2 |
| admin 包按页签懒加载拆分，不再有 787 KB 单文件包 | A3、8.2、A8 |
| 首页加载有进度与超时反馈，失败文案准确，重试可恢复而不需整页刷新 | A7（`checks/loading.mjs`） |
| 5 次连续访问线上首页可成功进入小镇 | 8.4（`checks/online.mjs` + `checks/首页加载.md`） |

---

## 9. 上线与回滚

**上线前置条件（v2 新增，P0-2 / P1-8）**

- 服务器出口带宽或 CDN 前置必须先行或同步落实：线上实测 6–15 KB/s 的出口是 5 次失败的直接放大器；仅靠压缩（JS 约降 60–70%）与延迟 Harbor 可把「15 分钟内进不去」变成「几分钟到十几分钟进去」，但达不到 30 s。若暂不升级带宽，须把同源前置 CDN 或换线路作为上线条件之一（见下方 CDN 规则）。
- 需求「three.js 等第三方依赖利用长期缓存与 CDN 分发」（P1-8）的落地方式：`three` 已是独立 chunk（`vite.config.mjs` 的 `manualChunks`），文件名带 hash，配 `/client/*` 的 `public, max-age=31536000, immutable` 即可跨版本永久复用；CDN 分发走同源前置 CDN（不改 `base`，不引入跨域问题），若改为跨域 CDN 需新增 `VITE_PUBLIC_BASE` 并在 `config.js.template` 暴露，列为可选增强（不在本次范围）。

**上线顺序**

1. 提交代码并运行 `python scripts/fingerprint.py`，确认 `assets/manifest.json` 更新、49 个带指纹 GLB 已生成；
2. `npm run build` 本地验证 `dist/*/client/*.gz` 产生、管理端 chunk 门槛通过；
3. 在部署机执行 `python deploy/init.py`（会再次运行 fingerprint），重建镜像：
   `docker compose -f deploy/compose.yml up -d --build --no-deps play admin assets api`
   （`api` 只需重启以读取新的 `manifest.json`；不涉及数据库迁移；`game` 无需改动）；
4. 重新渲染网关：`sudo bash deploy/gateway.sh`（`nginx -t` → reload，网关配置校验失败会中止不改文件）；
5. 执行 8.3 的 curl 校验与 `checks/online.mjs` 5 次访问，记录到 `checks/首页加载.md`。

**回滚**

- 前端与 nginx 配置回滚：切回上一个镜像 tag 并重跑旧 `gateway.conf`；由于旧版前端不读 `url` 字段，仍使用 `file`（非指纹）路径，`assets.conf` 保留 `/assets/` 短缓存回落路径，GLB 源文件仍在，因此资产层向后兼容；
- 网关回滚前确认 `aragonworld.error.log` 中的超时记录，避免把弱网问题带入下一轮；
- 无数据库变更，无数据回滚需求。

**运维关注点**

- 网关 `error_log` 提级到 `info` 后日志量增加，建议在 `logrotate` 中为该文件单独配置按天轮转、保留 14 天；上线后用 `sudo logrotate -d /etc/logrotate.d/nginx` 干跑确认规则命中，并 `du -h /var/log/nginx/aragonworld.error.log` 观察首日体量（P2-5）；
- `/var/log/nginx/aragonworld.error.log` 中出现 `client timed out` / `upstream timed out` 时，先对照 4.1.3 的超时表确认是哪一跳，不要靠默认值猜测；
- CDN 建议缓存规则（`deploy/README.md` 写入）：`/client/*` 与 `/assets/**/*.<8hex>.glb` 缓存 1 年并尊重源站 `immutable`；`/index.html`、`/assets/manifest.json`、`/config.js`、`/api/*`、`/ws/*` 不缓存或仅协商缓存。`BAY_ASSET_URL` 指向 CDN 时已由 `endpoints.assets` 支持，无需改代码。

---

## 10. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| `nginx:1.28-alpine` 默认不含 brotli 模块 | 无法真正返回 `br`，只能 gzip | 默认 gzip/gzip_static 已满足验收的「gzip/brotli」二选一；预留 `.br` 与 `brotli_static on` 配置位并写入部署说明，未来换带模块镜像无需改应用 |
| `gzip_static on` 依赖构建期 `.gz`，若镜像构建漏跑插件 | 压缩失效，回落到动态 gzip（`gzip on` 仍在） | 双保险：任何情况下 `gzip on` 兜底；`checks/headers.mjs` 与 `admin-chunks.mjs` 在构建产物层断言 `.gz` 存在 |
| `manualChunks` 拆分 `antd` 可能导致循环 chunk（Rollup 警告 `Circular chunk` / 运行时初始化错误） | 管理端白屏 | 不手工把 `antd` 归入单个 vendor chunk，交给 Rollup 按动态 import 自动拆分；若必须进一步拆（>350 KB 时）按组件目录拆，并在 `checks/split.mjs`（真实浏览器）回归 |
| 管理端页签懒加载 chunk 加载失败（弱网） | 点击页签后空白 | `lazyWithRetry` 自动重试 1 次 + `TabErrorBoundary` 局部重试按钮，不整页刷新 |
| 生成指纹副本增加磁盘占用（约 13.35 MB）与漏生成 | 线上 404 | 副本占用量小且 gitignore；`preview.py`、`deploy/init.py` 自动调用；`--check` 可接入 CI；`engine.ts` 使用 `url ?? file` 并在 `url` 404 时由 `describeLoadFailure` 明确报「资源缺失（HTTP 404）」而不是无名错误 |
| `assets/manifest.json` 同时含源路径与指纹 URL，旧代码/工具不认识新字段 | 兼容性 | 新字段全部为可选、只增不删；`file`/`wardrobe` 保持原值；`Asset` 类型用 `?` 扩展；旧缓存路径短缓存兼容 |
| `harbor.glb` 延迟加载导致进住宅时短暂等待或竞态（`files.Harbor` 未就绪） | 进住宅报错或黑屏 | `ensureInterior()` 返回同一个 `Promise`，`room(view)` **保持同步**（v2，P1-1）：内部 `pendingView` + 未就绪返回 `false`，`ensureInterior()` 完成后重放并 `home()`；`residents.ts` 用 `setBoard()` 补挂悬浮板；`checks/home.mjs` 回归覆盖进屋流程。`api.ts` 的 `engine.room(home)` 同步调用无需改动 |
| React 开发模式未包 StrictMode（当前 `createRoot(...).render(<App/>)`），**不存在** v1 说的 StrictMode 双挂载问题（v2 更正，P2-4） | — | 保留 `useEffect` cleanup 调用 `session.dispose()`（abort + dispose 引擎）、会话存 `useRef` 的写法作为通用防护即可，不依赖「只在 production 部署」的假设 |
| 看门狗/单文件 20 s 超时对极慢网络（6 KB/s 下 2.9 MB 需 ~500 s）过于激进 | 慢网用户仍可能失败，但可重试续传 | **v2 已修正（P0-1）**：超时改为「**空闲超时**」而非总时长——`AssetLoader` 流式读取，20 s 无新字节才 abort（另设 900 s 单文件总上限）；看门狗 25 s 仅在「既无字节增长也无文件完成」时触发；`lastProgressAt` 每收到一块字节或每完成一个文件就刷新。有字节流动就继续等，续传保留已下文件，多次重试可完成 |
| 线上真实根因是服务器出口带宽（6–15 KB/s），压缩后仍可能慢 | 首屏仍偏慢；按 v1 的「30 s ready」目标根本无法达成（P0-2） | 压缩（JS 约降 60–70%）+ 延迟 Harbor/Wardrobe 前移街区首帧（42 个可见资产 8.56 MiB 先到即 `mountWorld()`）+ 长缓存复用（二次访问近零传输）+ **同源前置 CDN / 换线路作为上线前置条件**（§9）；按 G1–G6 降低传输量并让慢网可感知、可续传，不承诺单次冷启动秒开 |
| 网关 `error_log` 提级 `info` 日志增多 | 磁盘 | `logrotate` 单独策略（9 节）；仅该 vhost 使用 `info`，不改全局 `error` 级别；上线后 `logrotate -d` 干跑确认（P2-5） |
| `admin-chunks.mjs` 被误当成「跑浏览器验证懒加载时序」 | 验收失真 | **v2 澄清（P1-10）**：静态扫描只管体积/产物；网络时序（首屏不请求页签 chunk、点击后才请求）必须由 Playwright（`admin-lazy.mjs` 或 `split.mjs`）断言 |

---

## 评审结论

**有条件通过（Approved with conditions）** —— 评审版本 v2（2026-12-17）

### 结论

设计文档 v2 已覆盖任务全部五项验收要求，并在评审后修复了 **2 项 P0 与 12 项 P1** 问题；当前无未决 P0/P1。方案可落地：全部改动基于现有技术栈（nginx 内置 gzip/gzip_static、Vite 6、React 19、Node 内置 zlib、Python 标准库），不引入新运行依赖，不触碰后端 API 语义与 WebSocket 协议。

### 已解决的关键问题（对应评审记录）

- **P0-1 超时语义**：`AssetLoader` 改为流式空闲超时（20 s 无新字节 abort，另设 900 s 总上限），看门狗按字节/完成进度刷新，与 §10 风险表的说法对齐，慢网（6 KB/s）不会被误杀。
- **P0-2 验收不可达**：8.4 改为「5/5 成功、无错误跳转」为硬标准，30 s 仅作优化目标，并把出口带宽/CDN 前置列为上线前置条件（§9），消除了 v1「30 s 内 ready」与实测 12–30 分钟的矛盾。
- **P1-1 ~ P1-12**：`room()` 保持同步（`api.ts` 无需改）；`engine.ts` 行数约束与溢出预案；`checks/reimport.py` 排除指纹副本；`Presence` 定稿为静态 import、懒加载页签 7 个；admin 行数更正为 597 行且 `lazyWithRetry` 签名修正；`gzip_types` 补 `text/javascript` 且不手写 `Vary`；网关超时表语义澄清、`/assets/` 提到 600 s；CDN/three 长期缓存落为方案；boot 按字段缓存、`request` 超时实现约定；`admin-chunks.mjs` 与浏览器时序断言分工；`validate.mjs` 只校验已存在副本；`AssetLoader`/`engine.files` 共享与 `pick()` 防护。

### 遗留条件（P2，不阻塞批准，实施时须处理）

| 编号 | 遗留事项 | 责任阶段 |
|---|---|---|
| P2-1 | `.claude-index/index.md` 的页签顺序过期（把 NPC 写在第 5 位）；以源码 10 个页签索引为准，不改代码 | 文档 / 索引刷新 |
| P2-2 | `lazyWithRetry` 重试 URL 追加 `?retry=N`，实现时用真实浏览器验证能绕开失败模块缓存 | 管理端拆分实现 |
| P2-3 | 4.7 时序示例数字已对齐（44/49、5 个失败） | 已完成（文档） |
| P2-4 | 删除「StrictMode 双挂载」错误前提；保留 `dispose()` 清理作为通用防护 | 已完成（文档） |
| P2-5 | 上线后 `logrotate -d` 干跑确认与 `aragonworld.error.log` 首日体量检查 | 上线运维 |
| P2-6 | `canResume` 删除「除 aborted 外」括注 | 已完成（文档） |
| P2-7 | 不依赖 `AbortSignal.timeout`/`any`，手写 `AbortController + setTimeout`；浏览器基线 Chrome/Edge 88+、Safari 15+、Firefox 90+ | 实现阶段 |

### 批准条件（Conditions）

1. **上线前置**：在出口带宽未提升前，须以同源前置 CDN 或换线路为上线条件之一；不得在未落实时报称「30 s 内进入小镇」（见 §9、8.4）。
2. **实现验收**：P0-1 的空闲超时须由 `checks/loading.mjs` 的「慢速持续有字节流动超过 20 s 不得报加载超时」用例守住；P0-2 的 5/5 验收按 8.4 修订版执行。
3. **文件变更范围**：按 §5 变更表执行；`engine.ts` 行数 ≤ 800（A9）、`checks/reimport.py` 排除指纹副本、`checks/validate.mjs` 不强制要求副本存在，三项须在 `npm test` 中可验证。
4. **P2 遗留**：P2-1、P2-2、P2-5、P2-7 在实施或上线阶段闭环，无需再次评审。

> 评审人：senior reviewer（design review 节点）　|　评审日期：2026-12-17　|　文档版本：v2

## 实施过程发现的方案缺陷

实施阶段按源码与构建实测修正了 3 处方案描述，均已落地：

1. **§4.2 manualChunks 的「若 >350 KB 再追加细化规则」不成立，改为按单个 npm 包拆分**。
   实测 `antd` 由统一入口导入时，入口 + 基础组件 chunk 达 697 KB。尝试把 `antd/es/select` +
   `rc-select` 等合并成组件族（方案 P1-2 风险表提到的做法）会触发
   `Circular chunk: antd-core -> antd-select -> antd-core`，并在真实浏览器中运行时报
   `TypeError: qe is not a constructor`（工作台白屏）。用依赖图做 SCC 分析后确认 `antd`
   内部存在 11 个包的循环分量（`button/space/form/config-provider/theme/modal/empty/locale/
   collapse/color-picker/_util`）。最终改为：该 SCC 合并为 `antd-core`，其余按**单个 npm
   包**（`antd/es/<组件>`、`rc-*`、`@rc-component/*`）逐个拆 chunk，并在 `apps/admin-web/src`
   中把 `from 'antd'` 桶式导入改为 `antd/es/<组件>` 深度导入。结果：0 个循环 chunk 警告，
   最大 JS 205 KB（`react-dom`）、入口 20 KB、7 个页签 chunk，真实浏览器 7 个页签全部渲染且
   0 页面错误。
2. **§4.3 `lazyWithRetry` 的「给 import URL 追加 `?retry=N`」在 Vite 构建后落空**。
   Vite 会把动态模板 `import('./Page?retry=' + n)` 静态化为同一个 chunk 的 `import()`，
   查询串被剥离（已实测：两种写法的产物完全相同，仍命中失败模块缓存）。实现改为从失败
   错误信息里提取 chunk URL（Chrome 的 `Failed to fetch dynamically imported module: <url>`），
   用 `import(/* @vite-ignore */ url + '?retry=N')` 重新导入。真实浏览器实测：不带查询串
   重试不会再次发请求，带 `?retry=1` 会重新请求并成功（符合 P2-2 的意图）。
3. **§4.5.1 的 `AssetLoader` 在 `load()` 里 `loaded` 计数含义**。实现保留「已缓存模型
   总数」作为进度上限（跨阶段累计），`loadStage` 只需把 `total` 覆写为 49，即可得到
   全局进度（42/49、48/49、49/49）；`checks/test.mjs` 的 `loaded` 断言改为
   `waitForFunction(() => bay.state.loaded === 49)`（就绪先到 48，后台 Harbor 补到 49）。
