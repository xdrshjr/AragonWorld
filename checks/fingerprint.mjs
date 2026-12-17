// A1：校验 49 个 GLB 的内容指纹、manifest v2 字段与磁盘副本一致性。
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { createHash } from 'node:crypto'

const manifest = JSON.parse(fs.readFileSync('assets/manifest.json', 'utf8'))
const sha8 = (file) => createHash('sha256').update(fs.readFileSync(file)).digest('hex').slice(0, 8)
assert.equal(manifest.fingerprint, 'sha256-8')
assert.ok(manifest.wardrobe_url, '缺少 wardrobe_url')
assert.ok(manifest.interior?.harbor?.url, '缺少 interior.harbor.url')
assert.ok(manifest.interior?.harbor?.hash, '缺少 interior.harbor.hash')

const entries = [
  ...Object.values(manifest.assets).map((a) => ({
    name: a.id,
    file: a.file,
    hash: a.hash,
    url: a.url,
  })),
  { name: 'wardrobe', file: manifest.wardrobe, hash: sha8(manifest.wardrobe), url: manifest.wardrobe_url },
  {
    name: 'harbor',
    file: manifest.interior.harbor.file,
    hash: manifest.interior.harbor.hash,
    url: manifest.interior.harbor.url,
  },
]
assert.equal(entries.length, 49)
for (const { name, file, hash, url } of entries) {
  assert.ok(fs.existsSync(file), '源文件缺失: ' + file)
  assert.ok(hash && /^[0-9a-f]{8}$/.test(hash), name + ' 指纹格式错误')
  assert.ok(url && url.endsWith('.' + hash + '.glb'), name + ' url 与 hash 不一致: ' + url)
  assert.ok(fs.existsSync(url), '指纹副本缺失: ' + url)
  assert.equal(sha8(url), hash, name + ' 指纹副本内容不匹配')
  assert.equal(sha8(file), hash, name + ' 源文件指纹不匹配')
  assert.ok(url !== file, name + ' url 不应等于源文件')
}
console.log('PASS fingerprint: 49 GLB 指纹、副本与 manifest v2 字段一致')
