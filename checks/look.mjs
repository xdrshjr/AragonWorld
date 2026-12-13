import {open} from './browser.mjs'
const {browser,page,visit}=await open(1100,700)
try{
 await visit()
 for(const id of ['town','avatar','Coco','library']){
   await page.click(id==='Coco'?'[data-actor=Coco]':'#'+id)
   await page.waitForTimeout(360)
   await page.screenshot({path:'checks/'+id+'.jpg',quality:91})
 }
 console.log(await page.evaluate(()=>bay.results))
}finally{await browser.close()}
