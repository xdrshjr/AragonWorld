import { validateBytes } from 'gltf-validator'
import fs from 'node:fs'
const manifest = JSON.parse(fs.readFileSync('assets/manifest.json'))
const { assets, wardrobe } = manifest
let errors = 0,
  warnings = 0
const examples = new Map()
// v2（P1-11）：源文件仍全部校验；带指纹的 url 副本仅在磁盘存在时校验，
// 指纹副本的完备性由 checks/fingerprint.mjs 与 scripts/fingerprint.py --check 承担。
const targets = [...Object.values(assets).map((a) => a.file), wardrobe]
for (const a of Object.values(assets)) if (a.url && fs.existsSync(a.url)) targets.push(a.url)
const extras = [manifest.wardrobe_url, manifest.interior?.harbor?.url]
for (const url of extras) if (url && fs.existsSync(url)) targets.push(url)
for (const p of targets) {
  const result = await validateBytes(new Uint8Array(fs.readFileSync(p)))
  errors += result.issues.numErrors
  warnings += result.issues.numWarnings
  for (const issue of result.issues.messages)
    if (issue.severity < 2) examples.set(issue.code, [p, issue])
}
console.log({ errors, warnings }, [...examples.values()])
if (errors) process.exitCode = 1
