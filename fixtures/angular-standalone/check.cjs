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
                   import {Router} from '@angular/router'; window.Router = Router;`,
        resolveDir: process.cwd()
      },
      bundle: true, write: false, platform: 'browser'
    });
    window.eval(bundle.outputFiles[0].text);
    const root = window.document.querySelector('app-root');
    for (let i = 0; i < 100 && !root.textContent; i++)
      await new Promise(resolve => setTimeout(resolve, 20));
    assert.equal(root.textContent.trim(), 'ChildReforge');
    const router = window.ng.getInjector(root).get(window.Router);
    assert.equal(await router.navigateByUrl('/lazy'), true);
    assert.equal(router.url, '/lazy');
    assert.equal(router.routerState.snapshot.root.firstChild.component.ɵcmp.selectors[0][0], 'app-lazy');
  } finally {
    window.close();
  }
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
