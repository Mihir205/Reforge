// Resolve project-local declarations without executing the target project.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { parseVue, componentName, templateBindings } from './vue.mjs';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths: [process.argv[2]]}));
const {root, files, changed, configs} = JSON.parse(readFileSync(0, 'utf8'));
const local = new Set(files);
const relative = file => path.relative(root, file).split(path.sep).join('/');
const absolute = file => path.resolve(root, file);
const vue = new Map(), originals = new Map();
for (const file of files.filter(f => f.endsWith('.vue'))) {
  const parsed = parseVue(file, readFileSync(absolute(file), 'utf8').replace(/^\uFEFF/, ''));
  const virtual = file + (parsed.jsx ? '.tsx' : '.ts');
  if (local.has(virtual)) throw new Error('Vue virtual module conflicts with ' + virtual);
  // Supply a module export for template-only and script setup components.
  const ast = ts.createSourceFile(virtual, parsed.script, ts.ScriptTarget.Latest);
  if (!ast.statements.some(s => ts.isExportAssignment(s) ||
      s.modifiers?.some(m => m.kind === ts.SyntaxKind.DefaultKeyword))) {
    parsed.script += '\nexport default {};';
  }
  vue.set(file, {...parsed, virtual});
  originals.set(virtual, file);
}
const original = filename => originals.get(relative(filename)) ?? relative(filename);
const compiled = file => absolute(vue.get(file)?.virtual ?? file);
const results = {};
const groups = new Map();
for (const name of changed) {
  const config = configs.find(c => name.startsWith(c.slice(0, c.lastIndexOf('/') + 1))) ?? '';
  if (!groups.has(config)) groups.set(config, []);
  groups.get(config).push(name);
}

