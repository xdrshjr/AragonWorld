import {open} from './browser.mjs'
const {browser,page,visit}=await open(1920,1080)
try{
 for(const [id,height] of Object.entries({street:1080,town:1260,characters:830,buildings:1210,roads:1320,props:1220})){
   await page.setViewportSize({width:1920,height})
   await visit(id==='street'?'':'?sheet='+id)
   if(id==='street'){
     await page.locator('header,footer').evaluateAll(items=>items.forEach(el=>el.hidden=true))
     await page.evaluate(()=>bay.frame([0,2.49,-5.61],[.41,.685,1],18.48,38))
     await page.waitForTimeout(420)
   }
   await page.screenshot({path:'renders/'+id+'.png'})
   console.log('Captured',id)
 }
}finally{await browser.close()}
