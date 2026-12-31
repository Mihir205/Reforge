import {createRequire} from 'node:module';
import {readFileSync,realpathSync} from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';

const require=createRequire(import.meta.url);
const {chromium}=require(require.resolve('playwright-core',{paths:[process.argv[2]]}));
const plan=JSON.parse(readFileSync(0,'utf8'));
const root=realpathSync(process.argv[3]);
const origin='https://reforge.invalid';
const hash=value=>createHash('sha256').update(value).digest('hex');
const mime=new Map(Object.entries({
  '.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.html':'text/html',
  '.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg',
  '.webp':'image/webp','.ico':'image/x-icon','.json':'application/json','.woff2':'font/woff2'
}));
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true,
  args:['--disable-partial-raster','--disable-gpu-rasterization','--disable-gpu']});
try {
  const ctx=await browser.newContext({viewport:{width:plan.width,height:800},
    serviceWorkers:'block',offline:true,locale:'en-US',timezoneId:'UTC'});
  const errors=[];
  await ctx.route('**/*',async route=>{
    const req=route.request();
    const url=new URL(req.url());
    if (url.origin!==origin) {
      if (plan.placeholder_assets && req.resourceType()==='image')
        return route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'});
      if (plan.placeholder_assets && req.resourceType()==='stylesheet')
        return route.fulfill({contentType:'text/css',body:''});
      errors.push('Unexpected remote resource: '+req.resourceType());
      return route.abort();
    }
    try {
      const file=realpathSync(path.join(root,url.pathname==='/'?'index.html':decodeURIComponent(url.pathname)));
      if (!file.startsWith(root+path.sep) || !mime.has(path.extname(file))) throw Error();
      return route.fulfill({contentType:mime.get(path.extname(file)),body:readFileSync(file)});
    } catch {
      errors.push('Unavailable built asset: '+url.pathname);
      return route.abort();
    }
  });
  const page=await ctx.newPage();
  page.setDefaultTimeout(6000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error') errors.push(m.text());});
  page.on('popup',p=>{errors.push('Unexpected popup'); void p.close();});
  await page.goto(origin+'/');
  await page.addStyleTag({content:'*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}'});
  const states=[];
  async function snapshot(){
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
    const visual=hash(await page.screenshot({animations:'disabled',caret:'hide',timeout:6000}));
    const state=await page.evaluate(()=>[location.pathname,location.search,location.hash,document.title,
      document.body.innerText,Array.from(document.querySelectorAll('input,select,textarea,button,a'),el=>
        [el.tagName,el.value,el.checked,el.disabled,el.getAttribute('href'),el.getAttribute('aria-expanded')])]);
    if(errors.length) throw Error(errors.join('; ').slice(0,500));
    states.push({page:hash(JSON.stringify(state)),visual});
  }
  await page.locator(plan.ready).waitFor({state:'visible'});
  await snapshot();
  for(const step of plan.steps){
    const el=page.locator(step.selector);
    if(step.action==='fill') await el.fill(step.value);
    else if(step.action==='click') await el.click();
    else if(step.action==='hover') await el.hover();
    else await el.waitFor({state:'visible'});
    await snapshot();
  }
  process.stdout.write(JSON.stringify({chrome:browser.version(),states}));
} finally {await browser.close();}
