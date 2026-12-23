// Parse examples as data. No application modules or codemods are executed.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths:[process.argv[2]]}));

function parse(source) {
  const ast = ts.createSourceFile('sample.tsx', source, ts.ScriptTarget.Latest, true);
  if (ast.parseDiagnostics.length) return null;
  const imports = [];
  for (const stmt of ast.statements) {
    if (!ts.isImportDeclaration(stmt)) continue;
    const clause = stmt.importClause, spec = stmt.moduleSpecifier;
    if (!ts.isStringLiteral(spec)) return null;
    const bindings = clause?.namedBindings;
    const binding = bindings && ts.isNamedImports(bindings) && bindings.elements.length === 1
      ? bindings.elements[0] : null;
    let symbol = null;
    if (binding && !binding.isTypeOnly && !clause.isTypeOnly && !clause.name &&
        !stmt.attributes && !stmt.modifiers && !spec.getText().includes('\\')) {
      symbol = (binding.propertyName ?? binding.name).text;
    }
    imports.push({module:spec.text, symbol, start:spec.getStart()+1, end:spec.end-1});
  }
  return imports;
}

function change(source, rule) {
  const imports = parse(source);
  if (!imports) return null;
  const matches = imports.filter(i => i.module === rule.host);
  if (matches.length !== 1 || matches[0].symbol !== rule.symbol ||
      imports.some(i => i.module === rule.destination)) return source;
  const {start,end} = matches[0];
  const output = source.slice(0,start) + rule.destination + source.slice(end);
  return parse(output) ? output : null;
}

const {pairs, rule, samples} = JSON.parse(readFileSync(0,'utf8'));
function infer({before,after}) {
  const left = parse(before), right = parse(after);
  if (!left || !right || left.length !== right.length) return null;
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
