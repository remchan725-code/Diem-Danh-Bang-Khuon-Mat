import {chromium} from '@playwright/test'
import {createServer} from 'vite'
import assert from 'node:assert/strict'
const server=await createServer({envDir:false,define:{'import.meta.env.VITE_SUPABASE_URL':'""','import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY':'""'},server:{host:'127.0.0.1'}})
await server.listen()
let browser
try{
 browser=await chromium.launch({channel:'msedge'})
 for(const width of [1366,375]){
 const page=await browser.newPage({viewport:{width,height:800}})
 page.setDefaultTimeout(8000)
 page.on('pageerror',console.error)
 await page.goto(server.resolvedUrls.local[0])
 await page.waitForSelector('tbody tr')
 assert.equal(await page.locator('tbody tr').count(),10)
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 await page.click('[data-filter=vang]')
 assert.equal(await page.locator('tbody tr').count(),1)
 await page.click('[data-id]')
 assert.equal(await page.locator('option:disabled').count(),2)
 await page.keyboard.press('Escape')
 await page.click('[data-filter=tre]')
 await page.click('[data-id]')
 await page.selectOption('dialog select','co_mat')
 await page.fill('[name=reason]','QA')
 await page.click('.primary')
 await page.waitForSelector('dialog',{state:'hidden'})
 assert.equal(await page.locator('[data-filter=tre] em').textContent(),'0')
 await page.selectOption('#sessions','203')
 await page.click('#move')
 await page.fill('[name=gio_ket_thuc]','06:00')
 await page.fill('[name=reason]','QA')
 await page.click('.primary')
 await page.waitForSelector('small')
 await page.fill('[name=gio_ket_thuc]','16:45')
 await page.click('.primary')
 await page.waitForSelector('dialog',{state:'hidden'})
 assert.match(await page.locator('#sessions option:checked').textContent(),/16:45/)
 console.log(width,'OK')
 }
}finally{await browser?.close();await server.close()}

