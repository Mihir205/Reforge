// Recognize only standalone mount statements. Never import the user's application.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths:[process.argv[2]]}));
const {framework, file, source, remaining} = JSON.parse(readFileSync(0, 'utf8'));
if (remaining) {
  const incomplete = Object.entries(remaining).filter(([name,text]) => {
    const tree = ts.createSourceFile(name,text,ts.ScriptTarget.Latest,true);
    const receivers = new Set();
    for (const stmt of tree.statements) {
      if (!ts.isImportDeclaration(stmt) || stmt.moduleSpecifier.text !== 'react-dom') continue;
      const clause=stmt.importClause;
      if (clause?.name) receivers.add(clause.name.text);
      if (clause?.namedBindings && ts.isNamespaceImport(clause.namedBindings))
        receivers.add(clause.namedBindings.name.text);
    }
    function legacy(node) {
      if (ts.isPropertyAccessExpression(node)) {
        if (framework==='vue' && node.name.text==='$mount') return true;
        if (framework==='react' && node.name.text==='render' && ts.isIdentifier(node.expression)
            && receivers.has(node.expression.text)) return true;
      }
      return ts.forEachChild(node,legacy);
    }
    return legacy(tree);
  });
  process.stdout.write(JSON.stringify(incomplete.map(([name])=>name)));
} else {
const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true);
const react = framework === 'react';
const pkg = react ? 'react-dom' : 'vue';
const next = react ? 'createRoot' : 'createApp';
const imports = ast.statements.filter(n => ts.isImportDeclaration(n) && n.moduleSpecifier.text === pkg);
const stmt = imports[0];
const local = stmt?.importClause?.name;
const fail = () => {throw Error('Unsupported or ambiguous mount in ' + file + '. Review manually.');};
if (ast.parseDiagnostics.length || imports.length !== 1 || !local ||
    stmt.importClause.namedBindings || stmt.importClause.isTypeOnly || stmt.attributes) fail();

const uses = [];
function visit(n) {
  if (ts.isIdentifier(n)) {
    if (n.text === next) fail();
    if (n.text === local.text && n !== local) uses.push(n);
  }
  ts.forEachChild(n, visit);
}
visit(ast);
if (uses.length !== 1) fail();
const use = uses[0];
const receiver = react ? use : use.parent;
if (!react && (!ts.isNewExpression(receiver) || receiver.expression !== use ||
               receiver.arguments?.length !== 1)) fail();
const method = receiver.parent;
if (!ts.isPropertyAccessExpression(method) || method.expression !== receiver ||
    method.questionDotToken || method.name.text !== (react ? 'render' : '$mount')) fail();
const call = method.parent;
if (!ts.isCallExpression(call) || call.expression !== method || call.questionDotToken ||
    !ts.isExpressionStatement(call.parent) || call.parent.parent !== ast) fail();

let replacement;
if (react) {
  const [element, container] = call.arguments;
  if (call.arguments.length !== 2 || ts.isSpreadElement(element) ||
      !(ts.isIdentifier(container) || (ts.isCallExpression(container) &&
        container.expression.getText(ast) === 'document.getElementById' &&
        container.arguments.length === 1 && ts.isStringLiteral(container.arguments[0])))) fail();
  replacement = 'createRoot(' + container.getText(ast) + ').render(' + element.getText(ast) + ')';
} else {
  const [options] = receiver.arguments;
  if (!ts.isObjectLiteralExpression(options) || options.properties.length !== 1 ||
      call.arguments.length !== 1 || !ts.isStringLiteral(call.arguments[0])) fail();
  const prop = options.properties[0];
  if (!ts.isPropertyAssignment(prop) || prop.name.text !== 'render') fail();
  const fn = prop.initializer;
  if (!ts.isArrowFunction(fn) || fn.modifiers?.length || fn.parameters.length !== 1 ||
      !ts.isIdentifier(fn.parameters[0].name) || fn.parameters[0].initializer ||
      !ts.isCallExpression(fn.body) || fn.body.expression.getText(ast) !== fn.parameters[0].name.text ||
      fn.body.arguments.length !== 1 || !ts.isIdentifier(fn.body.arguments[0]) ||
      fn.body.arguments[0].text === fn.parameters[0].name.text) fail();
  replacement = 'createApp(' + fn.body.arguments[0].text + ').mount(' + call.arguments[0].getText(ast) + ')';
}
const edits = [[call, replacement], [local, '{ ' + next + ' }']];
if (react) edits.push([stmt.moduleSpecifier, "'react-dom/client'"]);
let output = source;
for (const [node, text] of edits.sort(([a],[b]) => b.getStart()-a.getStart())) {
  if (/\/[*/]/.test(node.getText(ast))) fail();
  output = output.slice(0,node.getStart()) + text + output.slice(node.end);
}
if (ts.createSourceFile(file,output,ts.ScriptTarget.Latest).parseDiagnostics.length) fail();
process.stdout.write(JSON.stringify(output));
}
