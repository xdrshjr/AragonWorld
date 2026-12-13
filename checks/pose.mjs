import {open} from './browser.mjs'
const {browser,page,visit}=await open(900,675)
try{
 await visit()
 await page.click('#avatar')
 for(const [id,clip,t] of [['Kai','Wave',.92],['Mia','Run',.27],['Pip','Walk',.27]]){
   await page.click('[data-actor='+id+']')
   await page.click('[data-clip='+clip+']')
   await page.evaluate(t=>{bay.previewMixer.timeScale=1;bay.previewMixer.setTime(t);bay.previewMixer.timeScale=0},t)
   await page.waitForTimeout(140)
   await page.screenshot({path:'checks/'+id+'.jpg',quality:90})
 }
}finally{await browser.close()}
