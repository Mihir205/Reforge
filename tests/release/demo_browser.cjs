const {chromium} = require('playwright-core');
const {buildSync} = require('esbuild');
const assert = require('node:assert/strict');
const names = require('./selectors.json');

async function run() {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const snapshots = {};
    for (const side of ['before','after']) {
      const js = buildSync({stdin:{contents:"import '@angular/compiler'; import './"+side+"/out/main.js';",
        resolveDir:process.cwd()},bundle:true,write:false,
        platform:'browser'}).outputFiles[0].text;
      const page = await browser.newPage({offline:true,serviceWorkers:'block'});
      await page.route('**/*', route => route.request().resourceType()==='image'
        ? route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg"/>'})
        : route.abort());
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('console', msg => { if(msg.type()==='error') errors.push(msg.text()); });
      await page.setContent(names.map(n => '<'+n+'></'+n+'>').join(''));
      await page.addScriptTag({content:js});
      await page.waitForFunction(() => window.ready,{},{timeout:12000}).catch(() => {
        throw Error('Bootstrap failed: '+errors.join(','));
      });
      const states = await page.evaluate(names => names.map(name => {
        const root = document.querySelector(name);
        const elements = [...root.querySelectorAll('*')];
        return {name,text:root.innerText,structure:elements.map(e=>[e.tagName,e.value,e.checked,e.disabled])};
      }),names);
      page.setDefaultTimeout(4000);
      await page.locator('ngbd-toast-closeable button').click();
      await page.locator('ngbd-toast-closeable p').waitFor();
      assert.equal(await page.locator('ngbd-toast-closeable ngb-toast').count(),0);
      await page.locator('ngbd-toast-inline button').click();
      await page.locator('ngbd-toast-inline ngb-toast').nth(1).waitFor({state:'detached'});
      assert.equal(await page.locator('ngbd-toast-inline ngb-toast').count(),1);
      await page.locator('ngbd-rating-form').getByText('Clear',{exact:true}).click();
      await page.locator('ngbd-rating-form .text-danger').waitFor();
      assert.deepEqual(errors,[]);
      for (const item of states) {
        assert.ok(item.structure.length, item.name);
        if (side==='before') snapshots[item.name]=item;
        else assert.deepEqual(item,snapshots[item.name]);
      }
      await page.close();
    }
    console.log(JSON.stringify({chrome:browser.version(),matching: Object.keys(snapshots),
      interactions:['toast-closeable','toast-inline','rating-form']}));
  } finally {await browser.close();}
}
run().catch(err => {console.error(err); process.exitCode=1;});
