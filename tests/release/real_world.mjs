// Inspect source as data. A marker in a string or comment is not a migration.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const require = createRequire(import.meta.url);
const resolve = name => require.resolve(name, {paths:[process.argv[2]]});
const ts = require(resolve('typescript'));
const {HtmlParser, parseTemplate} = await import(pathToFileURL(resolve('@angular/compiler')));
const {framework, host, files} = JSON.parse(readFileSync(0,'utf8'));

function angular(path, source) {
  const html = new HtmlParser().parse(source, path);
  const tree = parseTemplate(source, path);
  const sites = [];
  function walk(node, depth) {
    for (const attr of node.attrs ?? []) {
      if (attr.name !== '*ngIf') continue;
      const reasons = [];
      if (depth) reasons.push('nested conditional');
      if (html.rootNodes.length !== 1) reasons.push('multiple roots');
      if (node.name !== 'div') reasons.push('outside learned div host');
      if (/\|\s*async\b/.test(attr.value)) reasons.push('async pipe');
      if (/\b(then|else)\s+/.test(attr.value)) reasons.push('template branch');
      sites.push({line:attr.sourceSpan.start.line+1,host:node.name,reasons});
    }
    for (const child of node.children ?? []) walk(child,depth+1);
  }
  for (const node of html.rootNodes) walk(node,0);
  return {sites,invalid:Boolean(html.errors.length || tree.errors?.length)};
}

function script(path, source) {
  const ast = ts.createSourceFile(path,source,ts.ScriptTarget.Latest,true);
  const sites = [];
  function visit(node) {
    const line = ast.getLineAndCharacterOfPosition(node.getStart()).line+1;
    if (ts.isImportDeclaration(node) && node.moduleSpecifier.text === host) {
      const clause = node.importClause;
      const bindings = clause?.namedBindings;
      const reasons = [];
      if (clause?.isTypeOnly) reasons.push('type-only');
      if (clause?.name) reasons.push('default binding');
      if (bindings && ts.isNamespaceImport(bindings)) reasons.push('namespace binding');
      const names = (bindings?.elements ?? []).map(e => (e.propertyName ?? e.name).text);
      const known = {vue:['computed','ref'],react:['act'],preact:['Component','createElement']};
      if (names.some(n=>!known[framework].includes(n))) reasons.push('untrained binding');
      if (names.length===1 && framework==='vue' && names[0]==='computed')
        reasons.push('no standalone computed rule');
      sites.push({line,names,reasons});
    } else if (ts.isCallExpression(node) && node.expression.getText()==='require' &&
               node.arguments[0]?.text===host) {
      sites.push({line,reasons:['CommonJS require']});
    } else if (ts.isExportDeclaration(node) && node.moduleSpecifier?.text===host) {
      sites.push({line,reasons:['re-export']});
    }
    ts.forEachChild(node,visit);
  }
  visit(ast);
  return {sites,invalid:Boolean(ast.parseDiagnostics.length)};
}
const inspect = framework==='angular' ? angular : script;
process.stdout.write(JSON.stringify(Object.fromEntries(
  Object.entries(files).map(([name,text])=>[name,inspect(name,text)]))));
