import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { join, resolve } from 'node:path'
import { gzipSync } from 'node:zlib'
import { readdirSync, readFileSync, writeFileSync, statSync } from 'node:fs'

// 构建期预压缩：为产物写出同目录 .gz，nginx 用 gzip_static on 零 CPU 直接出压缩文件。
// 只处理 ≥1 KB 的文本类产物；.glb 等二进制不压缩（GLB 本身已是压缩格式）。
function precompress(out) {
  return {
    name: 'bay-precompress',
    apply: 'build',
    closeBundle() {
      const walk = (dir) => {
        for (const name of readdirSync(dir)) {
          const file = join(dir, name)
          if (statSync(file).isDirectory()) {
            walk(file)
            continue
          }
          if (name.endsWith('.gz') || !/\.(js|css|html|json|svg|wasm)$/.test(name)) continue
          if (statSync(file).size < 1024) continue
          writeFileSync(file + '.gz', gzipSync(readFileSync(file), { level: 9 }))
        }
      }
      walk(out)
    },
  }
}

export default defineConfig(({ mode }) => {
  const admin = mode === 'admin'
  const out = resolve(admin ? 'dist/admin' : 'dist/game')
  const target = process.env.BAY_DEV_API || 'http://127.0.0.1:8000'
  const root = resolve(admin ? 'apps/admin-web' : 'apps/game-web')
  const proxy = {
    '/api': target,
    '/assets': target,
    '/ws/town/shard-2': {
      target: process.env.BAY_DEV_WS_SHARD2 || 'ws://127.0.0.1:18093',
      ws: true,
    },
    '/ws/town/shard-3': {
      target: process.env.BAY_DEV_WS_SHARD3 || 'ws://127.0.0.1:18103',
      ws: true,
    },
    '/ws': { target: process.env.BAY_DEV_WS || target, ws: true },
  }
  return {
    root,
    cacheDir: resolve('node_modules/.vite', admin ? 'admin' : 'game'),
    base: './',
    envDir: process.cwd(),
    plugins: [react(), precompress(out)],
    server: {
      port: admin ? 5174 : 5173,
      strictPort: true,
      host: '127.0.0.1',
      proxy,
      fs: { allow: [root, resolve('packages'), resolve('node_modules')] },
    },
    preview: { proxy },
    build: {
      outDir: out,
      emptyOutDir: true,
      assetsDir: 'client',
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (id.includes('/node_modules/three/')) return 'three'
            if (id.includes('/node_modules/react-dom/')) return 'react-dom'
            if (id.includes('/node_modules/react/') || id.includes('/node_modules/scheduler/'))
              return 'react'
            if (!id.includes('/node_modules/')) return
            // antd 及其 rc-* 依赖：按 npm 包（antd/es/<组件>、rc-*、@rc-component/*）逐个
            // 拆 chunk。不能把多个组件族随意合并：antd 内部存在循环依赖分量
            // （button/space/form/config-provider/theme/modal/empty/locale/collapse/
            // color-picker/_util），合并任意一侧都会产生循环 chunk 并在运行时白屏
            // （实测 `qe is not a constructor`）。该 SCC 合并进 antd-core，其余按单包。
            const clean = id.replace(/\\/g, '/')
            const ant = clean.match(/node_modules\/antd\/es\/([^/]+)/)
            if (ant) {
              const core = [
                'button',
                'space',
                'form',
                'config-provider',
                'theme',
                'modal',
                'empty',
                'locale',
                'collapse',
                'color-picker',
                '_util',
              ]
              return core.includes(ant[1]) ? 'antd-core' : 'antd-' + ant[1]
            }
            const pkg = clean.match(/node_modules\/(@[^/]+\/[^/]+|[^/]+)/)
            if (!pkg) return
            // 无副作用的重导出小包不单独建 chunk（避免空 chunk 警告）。
            if (['compute-scroll-into-view', 'scroll-into-view-if-needed', 'stylis'].includes(pkg[1]))
              return undefined
            return pkg[1].replace(/^@/, '').replace('/', '-')
          },
        },
      },
    },
  }
})
