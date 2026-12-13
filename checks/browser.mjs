import {chromium} from 'playwright-core'
import {existsSync,readdirSync} from 'node:fs'
const cache=process.env.LOCALAPPDATA+'/ms-playwright'
const alternatives=existsSync(cache)?readdirSync(cache).filter(n=>/^chromium-\d+$/.test(n)).reverse().map(n=>cache+'/'+n+'/chrome-win64/chrome.exe'):[]
const executablePath=[process.env.CHROME,chromium.executablePath(),...alternatives,'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(v=>v&&existsSync(v))
export async function open(width=1280,height=800){
 const browser=await chromium.launch({executablePath,headless:true,args:['--enable-gpu','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--use-angle=d3d11']})
 const page=await browser.newPage({viewport:{width,height}})
 const errors=[]
 page.on('pageerror',e=>{errors.push(String(e));console.log(e)})
 page.on('console',m=>{if(m.type()==='error'||m.type()==='warning')console.log(m.text().slice(0,400))})
 async function visit(q=''){
   await page.goto((process.env.BAY_URL||'http://127.0.0.1:5173/')+q)
   await page.waitForFunction(()=>window.bay?.state?.ready,null,{timeout:30000})
   await page.waitForTimeout(600)
 }
 return {browser,page,visit,errors}
}
