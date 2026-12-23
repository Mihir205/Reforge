const assert = require('node:assert/strict');
const {JSDOM} = require('jsdom');
const {buildSync} = require('esbuild');

async function verify() {
  const {window} = new JSDOM('<base href="/"><app-root></app-root>', {
    url: 'http://localhost/', runScripts: 'outside-only'
  });
  try {
    const bundle = buildSync({
      stdin: {
        contents: `import 'zone.js'; import '@angular/compiler'; import './dist/main.js';
                   import {Router} from '@angular/router';
                   import {HttpClient} from '@angular/common/http';
                   import {firstValueFrom} from 'rxjs';
                   Object.assign(window, {Router, HttpClient, firstValueFrom});`,
        resolveDir: process.cwd()
      },
      bundle: true, write: false, platform: 'browser'
    });
    window.eval(bundle.outputFiles[0].text);
    const root = window.document.querySelector('app-root');
    const wait = () => new Promise(resolve => setTimeout(resolve, 30));
    await wait();
    const button = root.querySelector('button');
    assert.equal(button.textContent.trim(), 'Hello local');
    for (const count of [1, 2]) {
      button.click();
      await wait();
      assert.equal(root.querySelector('span').textContent, String(count));
    }
    const injector = window.ng.getInjector(root);
    const router = injector.get(window.Router);
    assert.equal(await router.navigateByUrl('/child'), true);
    assert.equal(router.url, '/child');
    assert.equal(await window.firstValueFrom(injector.get(window.HttpClient).get('/test')), 'intercepted');
  } finally {
    window.close();
  }
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