for (const [config, names] of groups) {
  const options = {moduleResolution: ts.ModuleResolutionKind.Node10, experimentalDecorators: true,
                   jsx: ts.JsxEmit.Preserve};
  const configErrors = [];
  if (config) {
    const filename = absolute(config);
    const read = ts.readConfigFile(filename, ts.sys.readFile);
    const parsed = ts.parseJsonConfigFileContent(read.config ?? {}, ts.sys, path.dirname(filename), {}, filename);
    Object.assign(options, parsed.options);
    for (const error of [read.error, ...parsed.errors]) {
      if (error && error.code !== 18003) configErrors.push(ts.flattenDiagnosticMessageText(error.messageText, ' '));
    }
  }
  Object.assign(options, {allowJs: true, noEmit: true, skipLibCheck: true});
  const host = ts.createCompilerHost(options);
  const exists = host.fileExists, read = host.readFile;
  host.fileExists = filename => originals.has(relative(filename)) || exists(filename);
  host.readFile = filename => vue.get(originals.get(relative(filename)))?.script ?? read(filename);
  const program = ts.createProgram(files.map(compiled), options, host);
  const checker = program.getTypeChecker();
  for (const file of names) {
    const ast = program.getSourceFile(compiled(file));
    const edges = [], unresolved = [];
    results[file] = {edges, unresolved};
    if (!ast) {
      unresolved.push({source: file, reference: file, reason: 'file unavailable to TypeScript'});
      continue;
    }
    const injectNames = new Set();
    for (const stmt of ast.statements) {
      if (!ts.isImportDeclaration(stmt) || stmt.moduleSpecifier.text !== '@angular/core') continue;
      for (const binding of stmt.importClause?.namedBindings?.elements ?? []) {
        if ((binding.propertyName ?? binding.name).text === 'inject') injectNames.add(binding.name.text);
      }
    }
    const location = node => {
      const pos = ast.getLineAndCharacterOfPosition(node.getStart(ast));
      return {line: pos.line + 1, column: pos.character + 1};
    };
    function missing(node, reason) {
      unresolved.push({source: file, reference: node.getText(ast), reason, ...location(node)});
    }
    for (const error of configErrors) missing(ast.endOfFileToken, error);
    function link(node, kind, owner, required = true, site = location(node)) {
      let symbol = checker.getSymbolAtLocation(node);
      if (symbol?.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
      const decl = symbol?.valueDeclaration ?? symbol?.declarations?.[0];
      if (!decl) {
        if (required) unresolved.push({source:file, reference:node.getText(ast),
                                       reason:'unresolved symbol', ...site});
        return;
      }
      const target = original(decl.getSourceFile().fileName);
      if (!local.has(target)) return;
      const definition = decl.getSourceFile().getLineAndCharacterOfPosition(decl.getStart());
      const sfc = vue.has(target) && symbol.name === 'default';
      const name = sfc ? componentName(target) : decl.name?.getText() ?? symbol.name;
      edges.push({source:file, target, kind, owner, symbol:name, ...site,
                  targetLine: sfc ? 1 : definition.line + 1,
                  targetColumn: sfc ? 1 : definition.character + 1});
    }
    function dependency(node, kind, owner) {
      if (!ts.isStringLiteralLike(node)) return missing(node, 'dynamic module specifier');
      const resolved = ts.resolveModuleName(node.text, ast.fileName, options, host).resolvedModule;
      if (!resolved) return missing(node, 'unresolved module');
      const target = original(resolved.resolvedFileName);
      if (local.has(target)) edges.push({source:file, target, kind, owner, ...location(node)});
      else if (!resolved.isExternalLibraryImport) missing(node, 'outside index');
    }
    function visit(node, owner = '') {
      if ((ts.isClassDeclaration(node) || ts.isFunctionDeclaration(node) ||
           ts.isVariableDeclaration(node)) && node.name) owner = node.name.getText(ast);
      if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
        const tag = node.tagName;
        if (ts.isPropertyAccessExpression(tag) || /^[A-Z]/.test(tag.getText(ast))) {
          link(tag, 'RENDERS', owner);
        }
      }
      if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
        if (node.moduleSpecifier) dependency(node.moduleSpecifier, ts.isImportDeclaration(node) ? 'IMPORTS' : 'EXPORTS', owner);
        const bindings = node.importClause?.namedBindings ?? node.exportClause;
        for (const binding of bindings?.elements ?? []) link(binding.name, 'REFERENCES', owner);
        if (node.importClause?.name) link(node.importClause.name, 'REFERENCES', owner);
      }
      if (ts.isHeritageClause(node)) {
        for (const type of node.types) link(type.expression, node.token === ts.SyntaxKind.ExtendsKeyword ? 'EXTENDS' : 'IMPLEMENTS', owner);
      }
      if (ts.isTypeReferenceNode(node)) link(node.typeName, 'REFERENCES', owner);
      if (ts.isNewExpression(node)) link(node.expression, 'CALLS', owner);
      if (ts.isConstructorDeclaration(node)) {
        for (const param of node.parameters) {
          if (param.type && ts.isTypeReferenceNode(param.type)) link(param.type.typeName, 'INJECTS', owner);
        }
      }
      if (ts.isCallExpression(node)) {
        const expr = node.expression;
        if (expr.kind === ts.SyntaxKind.ImportKeyword) {
          if (node.arguments.length) dependency(node.arguments[0], 'LAZY_IMPORT', owner);
          else missing(node, 'missing module specifier');
        } else if (injectNames.has(expr.getText(ast)) && node.arguments.length) {
          link(node.arguments[0], 'INJECTS', owner);
        } else if (!ts.isDecorator(node.parent)) {
          link(ts.isPropertyAccessExpression(expr) ? expr.name : expr, 'CALLS', owner,
               ts.isIdentifier(expr));
        }
      }
      if (ts.isPropertyAssignment(node)) {
        const key = node.name.text;
        if (key === 'component' && ts.isIdentifier(node.initializer)) {
          link(node.initializer, 'ROUTES_TO', owner);
        }
        if (['loadChildren','loadComponent'].includes(key)) {
          function route(child) {
            if (ts.isPropertyAccessExpression(child) && child.name.text !== 'then') {
              link(child.name, 'ROUTES_TO', owner, false);
            }
            ts.forEachChild(child, route);
          }
          route(node.initializer);
        }
        if (ts.isArrayLiteralExpression(node.initializer) && ['declarations','imports','exports'].includes(key)) {
          const kind = {declarations:'DECLARES', imports:'IMPORTS', exports:'EXPORTS'}[key];
          for (const el of node.initializer.elements) {
            if (ts.isIdentifier(el)) link(el, kind, owner);
          }
        }
      }
      ts.forEachChild(node, child => visit(child, owner));
    }
    visit(ast);
    if (vue.has(file)) {
      const bindings = templateBindings(ts, ast, vue.get(file));
      for (const {name, line, column} of vue.get(file).elements) {
        const owner = componentName(file);
        const pascal = name.replace(/(^|-)(\w)/g, (_, sep, c) => c.toUpperCase());
        const binding = bindings.get(name) ?? bindings.get(pascal);
        if (binding) {
          link(binding, 'RENDERS', owner, true, {line, column});
        } else {
          unresolved.push({source:file, owner, reference:name, line, column,
                           reason:'unresolved Vue component'});
        }
      }
    }
  }
}
process.stdout.write(JSON.stringify(results));
