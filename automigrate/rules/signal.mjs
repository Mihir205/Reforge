// Match one Angular input and its external interpolation. No example code is executed.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const require = createRequire(import.meta.url);
const resolve = name => require.resolve(name, {paths: [process.argv[2]]});
const ts = require(resolve('typescript'));
const {parseTemplate} = await import(pathToFileURL(resolve('@angular/compiler')));
const parse = code => ts.createSourceFile('case.ts', code, ts.ScriptTarget.Latest, true);
const tags = new Set(['div', 'span', 'p', 'section', 'strong', 'h1', 'h2', 'article']);

function shape(node) {
  const children = node.getChildren();
  return children.length ? [node.kind, ...children.map(shape)] : [node.kind, node.getText()];
}

function match({script, html, template, target}) {
  const ast = parse(script);
  if (ast.parseDiagnostics.length || ast.statements.length !== 2) return null;
  const [imp, cls] = ast.statements;
  if (!ts.isImportDeclaration(imp) || imp.moduleSpecifier.text !== '@angular/core' ||
      !ts.isClassDeclaration(cls) || !cls.name || cls.heritageClauses || cls.members.length !== 1) return null;
  const names = imp.importClause?.namedBindings;
  if (!names || !ts.isNamedImports(names) || imp.importClause.isTypeOnly || imp.importClause.name ||
      names.elements.map(n => n.getText()).sort().join(',') !== 'Component,Input') return null;
  const decs = ts.getDecorators(cls) ?? [];
  const component = decs[0]?.expression;
  if (decs.length !== 1 || !ts.isCallExpression(component) ||
      component.expression.getText() !== 'Component' || component.arguments.length !== 1) return null;
  const meta = component.arguments[0];
  if (!ts.isObjectLiteralExpression(meta) || meta.properties.some(p =>
      !ts.isPropertyAssignment(p) || !['selector','templateUrl'].includes(p.name.text) ||
      !ts.isStringLiteralLike(p.initializer))) return null;
  const urls = meta.properties.filter(p => p.name.text === 'templateUrl');
  if (urls.length !== 1 || urls[0].initializer.text.replace(/^\.\//, '') !== template) return null;
  const field = cls.members[0];
  if (!ts.isPropertyDeclaration(field) || field.modifiers?.length !== 1 || field.type ||
      field.questionToken || field.exclamationToken || !ts.isIdentifier(field.name) ||
      !field.initializer || !ts.isStringLiteral(field.initializer)) return null;
  const decorator = ts.getDecorators(field)?.[0];
  if (!decorator || !ts.isCallExpression(decorator.expression) ||
      decorator.expression.expression.getText() !== 'Input' || decorator.expression.arguments.length) return null;
  const name = field.name.text;
  const tree = parseTemplate(html, template);
  const host = tree.nodes[0];
  if (tree.errors?.length || tree.nodes.length !== 1 || !tags.has(host?.name) ||
      host.children?.length !== 1 || !/^[A-Za-z_]\w*$/.test(name)) return null;
  const expression = host.children[0].value?.ast?.expressions?.[0];
  if (expression?.name !== name ||
      !new RegExp('^\\s*<' + host.name + '>\\s*{{\\s*' + name + '\\s*}}\\s*</' + host.name + '>\\s*$').test(html)) return null;
  const token = names.elements.find(n => n.name.text === 'Input');
  const output = script.slice(0, token.getStart()) + 'input' + script.slice(token.end, decorator.getStart()) +
    'readonly ' + name + ' = input(' + field.initializer.getText() + ');' + script.slice(field.end);
  const view = html.replace(/({{\s*\w+)/, '$1()');
  if (target) {
    const after = parse(target.script);
    if (after.parseDiagnostics.length || JSON.stringify(shape(after)) !== JSON.stringify(shape(parse(output))) ||
        target.html !== view || parseTemplate(target.html, template).errors?.length) return null;
  }
  return {host: host.name, name, script: output, html: view};
}

process.stdout.write(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(match)));
