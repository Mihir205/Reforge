import 'zone.js/node';
import '@angular/compiler';
import { bootstrapApplication } from '@angular/platform-browser';
import { provideServerRendering, renderApplication } from '@angular/platform-server';
import assert from 'node:assert/strict';
import test from 'node:test';
import { Catalog } from './dist/catalog/catalog.js';

test('catalog shows only available products in their original order', async () => {
  const html = await renderApplication(
    context => bootstrapApplication(Catalog, { providers: [provideServerRendering()] }, context),
    { document: '<catalog-root></catalog-root>', url: '/' }
  );
  assert.match(html, /<ul aria-label="Catalog">/);
  assert.match(html, /<li>1\. Pen<\/li>/);
  assert.doesNotMatch(html, /Ink/);
});
