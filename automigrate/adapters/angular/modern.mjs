// Analyze directly imported Angular APIs without executing the target application's code.
import {createRequire} from 'node:module';
import {readFileSync, writeFileSync} from 'node:fs';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths: [process.argv[2]]}));
const {files, apply} = JSON.parse(readFileSync(0, 'utf8'));
const findings = [];
function visit(node, fn) {
  fn(node);
  ts.forEachChild(node, child => visit(child, fn));
}

for (const file of files) {
  const source = readFileSync(file, 'utf8');
  const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true);
  const imports = new Map(), counts = new Map(), additions = new Map(), edits = [];
  const consumed = new Map();
  const core = '@angular/core', router = '@angular/router', http = '@angular/common/http';
  for (const node of ast.statements) {
    if (!ts.isImportDeclaration(node) || node.importClause?.isTypeOnly) continue;
    const names = node.importClause?.namedBindings;
    if (!names || !ts.isNamedImports(names)) continue;
    for (const item of names.elements) {
      if (!item.propertyName && !item.isTypeOnly) imports.set(item.name.text, node.moduleSpecifier.text);
    }
  }
  visit(ast, node => {
    if (ts.isIdentifier(node)) counts.set(node.text, (counts.get(node.text) ?? 0) + 1);
  });
  function mark(node, kind, reason = '') {
    const pos = ast.getLineAndCharacterOfPosition(node.getStart());
    findings.push({file, kind, line: pos.line + 1, column: pos.character + 1, reason});
  }
  function available(name, pkg) {
    return !counts.has(name) || imports.get(name) === pkg;
  }
  function add(name, pkg) {
    if (!imports.has(name)) additions.set(name, pkg);
  }
  function replace(node, text) {
    edits.push([node.getStart(), node.end, text]);
  }
  function rootProvider(call) {
    const array = call.parent, prop = array.parent;
    if (!ts.isArrayLiteralExpression(array) || !ts.isPropertyAssignment(prop) ||
        prop.name.getText() !== 'providers') return false;
    const bootstrap = prop.parent.parent;
    return ts.isCallExpression(bootstrap) && bootstrap.arguments[1] === prop.parent &&
      bootstrap.expression.getText() === 'bootstrapApplication' &&
      imports.get('bootstrapApplication') === '@angular/platform-browser' &&
      ts.isExpressionStatement(bootstrap.parent) && bootstrap.parent.parent === ast;
  }
  function provider(call) {
    const arg = call.arguments[0];
    if (!arg) return;
    const isHttp = arg.getText() === 'HttpClientModule' && imports.get('HttpClientModule') === http;
    const isRouter = ts.isCallExpression(arg) && arg.expression.getText() === 'RouterModule.forRoot' &&
      imports.get('RouterModule') === router;
    if (!isRouter && !isHttp) return;
    const kind = isHttp ? 'http_provider' : 'standalone_router';
    if (!rootProvider(call) || call.arguments.length !== 1 ||
        (isRouter && (arg.arguments.length !== 1 || !available('provideRouter', router))) ||
        (isHttp && (!available('provideHttpClient', http) || !available('withInterceptorsFromDi', http)))) {
      mark(call, kind, 'Review provider scope, options or name conflicts');
      return;
    }
    mark(call, kind);
    for (const name of ['importProvidersFrom', isHttp ? 'HttpClientModule' : 'RouterModule'])
      consumed.set(name, (consumed.get(name) ?? 0) + 1);
    if (isHttp) {
      add('provideHttpClient', http);
      add('withInterceptorsFromDi', http);
      replace(call, 'provideHttpClient(withInterceptorsFromDi())');
    } else {
      add('provideRouter', router);
      replace(call, 'provideRouter(' + arg.arguments[0].getText() + ')');
    }
  }
  function counter(field) {
    if (!field.initializer || !ts.isNumericLiteral(field.initializer) || field.type ||
        field.modifiers?.length || !ts.isPrivateIdentifier(field.name)) return;
    const changes = [];
    let unsafe = !available('signal', core), writes = 0;
    visit(field.parent, node => {
      if (node === field.name || !ts.isPrivateIdentifier(node) || node.text !== field.name.text) return;
      const access = node.parent, parent = access.parent;
      if (!ts.isPropertyAccessExpression(access) || access.expression.kind !== ts.SyntaxKind.ThisKeyword) {
        unsafe = true;
      } else if (ts.isPostfixUnaryExpression(parent) && ts.isExpressionStatement(parent.parent)) {
        writes++;
        const op = parent.operator === ts.SyntaxKind.PlusPlusToken ? '+' : '-';
        changes.push([parent, access.getText() + '.update(value => value ' + op + ' 1)']);
      } else if (ts.isReturnStatement(parent) ||
                 (ts.isCallExpression(parent) && parent.arguments.includes(access))) {
        changes.push([access, access.getText() + '()']);
      } else unsafe = true;
    });
    if (unsafe || !writes) return mark(field, 'signal_state', 'Review private field usage');
    mark(field, 'signal_state');
    add('signal', core);
    replace(field.initializer, 'signal(' + field.initializer.getText() + ')');
    for (const change of changes) replace(...change);
  }
  visit(ast, node => {
    if (ts.isCallExpression(node) && node.expression.getText() === 'importProvidersFrom' &&
        imports.get('importProvidersFrom') === core) provider(node);
    if (!ts.isClassDeclaration(node)) return;
    const angular = (ts.getDecorators(node) ?? []).map(d => d.expression.expression?.getText())
      .filter(name => imports.get(name) === core);
    if (!angular.length) return;
    for (const member of node.members) {
      if (ts.isConstructorDeclaration(member) && member.parameters.length) mark(member, 'inject');
      if (ts.isPropertyDeclaration(member) && angular.includes('Component')) counter(member);
      for (const d of ts.getDecorators(member) ?? []) {
        const name = d.expression.expression?.getText();
        if (imports.get(name) !== core ||
            !['Input','Output','ViewChild','ViewChildren','ContentChild','ContentChildren'].includes(name)) continue;
        const options = d.expression.arguments[1];
        let reason = '';
        if (name.endsWith('Child') && options &&
            (!ts.isObjectLiteralExpression(options) || options.properties.some(p =>
              !ts.isPropertyAssignment(p) || !['read','static'].includes(p.name.text) ||
              (p.name.text === 'static' && p.initializer.kind !== ts.SyntaxKind.FalseKeyword))))
          reason = 'Review early query timing or dynamic options';
        if (name === 'Output' && (!member.initializer || !ts.isNewExpression(member.initializer) ||
            member.initializer.expression.getText() !== 'EventEmitter' ||
            imports.get('EventEmitter') !== core || member.initializer.arguments?.length))
          reason = 'Review event scheduling or custom emitter';
        mark(d, name, reason);
      }
    }
  });
  if (!apply || !edits.length) continue;
  for (const stmt of ast.statements) {
    if (!ts.isImportDeclaration(stmt)) continue;
    const names = stmt.importClause?.namedBindings;
    if (!names || !ts.isNamedImports(names) || stmt.importClause.name) continue;
    const keep = names.elements.filter(item => !consumed.has(item.name.text) ||
      counts.get(item.name.text) !== consumed.get(item.name.text) + 1);
    if (keep.length !== names.elements.length)
      keep.length ? replace(names, '{ ' + keep.map(n => n.getText()).join(', ') + ' }') : replace(stmt, '');
  }
  let output = source;
  for (const [start,end,text] of edits.sort((a,b) => b[0]-a[0]))
    output = output.slice(0,start) + text + output.slice(end);
  for (const [name,pkg] of additions)
    output = "import { " + name + " } from '" + pkg + "';\n" + output;
  writeFileSync(file, output);
}
process.stdout.write(JSON.stringify(findings));
