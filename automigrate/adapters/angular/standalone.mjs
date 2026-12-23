// Repair a missing imports array only for unambiguous, newly standalone local children.
import {createRequire} from 'node:module';
import {readFileSync, writeFileSync} from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths: [process.cwd()]}));
const edges = JSON.parse(readFileSync(0, 'utf8'));
const parse = file => ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true);
function metadata(node) {
  const call = ts.getDecorators(node)?.find(d => ts.isCallExpression(d.expression)
    && d.expression.expression.getText() === 'Component')?.expression;
  const obj = call?.arguments[0];
  if (!obj || !ts.isObjectLiteralExpression(obj) ||
      obj.properties.some(p => !ts.isPropertyAssignment(p) || ts.isComputedPropertyName(p.name)
        || (p.name.text === 'standalone' && p.initializer.kind === ts.SyntaxKind.FalseKeyword))) return;
  return obj;
}

for (const file of new Set(edges.map(e => e.source))) {
  const ast = parse(file);
  const edits = [];
  const imports = new Map();
  for (const node of ast.statements) {
    if (!ts.isClassDeclaration(node) || !node.name) continue;
    const obj = metadata(node);
    if (!obj || obj.properties.some(p => p.name.text === 'imports')) continue;
    const children = new Set();
    for (const edge of edges.filter(e => e.source === file && e.owner === node.name.text)) {
      if (edge.target === file || !edge.target.endsWith('.ts')) continue;
      const child = parse(edge.target).statements.find(n => ts.isClassDeclaration(n)
        && n.name?.text === edge.symbol && n.modifiers?.some(m => m.kind === ts.SyntaxKind.ExportKeyword));
      if (!child || !metadata(child)) continue;
      let name = path.relative(path.dirname(file), edge.target).split(path.sep).join('/').slice(0,-3);
      if (!name.startsWith('.')) name = './' + name;
      if (imports.has(edge.symbol) && imports.get(edge.symbol) !== name) throw Error('Conflicting child names');
      imports.set(edge.symbol, name);
      children.add(edge.symbol);
    }
    if (children.size) edits.push([obj.getStart() + 1, 'imports: [' + [...children].join(', ') + '], ']);
  }
  if (!edits.length) continue;
  let source = ast.text;
  for (const [pos, text] of edits.reverse()) source = source.slice(0,pos) + text + source.slice(pos);
  for (const [symbol, name] of imports)
    source = 'import { ' + symbol + ' } from ' + JSON.stringify(name) + ';\n' + source;
  writeFileSync(file, source);
}
