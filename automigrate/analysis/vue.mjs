// Use only the trusted compiler installation. Never execute an application's scripts.
import { createRequire } from 'node:module';
import path from 'node:path';

const require = createRequire(import.meta.url);
export const componentName = file => path.basename(file, '.vue');
export function parseVue(file, source) {
  const compiler = require(require.resolve('@vue/compiler-sfc', {paths: [process.argv[2]]}));
  const {descriptor, errors} = compiler.parse(source, {filename: file});
  const diagnostics = errors.map(error => error.message ?? String(error));
  const blocks = [descriptor.script, descriptor.scriptSetup].filter(Boolean);
  const jsx = blocks.some(b => ['jsx', 'tsx'].includes(b.lang));
  // Preserve UTF-16 offsets, including when the template comes before the scripts.
  let script = source.replace(/[^\r\n]/g, ' ');
  for (const block of blocks) {
    if (block.src || (block.lang && !['js','ts','jsx','tsx'].includes(block.lang))) {
      diagnostics.push('Unsupported external script or script language');
      continue;
    }
    script = script.slice(0, block.loc.start.offset) + block.content +
             script.slice(block.loc.end.offset);
  }
  const elements = [];
  function visit(node) {
    if (node.tagType === 1) {
      const {line, column} = node.loc.start;
      elements.push({name:node.tag, line, column});
    }
    for (const child of node.children ?? []) visit(child);
  }
  const template = descriptor.template;
  if (template?.src || (template?.lang && template.lang !== 'html')) {
    diagnostics.push('Unsupported external template or template language');
  } else if (template?.ast) visit(template.ast);
  return {script, jsx, elements, diagnostics, setup: !!descriptor.scriptSetup};
}

// Resolve template names through imports or static Options API registration.
export function templateBindings(ts, ast, component) {
  const imports = new Map(), registered = new Map();
  for (const stmt of ast.statements) {
    if (!ts.isImportDeclaration(stmt) || stmt.importClause?.isTypeOnly) continue;
    const clause = stmt.importClause;
    if (clause?.name) imports.set(clause.name.text, clause.name);
    for (const el of clause?.namedBindings?.elements ?? []) {
      if (!el.isTypeOnly) imports.set(el.name.text, el.name);
    }
  }
  if (component.setup) return imports;
  for (const stmt of ast.statements) {
    if (!ts.isExportAssignment(stmt)) continue;
    let options = stmt.expression;
    if (ts.isCallExpression(options) && options.expression.getText(ast) === 'defineComponent') {
      options = options.arguments[0];
    }
    if (!options || !ts.isObjectLiteralExpression(options)) continue;
    for (const prop of options.properties) {
      if (prop.name?.text !== 'components' || !ts.isPropertyAssignment(prop) ||
          !ts.isObjectLiteralExpression(prop.initializer)) continue;
      for (const entry of prop.initializer.properties) {
        const local = ts.isShorthandPropertyAssignment(entry) ? entry.name : entry.initializer;
        if (local && ts.isIdentifier(local) && imports.has(local.text)) {
          registered.set(entry.name.text, imports.get(local.text));
        }
      }
    }
  }
  return registered;
}
