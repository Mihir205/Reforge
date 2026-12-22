// Compare a single structural directive with a single Angular block.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const compiler = require.resolve('@angular/compiler', {paths: [process.argv[2]]});
const {HtmlParser, parseTemplate} = await import(pathToFileURL(compiler));

function compare({before, after}) {
  const source = before.trim();
  const target = after.trim();
  if (!source || /<script\b|\son\w+\s*=|javascript\s*:/i.test(source + target)) {
    throw Error('Expected inert template examples');
  }
  const tree = parseTemplate(source, 'before.html');
  const html = new HtmlParser().parse(source, 'before.html');
  if (tree.errors?.length || html.errors.length) throw Error('Invalid source template');
  const node = tree.nodes[0];
  const host = html.rootNodes[0];
  const attr = host?.attrs?.find(a => a.name === '*ngIf');
  const binding = node?.templateAttrs?.[0];
  if (tree.nodes.length !== 1 || html.rootNodes.length !== 1 || !attr ||
      !host.endSourceSpan || host.name === 'ng-template' || binding?.name !== 'ngIf' ||
      node.templateAttrs.length !== 1 || node.variables.length || !binding.value.source ||
      /\|\s*async\b/.test(binding.value.source)) {
    return {eligible: false};
  }
  const condition = binding.value.source.trim();
  if (!target) {
    if (after) throw Error('Missing output template');
    return {eligible: true, host: host.name, condition};
  }
  const result = parseTemplate(target, 'after.html');
  const block = result.nodes[0];
  const branch = block?.branches?.[0];
  if (result.errors?.length || result.nodes.length !== 1 || !target.startsWith('@if') ||
      block?.branches?.length !== 1 || branch.expressionAlias ||
      branch.expression?.source.trim() !== condition || branch.children.length !== 1) {
    throw Error('Expected one @if preserving the condition');
  }
  const start = attr.sourceSpan.start.offset;
  const end = attr.sourceSpan.end.offset;
  const left = source.slice(0, start).trimEnd();
  const kept = left + source.slice(end);
  const child = branch.children[0].sourceSpan.toString();
  if (child !== kept || target.slice(0, branch.children[0].sourceSpan.start.offset).trimEnd().slice(-1) !== '{' ||
      target.slice(branch.children[0].sourceSpan.end.offset).trim() !== '}' ||
      target.includes('<!--') && !source.includes('<!--')) {
    throw Error('Attributes, children or surrounding markup changed');
  }
  return {eligible: true, host: host.name, condition, element: kept,
          edits: ['remove_ngIf', 'wrap_if']};
}

const pairs = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(pairs.map(pair => {
  try { return compare(pair); }
  catch (error) { return {error: error.message}; }
})));
