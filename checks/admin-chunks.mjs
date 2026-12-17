// A3/A4/A9：静态扫描 dist/admin 产物，校验拆包门槛、预压缩产物与文件行数阈值。
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

const dir = 'dist/admin/client'
assert.ok(fs.existsSync(dir), '缺少 dist/admin/client，请先运行 npm run build:admin')
const files = fs.readdirSync(dir)
const js = files.filter((f) => f.endsWith('.js') && !f.endsWith('.js.gz'))
const sizes = js.map((name) => ({ name, size: fs.statSync(path.join(dir, name)).size }))
const largest = sizes.sort((a, b) => b.size - a.size)[0]
assert.ok(largest.size < 350 * 1024, '存在 ≥350 KB 的单文件 JS: ' + largest.name + ' ' + largest.size)

const entry = sizes.find((f) => f.name.startsWith('index-') && f.size > 4096)
assert.ok(entry && entry.size <= 250 * 1024, '入口 JS 应 ≤250 KB，实际 ' + (entry?.size ?? 0))

const tabs = ['Accounts', 'Logs', 'Life', 'Reports', 'EconomyPanel', 'Agents', 'Npcs']
const lazyChunks = tabs.filter((tab) => js.some((name) => name.startsWith(tab + '-')))
assert.ok(lazyChunks.length >= 6, '页签级 lazy chunk 不足 6 个: ' + lazyChunks.join(','))

const texts = files.filter((f) => /\.(js|css|html)$/.test(f) && fs.statSync(path.join(dir, f)).size >= 1024)
for (const name of texts) {
  const gz = path.join(dir, name + '.gz')
  assert.ok(fs.existsSync(gz), '缺少预压缩产物: ' + name + '.gz')
  assert.ok(fs.statSync(gz).size < fs.statSync(path.join(dir, name)).size, name + '.gz 未变小')
}

const limits = [
  'apps/game-web/src/engine.ts',
  'apps/game-web/src/assets.ts',
  'apps/game-web/src/load.ts',
  'apps/game-web/src/Loading.tsx',
  'apps/game-web/src/geometry.ts',
  'apps/admin-web/src/main.tsx',
  'apps/admin-web/src/lazy.ts',
  'apps/admin-web/src/Presence.tsx',
  'apps/admin-web/src/Accounts.tsx',
  'apps/admin-web/src/Life.tsx',
  'apps/admin-web/src/Reports.tsx',
  'apps/admin-web/src/Logs.tsx',
]
for (const file of limits) {
  const count = fs.readFileSync(file, 'utf8').split(/\r?\n/).length
  assert.ok(count <= 800, `${file} 行数 ${count} 超过 800 上限`)
}

console.log(
  `PASS admin chunks: 最大 JS ${Math.round(largest.size / 1024)} KB（${largest.name}），` +
    `入口 ${Math.round(entry.size / 1024)} KB，页签 chunk ${lazyChunks.length} 个，.gz 产物齐全，行数阈值通过`,
)
