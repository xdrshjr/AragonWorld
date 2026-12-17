import assert from 'node:assert/strict'
import fs from 'node:fs'
import {open} from './browser.mjs'
import './validate.mjs'
const read=p=>JSON.parse(fs.readFileSync(p))
const {assets}=read('assets/manifest.json')
const {instances}=read('scenes/breeze_bay.json')
assert.equal(Object.keys(assets).length,47)
for(const a of Object.values(assets)){
  const limit=({characters:10000,buildings:20000,props:2000,roads:1000})[a.type]
  assert(a.triangles<=limit,a.id)
}
const tiles=instances.filter(i=>assets[i.id].type==='roads')
assert.equal(new Set(tiles.map(t=>t.position.join())).size,30)
const ports=({id,yaw})=>assets[id].links.map(k=>('ENWS'.indexOf(k)+yaw/90+4)%4)
for(const tile of tiles.filter(t=>assets[t.id].surface==='road'))for(const dir of ports(tile)){
 const [x,,z]=tile.position
 const near=tiles.find(t=>t.position[0]===x+[10,0,-10,0][dir]&&t.position[2]===z+[0,-10,0,10][dir])
 assert(near&&assets[near.id].surface==='road'&&ports(near).includes((dir+2)%4),'disconnected '+tile.position)
}
const lines=fs.readFileSync('apps/game-web/src/engine.ts','utf8').split(/\r?\n/).length
assert(lines<=800,'engine.ts 行数 '+lines+' 超过 800 上限')
const {browser,page,visit,errors}=await open(1920,1080)
try{
 await visit()
 // 就绪时 loaded 先到 48（Harbor 室内模型在 ready 后后台加载），随后补到 49。
 await page.waitForFunction(()=>bay.state.loaded===49,null,{timeout:30000})
 await page.evaluate(async()=>{
   bay.results.splice(0)
   while(bay.results.length<7)await new Promise(requestAnimationFrame)
 })
 const info=await page.evaluate(()=>{
   const gl=bay.renderer.getContext(),ext=gl.getExtension('WEBGL_debug_renderer_info')
   return {gpu:ext&&gl.getParameter(ext.UNMASKED_RENDERER_WEBGL),fps:bay.results.slice(1),width:gl.drawingBufferWidth,height:gl.drawingBufferHeight,drawCalls:bay.renderer.info.render.calls,triangles:bay.renderer.info.render.triangles}
 })
 info.orbit=await page.evaluate(async()=>{
   bay.results.splice(0)
   bay.controls.autoRotateSpeed=3
   bay.controls.autoRotate=true
   while(bay.results.length<6)await new Promise(requestAnimationFrame)
   bay.controls.autoRotate=false
   return {fps:bay.results.slice(1),drawCalls:bay.renderer.info.render.calls,triangles:bay.renderer.info.render.triangles}
 })
 console.log(info)
 fs.writeFileSync(process.env.BAY_URL?'checks/performance-build.json':'checks/performance.json',JSON.stringify(info,null,2))
 await page.click('#plus')
 assert((await page.evaluate(()=>bay.controls.object.zoom))>1)
 await page.click('#home')
 await page.click('#avatar')
 for(const id of ['Leo','Mia','Kai','Mochi','Coco','Pip']){
   await page.click('[data-actor='+id+']')
   assert.equal(await page.evaluate(()=>bay.state.currentId),id)
   const r=await page.evaluate(id=>{
     const glb=bay.files[id]
     return glb.animations.map(a=>[a.name,a.duration])
   },id)
   assert.deepEqual(r.map(a=>a[0]),['Idle','Walk','Run','Wave'])
   assert(r.every((a,i)=>Math.abs(a[1]-[3,1,.7,2][i])<.001))
 }
 await page.click('[data-actor=Leo]')
 for(const [key,count] of Object.entries({hair:6,eyes:3,mouth:3,top:6,bottom:4,shoe:3,extra:5})){
   for(let j=0;j<count;j++){
     await page.selectOption('#'+key,String(j))
     assert(await page.evaluate(k=>bay.models[k].mesh.visible,key+'_'+j))
   }
 }
 await page.selectOption('#skinTone','814d3a')
 assert.equal(await page.evaluate(()=>bay.state.outfit.skin),'814d3a')
 const [download]=await Promise.all([page.waitForEvent('download'),page.click('[data-export=save]')])
 assert.equal(read(await download.path()).style.skin,'814d3a')
 for(const clip of ['Idle','Walk','Run','Wave']){
   await page.click('[data-clip='+clip+']')
   const diff=await page.evaluate(()=>{
     const mx=bay.previewMixer
     const pose=()=>bay.models.top_5.mesh.skeleton.bones.map(b=>b.quaternion.toArray()).flat()
     mx.setTime(0)
     const p=pose()
     mx.setTime(.213)
     return Math.max(...pose().map((v,j)=>Math.abs(v-p[j])))
   })
   assert(diff>.00001,clip+' is static')
 }
 await page.waitForFunction(()=>bay.state.clip==='Idle')
 await page.click('#library')
 for(const category of ['buildings','roads','props']){
   await page.click('[data-category='+category+']')
   for(const a of Object.values(assets).filter(v=>v.type===category)){
     await page.selectOption('#asset',a.id)
     assert(await page.evaluate(id=>bay.display.children[0]===bay.files[id].scene,a.id))
   }
 }
 await page.setViewportSize({width:390,height:844})
 await page.click('#avatar')
 await page.click('[data-actor=Pip]')
 await page.click('#town')
 assert.deepEqual(errors,[])
 console.log('PASS scene links, presets, all clothing slots, animation poses, entire library and mobile controls')
}finally{await browser.close()}
