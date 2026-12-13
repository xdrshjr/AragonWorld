import {open} from './browser.mjs'
const {browser,page,visit}=await open(1920,1080)
try{
 await visit()
 for(const [what,fn] of [
 ['normal',()=>{}],
 ['static shadows',()=>{bay.renderer.shadowMap.autoUpdate=false}],
 ['disable shadows',()=>{bay.renderer.shadowMap.enabled=false}],
 ['less geometry',()=>{bay.scene.children.find(o=>o.children.length>20).children.forEach(o=>{if(o.isInstancedMesh)o.count=Math.min(o.count,1)})}],
 ['no canvas',()=>{bay.renderer.domElement.style.visibility='hidden'}],
 ['no render',()=>{bay.renderer.render=()=>{}}]
 ]){
  await page.evaluate(fn)
  const fps=await page.evaluate(async()=>{
   const start=performance.now()
   let count=0
   do{await new Promise(requestAnimationFrame);count++}while(performance.now()-start<1700)
   return [count*1000/(performance.now()-start),bay.renderer.info.render.triangles]
  })
  console.log(what,fps)
 }
}finally{await browser.close()}
