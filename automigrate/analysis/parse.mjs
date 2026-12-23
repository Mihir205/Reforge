// Parse source text only. Do not load application modules or run decorators.
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { readFileSync } from 'node:fs';
import { parseVue, componentName } from './vue.mjs';

const require = createRequire(import.meta.url);
const resolve = name => require.resolve(name, { paths: [process.argv[2]] });
const ts = require(resolve('typescript'));
const { parseTemplate } = await import(pathToFileURL(resolve('@angular/compiler')));

function template(text, file) {
  const tree = parseTemplate(text, file);
  const directives = [];
  const elements = [], references = [], uses = [];
  function mark(name, span) {
    return {name, line: span.start.line + 1, column: span.start.col + 1};
  }
  function visit(nodes) {
    for (const node of nodes) {
      if (node.name && node.startSourceSpan && node.children) {
        elements.push(mark(node.name, node.startSourceSpan));
      }
      for (const ref of node.references ?? []) references.push(mark(ref.name, ref.sourceSpan));
      for (const attr of [...(node.templateAttrs ?? []), ...(node.inputs ?? [])]) {
        if (['ngIfElse', 'ngIfThen', 'ngTemplateOutlet'].includes(attr.name) && attr.value?.source) {
          uses.push(mark(attr.value.source.trim(), attr.sourceSpan));
        }
        if (/^ng(If|For|Switch)/.test(attr.name)) {
          const start = attr.sourceSpan.start;
          directives.push({name: attr.name, line: start.line + 1, column: start.col + 1});
        }
      }
      for (const key of ['children', 'branches', 'cases']) {
        if (Array.isArray(node[key])) visit(node[key]);
      }
      if (node.empty) visit([node.empty]);
    }
  }
  visit(tree.nodes);
  return {directives, elements, references, uses, diagnostics: (tree.errors ?? []).map(e => e.toString())};
}

function parse(file, text) {
  if (file.endsWith('.html')) return template(text, file);
  if (file.endsWith('.vue')) {
    const vue = parseVue(file, text);
    const facts = parse(file + (vue.jsx ? '.tsx' : '.ts'), vue.script);
    const component = {name:componentName(file), framework:'vue', line:1, column:1};
    facts.components.push(component);
    facts.symbols.push({...component, kind:'component', decorators:[]});
    facts.elements = vue.elements;
    facts.diagnostics.push(...vue.diagnostics);
    return facts;
  }
  const ast = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const symbols = [], imports = [], exports = [], components = [];
  const diagnostics = ast.parseDiagnostics.map(d =>
    ts.flattenDiagnosticMessageText(d.messageText, '\n'));
  const angular = new Map();
  function location(node) {
    const pos = ast.getLineAndCharacterOfPosition(node.getStart(ast));
    return {line: pos.line + 1, column: pos.character + 1};
  }
  for (const stmt of ast.statements) {
    if (!ts.isImportDeclaration(stmt)) continue;
    const clause = stmt.importClause;
    const bindings = clause?.namedBindings;
    const names = [];
    if (clause?.name) names.push(clause.name.text);
    if (bindings && ts.isNamespaceImport(bindings)) names.push(bindings.name.text);
    for (const element of bindings?.elements ?? []) {
      names.push(element.name.text);
      if (stmt.moduleSpecifier.text === '@angular/core') {
        angular.set(element.name.text, element.propertyName?.text ?? element.name.text);
      }
    }
    imports.push({module: stmt.moduleSpecifier.text, names, ...location(stmt)});
  }

  function visit(node) {
    let kind;
    if (ts.isClassDeclaration(node)) kind = 'class';
    if (ts.isFunctionDeclaration(node)) kind = 'function';
    if (ts.isMethodDeclaration(node)) kind = 'method';
    if (ts.isInterfaceDeclaration(node)) kind = 'interface';
    if (ts.isTypeAliasDeclaration(node)) kind = 'type';
    if (ts.isEnumDeclaration(node)) kind = 'enum';
    if (ts.isModuleDeclaration(node)) kind = 'module';
    if (ts.isVariableDeclaration(node) && node.initializer &&
        (ts.isArrowFunction(node.initializer) || ts.isFunctionExpression(node.initializer))) {
      kind = 'function';
    }
    if (kind) {
      const name = node.name?.getText(ast) ?? 'default';
      const decorators = [];
      for (const decorator of ts.getDecorators(node) ?? []) {
        const expr = decorator.expression;
        const target = ts.isCallExpression(expr) ? expr.expression : expr;
        const local = target.getText(ast);
        const canonical = angular.get(local);
        decorators.push(canonical ?? local);
        if (canonical === 'NgModule') kind = 'module';
        if (canonical !== 'Component' || !ts.isCallExpression(expr)) continue;
        kind = 'component';
        const component = {name, ...location(node)};
        const metadata = expr.arguments[0];
        if (metadata && ts.isObjectLiteralExpression(metadata)) {
          for (const prop of metadata.properties) {
            if (!ts.isPropertyAssignment(prop)) continue;
            const key = prop.name.text;
            const value = prop.initializer;
            if (key === 'standalone' && ['true','false'].includes(value.getText(ast))) {
              component.standalone = value.kind === ts.SyntaxKind.TrueKeyword;
            }
            if (!['template', 'templateUrl', 'selector'].includes(key)) continue;
            if (!ts.isStringLiteralLike(value)) {
              diagnostics.push(name + ': dynamic ' + key);
              continue;
            }
            if (key === 'template') {
              component.inline = {...location(value), ...template(value.text, file)};
            } else component[key] = value.text;
          }
        } else diagnostics.push(name + ': unresolved component metadata');
        components.push(component);
      }
      if (/\.[jt]sx?$/.test(file) && ['function','class'].includes(kind) &&
          (name === 'default' || /^[A-Z]/.test(name))) {
        const hasJsx = child => ts.isJsxElement(child) || ts.isJsxSelfClosingElement(child) ||
          ts.isJsxFragment(child) || ts.forEachChild(child, hasJsx);
        if (hasJsx(node)) {
          // Component usage is separate from the declaration's function/class kind.
          components.push({name, framework:'jsx', ...location(node)});
        }
      }
      symbols.push({kind, name, decorators, ...location(node)});
    }
    ts.forEachChild(node, visit);
  }
  for (const stmt of ast.statements) {
    if (ts.isExportDeclaration(stmt) || ts.isExportAssignment(stmt)) {
      exports.push(stmt.getText(ast));
    } else if (stmt.modifiers?.some(m => m.kind === ts.SyntaxKind.ExportKeyword)) {
      if (ts.isVariableStatement(stmt)) {
        exports.push(...stmt.declarationList.declarations.map(d => d.name.getText(ast)));
      } else exports.push(stmt.name?.text ?? 'default');
    }
    visit(stmt);
  }
  return {symbols, imports, exports, components, diagnostics};
}

const batch = JSON.parse(readFileSync(0, 'utf8'));
const results = batch.map(({path, source}) => {
  try {
    return parse(path, source);
  } catch (error) {
    return {diagnostics: [String(error)]};
  }
});
process.stdout.write(JSON.stringify(results));
