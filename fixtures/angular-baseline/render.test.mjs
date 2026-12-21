import 'zone.js/node';
import '@angular/compiler';
import { bootstrapApplication } from '@angular/platform-browser';
import { provideServerRendering, renderApplication } from '@angular/platform-server';
import assert from 'node:assert/strict';
import test from 'node:test';
import { Before, After, Automatic, READY } from './dist/app.js';

async function render(component, ready) {
  const html = await renderApplication(
    context => bootstrapApplication(component, {
      providers: [provideServerRendering(), { provide: READY, useValue: ready }]
    }, context),
    { document: '<app-root></app-root>', url: '/' }
  );
  return html.match(/<app-root[^>]*>([\s\S]*?)<\/app-root>/)[1]
    .replace(/<!--[\s\S]*?-->/g, '').replace(/>\s+</g, '><').trim();
}

for (const ready of [true, false]) {
  test(`legacy and block templates render the same elements when ready=${ready}`, async () => {
    const header = ready ? '<h1>Ready</h1><p>Ada</p><b>Online</b>' : '<i>Waiting</i><i>Waiting</i>';
    const expected = header + '<ul><li>1:2</li></ul><section><span>' +
      (ready ? 'Yes' : 'No') + '</span></section>';
    for (const component of [Before, After, Automatic]) {
      assert.equal(await render(component, ready), expected);
    }
  });
}
