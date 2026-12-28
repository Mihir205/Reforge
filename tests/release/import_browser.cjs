const path = require('node:path');
const {createRequire} = require('node:module');
const assert = require('node:assert/strict');
const [root, work] = process.argv.slice(2);
const load = createRequire(path.resolve(root, 'package.json'));
const {chromium} = load('playwright-core');
const {buildSync} = load('esbuild');

async function compare() {
  const browser = await chromium.launch({channel:'chrome', headless:true});
  try {
    for (const name of ['react','vue','preact','react-group','vue-group','preact-group']) {
      for (const side of ['before','after']) {
        const js = buildSync({
          entryPoints:[path.join(work,side,name+'.js')], bundle:true, write:false,
          platform:'browser', define:{'process.env.NODE_ENV':'"development"'}
        }).outputFiles[0].text;
        const page = await browser.newPage();
        const errors = [];
        page.on('pageerror', err => errors.push(err.message));
        await page.addScriptTag({content:js});
        assert.deepEqual(errors, [], name+' '+side+': '+errors.join(','));
        assert.equal(await page.evaluate(() => window.result), 42);
        await page.close();
      }
    }
  } finally { await browser.close(); }
}
compare().catch(e => {console.error(e); process.exitCode=1;});
