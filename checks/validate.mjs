import {validateBytes} from 'gltf-validator'
import fs from 'node:fs'
const {assets,wardrobe}=JSON.parse(fs.readFileSync('assets/manifest.json'))
let errors=0,warnings=0
const examples=new Map()
for (const p of [...Object.values(assets).map(a=>a.file),wardrobe]){
 const result=await validateBytes(new Uint8Array(fs.readFileSync(p)))
 errors+=result.issues.numErrors;warnings+=result.issues.numWarnings
 for(const issue of result.issues.messages)if(issue.severity<2)examples.set(issue.code,[p,issue])
}
console.log({errors,warnings},[...examples.values()])
if(errors)process.exitCode=1
