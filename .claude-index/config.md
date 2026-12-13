# Index Configuration

## Excluded Directories
- node_modules
- .git
- dist
- build
- __pycache__
- .venv
- vendor
- coverage
- .next
- .nuxt
- .cache
- target
- bin
- obj
- .ruff_cache
- blender
- renders
- assets
- preview
- apps/*/dist

排除理由：
- `node_modules/`、`dist/`、`apps/*/dist/`、`__pycache__/`、`.ruff_cache/` 为依赖与生成物。
- `blender/`（.blend 源文件）、`renders/`（PNG/JPG 展示图）、`preview/` 为二进制素材。
- `assets/` 存 GLB 模型与清单 JSON，属于数据而非代码；其中的 `manifest.json`、`characters/styles.json` 在索引中作为数据契约单独登记。
- 根目录 `.zip`（`AragonGTA-v0.2.0.zip`、`BreezeBay.zip`、`BreezeBay-React-Python.zip`）为发布快照，不索引。

## Priority Directories
- apps/game-web/（游戏端 React + Three.js，16 个 ts/tsx + 7 个 css，全符号提取）
- apps/admin-web/（管理端 React + Ant Design，4 个 tsx + 2 个 css，全符号提取）
- packages/protocol/（两端与测试共享的类型与 HTTP 客户端，1 个文件）
- backend/（业务 API、实时世界服务、自主调度、经济/社交/住宅、SQLAlchemy 持久化，24 个模块，全符号提取）
- deploy/（Compose、nginx、Dockerfile、初始化与多主机说明）
- scripts/（Blender 资产生成管线，7 个文件）
- checks/（浏览器回归、Python 单元测试、验收记录，代码与记录混排）
- examples/（Agent 客户端示例与 v2 凭证参考实现）
- 根目录入口：`preview.py`、`vite.config.mjs`、`package.json`、`tsconfig.json`

## Tech Stack
- Frontend（游戏端）: React 19.3、TypeScript 5.9、Three.js 0.180（OrbitControls / GLTFLoader / SkeletonUtils）、Vite 6.4
- Frontend（管理端）: React 19.3、Ant Design 5.29、@ant-design/icons 5.6
- Backend: FastAPI、Uvicorn、Pydantic 2、websockets、SQLAlchemy 2.0、argon2-cffi、psycopg 3
- Data: PostgreSQL 16（分服版）/ SQLite（本地一键版）、Redis 7（在线快照）
- Language: TypeScript / TSX + Python，polyglot
- Asset Pipeline: Blender 4.5.17 LTS + Python bpy 脚本（Z 向上、正面 -Y），导出 GLB
- Testing: Node `node:assert/strict` + playwright-core（Chromium/Edge）、Python `unittest`，Docker Compose 端到端
- Deploy: Docker Compose 七服务（play / admin / api / game / assets / postgres / redis）+ nginx 运行时 config.js 注入
- Agent: DeepSeek Chat Completions（JSON 输出模式），本地规则兜底

## Index Settings
- Generated: 2026-12-14
- Project Root: E:\Temp\AragonGTA
- Index Version: 1.2
- Covers: V0.9.1（提交 9652ff3）
- Environments Configured: No

## Clean Code Settings
- Enabled: Yes
- Preset: strict
- MAX_FILE_LINES: 800
- MAX_METHOD_LINES: 50
- MAX_FUNCTION_PARAMS: 5
- MAX_CYCLOMATIC: 10
- MAX_LINE_LENGTH: 80
- MAX_NESTING_DEPTH: 4

阈值来源说明：用户选择 strict 预设（1000 / 60 / 5 / 10），再与语言基线取最小值。
TypeScript 行（1000 / 60 / 100 / 5）与 Python 行（800 / 50 / 80 / 5）均命中 ≥10% 门槛，
polyglot 取 min 后：文件 800、方法 50、行宽 80、参数 5。圈复杂度 10 与嵌套 4 为固定默认值。
（V0.1 主导语言为 JavaScript，V0.2 起前端迁移到 TypeScript；两行数值相同，阈值不变。）
