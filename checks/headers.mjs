// 8.3：对部署好的 play / admin / assets 三端校验压缩、Vary、缓存头与 404 行为。
// 用法：BAY_URL=http://127.0.0.1:18080 BAY_ADMIN_URL=http://127.0.0.1:18081 BAY_ASSETS_URL=http://127.0.0.1:18084 node checks/headers.mjs
// 或指定线上：BAY_URL=https://aragonworld.online node checks/headers.mjs
import assert from 'node:assert/strict'

const base = (process.env.BAY_URL || 'http://127.0.0.1:18080').replace(/\/$/, '')
const adminBase = (process.env.BAY_ADMIN_URL || base + '/admin').replace(/\/$/, '')
const assetsBase = (process.env.BAY_ASSETS_URL || base).replace(/\/$/, '')

async function head(url, extra = {}) {
  const response = await fetch(url, { method: 'GET', redirect: 'follow', ...extra })
  const encoding = response.headers.get('content-encoding')
  const vary = response.headers.get('vary')
  const cache = response.headers.get('cache-control')
  const body = await response.arrayBuffer()
  return { status: response.status, encoding, vary, cache, body, url }
}
const sizes = (r) => r.body.byteLength

const html = await head(base + '/', { headers: { 'Accept-Encoding': 'gzip' } })
assert.equal(html.status, 200, '首页 HTML 应 200')
assert.match(html.cache || '', /no-cache/, '首页 HTML 应 no-cache')
const htmlText = Buffer.from(html.body).toString('utf8')
const jsPath = [...htmlText.matchAll(/(?:src|href)="([^"]+\.js)"/g)].map((m) => m[1])[0]
assert.ok(jsPath, '首页应引用入口 JS')

const gameJs = await head(new URL(jsPath, base + '/').href, { headers: { 'Accept-Encoding': 'gzip' } })
assert.equal(gameJs.status, 200, '游戏端 JS 应 200')
assert.ok(['gzip', 'br'].includes(gameJs.encoding), '游戏端 JS 缺少 Content-Encoding: ' + gameJs.encoding)
assert.match(gameJs.vary || '', /accept-encoding/i, '游戏端 JS 缺少 Vary: Accept-Encoding')
assert.match(gameJs.cache || '', /max-age=31536000/, '游戏端 JS 应一年缓存')
assert.match(gameJs.cache || '', /immutable/, '游戏端 JS 应 immutable')

const adminHtml = await head(adminBase + '/', { headers: { 'Accept-Encoding': 'gzip' } })
assert.equal(adminHtml.status, 200, '管理端 HTML 应 200')
const adminText = Buffer.from(adminHtml.body).toString('utf8')
const adminJsPath = [...adminText.matchAll(/(?:src|href)="([^"]+\.js)"/g)].map((m) => m[1])[0]
assert.ok(adminJsPath, '管理端首页应引用入口 JS')
const adminJs = await head(new URL(adminJsPath, adminBase + '/').href, {
  headers: { 'Accept-Encoding': 'gzip' },
})
assert.ok(['gzip', 'br'].includes(adminJs.encoding), '管理端 JS 缺少 Content-Encoding: ' + adminJs.encoding)
assert.match(adminJs.cache || '', /immutable/, '管理端 JS 应 immutable')
assert.ok(sizes(adminJs) < 250 * 1024, '管理端入口 JS 应 ≤250 KB')

const manifest = await head(assetsBase + '/assets/manifest.json', {
  headers: { 'Accept-Encoding': 'gzip' },
})
assert.equal(manifest.status, 200, 'manifest.json 应 200')
assert.match(manifest.cache || '', /no-cache/, 'manifest.json 应协商缓存 no-cache')
assert.ok(['gzip', 'br'].includes(manifest.encoding), 'manifest.json 缺少压缩')
const parsed = JSON.parse(Buffer.from(manifest.body).toString('utf8'))
const hashed = Object.values(parsed.assets).find((a) => a.url)
assert.ok(hashed && hashed.url, 'manifest 缺少指纹 url')
const glb = await head(assetsBase + '/' + hashed.url)
assert.equal(glb.status, 200, '带指纹 GLB 应 200')
assert.match(glb.cache || '', /max-age=31536000/, '带指纹 GLB 应一年缓存')
assert.match(glb.cache || '', /immutable/, '带指纹 GLB 应 immutable')
assert.equal(glb.body.byteLength, (await head(assetsBase + '/' + hashed.file)).body.byteLength, '指纹副本内容应与源文件一致')

const missing = await head(new URL('/client/not-exist.js', base + '/').href)
assert.equal(missing.status, 404, '缺失 chunk 应返回 404（不能回退 HTML）')

const api = process.env.BAY_API_URL
if (api) {
  const world = await head(api.replace(/\/$/, '') + '/api/world', { headers: { 'Accept-Encoding': 'gzip' } })
  assert.equal(world.status, 200, '/api/world 应 200')
  if (world.body.byteLength > 1024) {
    assert.ok(['gzip', 'br'].includes(world.encoding), '大于 1 KB 的 API JSON 应由网关 gzip 兜底')
  }
}

console.log('PASS headers: 压缩、Vary、缓存、404 与带指纹 GLB 全部符合预期')
