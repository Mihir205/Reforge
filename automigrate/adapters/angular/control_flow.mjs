// Keep all source-span arithmetic in JS: Angular offsets count UTF-16 code units.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const compiler = require.resolve('@angular/compiler', {paths: [process.argv[2]]});
const {HtmlParser, parseTemplate} = await import(pathToFileURL(compiler));
const request = JSON.parse(readFileSync(0, 'utf8'));
const {pattern, conditional} = request;

function transform(source) {
const parsed = parseTemplate(source, 'template.html');
const html = new HtmlParser().parse(source, 'template.html');
const bindings = new Map();
const matches = [];
const edits = [];
const applied = [];
const skipped = [];
const handled = new Set();
let conditionalBlocks = 0;

function index(nodes) {
  for (const node of nodes) {
    if (node.branches && node.sourceSpan.toString().startsWith('@if')) conditionalBlocks++;
    if (node.templateAttrs?.length) bindings.set(node.sourceSpan.start.offset, node);
    for (const key of ['children', 'branches', 'cases']) {
      if (node[key]) index(node[key]);
    }
    if (node.empty) index([node.empty]);
  }
}

function record(attr, id, reason = '') {
  const pos = attr.sourceSpan.start;
  matches.push({
    pattern_id: id, line: pos.line + 1, column: pos.col + 1,
    snippet: attr.sourceSpan.toString(), reason,
    classification: reason ? 'ambiguous' : 'deterministic',
    complexity: reason ? 'ambiguous' : 'simple'
  });
  if (reason) skipped.push(id);
  if (reason || (pattern && pattern !== id)) return false;
  applied.push(id);
  return true;
}

function remove(attr) {
  const {start, end} = attr.sourceSpan;
  const pad = source[start.offset - 1] === ' ' ? 1 : 0;
  edits.push([start.offset - pad, end.offset, '']);
}

function wrap(node, attr, header, tail = '') {
  remove(attr);
  edits.push([node.sourceSpan.start.offset, node.sourceSpan.start.offset, header + ' { ']);
  const end = node.sourceSpan.end.offset;
  edits.push([end, end, ' }' + tail]);
}

function hasBoundary(node) {
  return node.endSourceSpan || /^(area|base|br|col|embed|hr|img|input|link|meta|param|source|track|wbr)$/.test(node.name);
}

function structural(node, attr, siblings) {
  const template = bindings.get(node.sourceSpan.start.offset);
  const values = new Map(template?.templateAttrs.map(a => [a.name, a.value?.source]));
  const vars = template?.variables ?? [];
  if (conditional) {
    if (attr.name !== '*ngIf' || (conditional.host !== '*' && conditional.host !== node.name) ||
        conditional.alias !== Boolean(vars.length)) return;
    if (values.has('ngIfElse') || !node.endSourceSpan ||
        (vars.length && (!/^[A-Za-z_]\w*$/.test(vars[0].name) ||
          !attr.value.trim().endsWith('as ' + vars[0].name) ||
          /(?:\s#|\sref-|@let\s|<ng-template\b)/i.test(node.sourceSpan.toString())))) {
      return record(attr, 'unsupported_binding', 'Conditional requires manual scope review');
    }
  }
  if (!template || !hasBoundary(node) || node.name === 'ng-template' ||
      /&(?:#\d+|#x[\da-f]+|\w+);/i.test(attr.value)) {
    return record(attr, 'unsupported_binding', 'Unsupported structural binding');
  }
  if (attr.name === '*ngIf') {
    const expr = values.get('ngIf');
    if (/\|\s*async\b/.test(expr)) return record(attr, 'ngif_async_pipe', 'Async alias needs review');
    if (!expr || vars.length > 1 || vars.some(v => v.value !== 'ngIf') ||
        [...values.keys()].some(k => !['ngIf', 'ngIfElse'].includes(k))) {
      return record(attr, 'ngif_then_else', 'Unsupported conditional syntax');
    }
    const alias = vars.length ? '; as ' + vars[0].name : '';
    const fallback = values.get('ngIfElse');
    if (values.has('ngIfElse')) {
      const refs = siblings.filter(n => n.name === 'ng-template' &&
        n.attrs.length === 1 && n.attrs[0].name === '#' + fallback);
      const ref = refs[0];
      // Keep the fallback in its original parent scope. Never inline other directives.
      const body = ref?.endSourceSpan && source.slice(ref.startSourceSpan.end.offset, ref.endSourceSpan.start.offset);
      if (!ref?.endSourceSpan || refs.length !== 1 || !/^\w+$/.test(fallback) ||
          source.split(fallback).length !== 3 || /[*[\]()#@]|\b(?:ref-|let-|ng-template)/.test(body) ||
          /[{}]/.test(body.replace(/\{\{\s*[\w$]+(?:\??\.[\w$]+)*\s*\}\}/g, ''))) {
        return record(attr, 'ngif_else', 'Shared or unresolved template reference: ' + fallback);
      }
      if (record(attr, 'ngif_else')) {
        const content = body.startsWith('<') && body.endsWith('>') ? ' ' + body + ' ' : body;
        wrap(node, attr, '@if (' + expr + alias + ')', ' @else {' + content + '}');
        edits.push([ref.sourceSpan.start.offset, ref.sourceSpan.end.offset, '']);
      }
      return;
    }
    if (record(attr, 'ngif_simple')) wrap(node, attr, '@if (' + expr + alias + ')');
  } else if (attr.name === '*ngFor') {
    const item = vars.find(v => v.value === '$implicit')?.name;
    const items = values.get('ngForOf');
    const track = values.get('ngForTrackBy');
    const locals = vars.filter(v => v.value !== '$implicit');
    if (!item || !items || vars.length !== locals.length + 1 ||
        [...values.keys()].some(k => !['ngFor', 'ngForOf', 'ngForTrackBy'].includes(k)) ||
        (track && !/^[\w$]+$/.test(track)) ||
        locals.some(v => !['index','first','last','even','odd','count'].includes(v.value))) {
      return record(attr, 'ngfor_complex', 'Unsupported iteration binding');
    }
    const id = track || locals.length ? 'ngfor_trackby' : 'ngfor_simple';
    const key = track ? track + '($index, ' + item + ')' : item;
    const aliases = locals.map(v => '; let ' + v.name + ' = $' + v.value).join('');
    if (record(attr, id)) wrap(node, attr, '@for (' + item + ' of ' + items + '; track ' + key + aliases + ')');
  } else if (!handled.has(attr)) {
    record(attr, 'ngswitch', 'Unresolved switch branch');
  }
}

function switchBlock(node, attr) {
  const branches = [];
  const seen = new Set();
  for (const child of node.children) {
    if (!child.name && !child.children && !child.value?.trim()) continue;
    const branch = child.attrs?.find(a => ['*ngSwitchCase', '*ngSwitchDefault'].includes(a.name));
    if (!branch || !child.name || !hasBoundary(child) || child.name === 'ng-template') {
      return record(attr, 'ngswitch', 'Mixed switch content');
    }
    const value = branch.name === '*ngSwitchDefault' ? null : branch.value.trim();
    if (seen.has(value) || seen.has(null) ||
        (value !== null && !/^(?:true|false|null|0|[1-9]\d*|'[^'\\]*')$/.test(value))) {
      return record(attr, 'ngswitch', 'Duplicate, dynamic or unordered switch cases');
    }
    seen.add(value);
    handled.add(branch);
    branches.push([child, branch, value]);
  }
  if (!branches.length || !node.endSourceSpan) return record(attr, 'ngswitch', 'Incomplete switch');
  if (!record(attr, 'ngswitch')) return;
  remove(attr);
  const start = node.startSourceSpan.end.offset;
  const end = node.endSourceSpan.start.offset;
  edits.push([start, start, '@switch (' + attr.value + ') { ']);
  for (const [child, branch, value] of branches) {
    wrap(child, branch, value === null ? '@default' : '@case (' + value + ')');
  }
  edits.push([end, end, ' }']);
}

function visit(nodes) {
  for (const node of nodes) {
    for (const attr of node.attrs ?? []) {
      if (conditional && attr.name !== '*ngIf') continue;
      if (attr.name === '[ngSwitch]') switchBlock(node, attr);
      else if (/^\*ng(?:If|For|SwitchCase|SwitchDefault)$/.test(attr.name)) structural(node, attr, nodes);
      else if (/^\[ng(?:If|ForOf|SwitchCase)\]$/.test(attr.name)) record(attr, 'explicit_template', 'Explicit binding');
    }
    if (node.children) visit(node.children);
  }
}

let output = source;
let errors = [...(parsed.errors ?? []), ...html.errors];
if (conditional && /<script\b|\son\w+\s*=|javascript\s*:/i.test(source)) {
  return {matches, skipped:['unsafe_template'], applied:[], output:source};
}
if (!errors.length) {
  index(parsed.nodes);
  visit(html.rootNodes);
  if (!skipped.length) {
    // Preserve insertion order when multiple blocks share an offset.
    let cursor = 0;
    output = '';
    for (const [start, end, text] of edits.sort((a,b) => a[0] - b[0])) {
      output += source.slice(cursor, start) + text;
      cursor = end;
    }
    output += source.slice(cursor);
    errors = parseTemplate(output, 'candidate.html').errors ?? [];
  }
}
if (errors.length && /ngIf|ngFor|ngSwitch/.test(source)) {
  record({sourceSpan: errors[0].span}, 'invalid_template', errors[0].msg);
}
return {matches, skipped, conditionalBlocks,
  parseErrors: (parsed.errors ?? []).map(error => error.msg), applied: skipped.length ? [] : applied,
  output: skipped.length ? source : output};
}

let result;
if (request.previews) {
  const {inlineTemplates} = await import('./inline.mjs');
  result = request.previews.map(({source, inline}) =>
    inline ? inlineTemplates(source, transform) : transform(source));
} else if (request.batch || request.inline) {
  const {inlineTemplates} = await import('./inline.mjs');
  result = request.batch ? request.batch.map(source => {
    const {matches, external} = inlineTemplates(source, transform);
    return {matches, external};
  }) : inlineTemplates(request.source, transform);
} else {
  result = transform(request.source);
}
console.log(JSON.stringify(result));
