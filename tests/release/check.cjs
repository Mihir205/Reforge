const assert = require('node:assert/strict');
const {chromium} = require('playwright-core');
const {buildSync} = require('esbuild');
const {writeFileSync} = require('node:fs');
const {name} = require('./package.json');

async function test() {
  const js = buildSync({entryPoints:['dist/main.js'], bundle:true, write:false, platform:'browser'});
  const browser = await chromium.launch({channel:'chrome', headless:true});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(7000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.setContent('<app-root></app-root>');
    await page.addScriptTag({content:js.outputFiles[0].text});
    const text = () => page.locator('app-root').innerText();
    await page.locator(name === 'forms' ? 'form' : '.heroes button').first().waitFor();
    const before = await text();
    if (name === 'forms') {
      const form = page.locator('form').first();
      assert.equal(await form.locator('option').count(), 4);
      await form.locator('#name').fill('');
      assert.ok(await form.locator('[type=submit]').isDisabled());
      await form.locator('#name').fill('Release Check');
      await form.locator('[type=submit]').click();
      await page.getByText('You submitted the following:').waitFor();
      assert.ok((await text()).includes('Release Check'));
    } else {
      const buttons = page.locator('.heroes button');
      assert.ok(await buttons.count() > 1);
      await buttons.first().click();
      await page.locator('#hero-name').fill('Release Check');
      assert.ok((await text()).includes('RELEASE CHECK Details'));
      assert.equal(await page.locator('.heroes button.selected').count(), 1);
    }
    assert.deepEqual(errors, []);
    writeFileSync('snapshot.json', JSON.stringify({before, after:await text(), chrome:browser.version()}));
  } finally {
    await browser.close();
  }
}
test().catch(e => {console.error(e); process.exitCode=1;});
