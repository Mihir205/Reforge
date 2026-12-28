// Parse examples as data. No application modules or codemods are executed.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths:[process.argv[2]]}));

function parse(source) {
  const ast = ts.createSourceFile('sample.tsx', source, ts.ScriptTarget.Latest, true);
  if (ast.parseDiagnostics.length) return null;
  const imports = [];
  const locals = new Set();
  function add(name) {
    if (!name) return;
    if (name.elements) {
      for (const item of name.elements) add(item.name);
    } else if (locals.has(name.text)) imports.collision = true;
    else locals.add(name.text);
  }
  for (const stmt of ast.statements) {
    if (ts.isVariableStatement(stmt)) {
      for (const decl of stmt.declarationList.declarations) add(decl.name);
    } else if (stmt.name && ts.isIdentifier(stmt.name)) add(stmt.name);
    if (!ts.isImportDeclaration(stmt)) continue;
    const clause = stmt.importClause, spec = stmt.moduleSpecifier;
    if (!ts.isStringLiteral(spec)) return null;
    const bindings = clause?.namedBindings;
    add(clause?.name);
    if (bindings && ts.isNamespaceImport(bindings)) add(bindings.name);
    const entries = bindings && ts.isNamedImports(bindings) ? bindings.elements : [];
    for (const entry of entries) add(entry.name);
    const group = entries.length > 1 && !clause.isTypeOnly && !clause.name &&
      !stmt.attributes && !stmt.modifiers && !spec.getText().includes('\\') &&
      entries.every(e => ts.isIdentifier(e.propertyName ?? e.name));
    const binding = bindings && ts.isNamedImports(bindings) && bindings.elements.length === 1
      ? bindings.elements[0] : null;
    let symbol = null;
    if (binding && !binding.isTypeOnly && !clause.isTypeOnly && !clause.name &&
        !stmt.attributes && !stmt.modifiers && !spec.getText().includes('\\')) {
      symbol = (binding.propertyName ?? binding.name).text;
    }
    imports.push({module:spec.text, symbol, start:spec.getStart()+1, end:spec.end-1,
      entries:group ? entries : [], stmt, spec});
  }
  return imports;
}

function change(source, rule) {
  const imports = parse(source);
  if (!imports) return null;
  const matches = imports.filter(i => i.module === rule.host);
  if (imports.collision || matches.length !== 1 ||
      imports.some(i => i.module === rule.destination)) return source;
  const {start,end,entries,stmt,spec,symbol} = matches[0];
  if (rule.symbols) {
    if (!entries.length) return source;
    const moved = [], kept = [];
    for (const entry of entries) {
      const name = (entry.propertyName ?? entry.name).text;
      if (entry.isTypeOnly || rule.retained.includes(name)) kept.push(entry.getText());
      else if (rule.symbols.includes(name)) moved.push(entry.getText());
      else return source;
    }
    if (!moved.length) return source;
    if (kept.length) {
      if (/\/\*|\/\//.test(stmt.getText())) return source;
      const quote = spec.getText()[0];
      const newline = source.includes('\r\n') ? '\r\n' : '\n';
      const output = source.slice(0,stmt.getStart()) +
        'import { ' + kept.join(', ') + ' } from ' + spec.getText() + ';' + newline +
        'import { ' + moved.join(', ') + ' } from ' + quote + rule.destination + quote + ';' +
        source.slice(stmt.end);
      return parse(output) ? output : null;
    }
  } else if (!symbol || symbol !== rule.symbol) return source;
  const output = source.slice(0,start) + rule.destination + source.slice(end);
  return parse(output) ? output : null;
}

const {pairs, rule, samples} = JSON.parse(readFileSync(0,'utf8'));
function infer({before,after}) {
  const left = parse(before), right = parse(after);
  if (!left || !right || left.collision || right.collision) return null;
  for (const old of left.filter(i => i.entries.length)) {
    for (const next of right.filter(i => !left.some(j => j.module === i.module))) {
      const symbols = [], retained = [];
      const targets = next.stmt.importClause?.namedBindings;
      if (!targets || !ts.isNamedImports(targets)) continue;
      for (const entry of old.entries) {
        if (entry.isTypeOnly) continue;
        const name = (entry.propertyName ?? entry.name).text;
        const list = targets.elements.some(e => e.name.text === entry.name.text) ? symbols : retained;
        if (!list.includes(name)) list.push(name);
      }
      if (!symbols.length || symbols.some(s => retained.includes(s))) continue;
      symbols.sort();
      const proposal = {host:old.module,destination:next.module,symbol:symbols[0],
                        symbols,retained:retained.sort()};
      if (change(before,proposal) === after) return proposal;
    }
  }
  if (left.length !== right.length) return null;
  const changed = left.filter((item,i) => item.module !== right[i].module);
  if (changed.length !== 1 || !changed[0].symbol) return null;
  const old = changed[0];
  const proposal = {host:old.module, symbol:old.symbol,
                    destination:right[left.indexOf(old)].module};
  return change(before,proposal) === after ? proposal : null;
}

process.stdout.write(JSON.stringify(pairs ? pairs.map(infer) : samples.map(source => {
  const output = change(source,rule);
  return output !== null && change(output,rule) === output ? output : null;
})));
