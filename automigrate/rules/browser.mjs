// Bundle only the locally constructed validation fixture. No training code runs here.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';

const require = createRequire(path.resolve('package.json'));
const {buildSync} = require('esbuild');
const {chromium} = require('playwright-core');
const js = buildSync({
  entryPoints:['main.js'], bundle:true, write:false, platform:'browser'
}).outputFiles[0].text;
const browser = await chromium.launch({channel:'chrome', headless:true});
try {
  const errors = [];
  const snapshots = [];
  for (const name of ['before', 'after']) {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()); });
    await page.setContent('<check-root></check-root>');
    await page.evaluate(value => { window.variant = value; }, name);
    await page.addScriptTag({content:js});
    await page.locator('button').waitFor();
    const states = [];
    for (const visible of [true, false, true]) {
      const host = page.locator('[data-check]');
      await host.waitFor({state:visible ? 'visible' : 'detached'});
      assert.equal(await host.count(), Number(visible));
      if (visible) {
        if (await host.getAttribute('data-check') === 'checkbox') {
          assert.equal(await host.isChecked(), true);
          await host.uncheck();
          assert.equal(await host.isChecked(), false);
        } else assert.equal(await host.innerText(), 'Apricot');
      }
      assert.equal(await page.locator('aside').innerText(), 'Unchanged');
      states.push(await page.locator('check-root').evaluate(root => [
        root.innerText,
        ...[...root.children].map(el => [el.tagName, el.innerText, el.getAttribute('data-check')])
      ]));
      await page.locator('button').click();
    }
    snapshots.push(states);
    await page.close();
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(snapshots[0], snapshots[1]);
  process.stdout.write(JSON.stringify({browser:browser.version(), states:snapshots[0]}));
} finally {
  await browser.close();
}
