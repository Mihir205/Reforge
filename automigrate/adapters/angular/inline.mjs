import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths: [process.argv[2]]}));
const parse = source => ts.createSourceFile('component.ts', source, ts.ScriptTarget.Latest, true);

// Re-encode cooked text using the original delimiter. Never introduce TS interpolation.
function literal(text, quote) {
  let body = JSON.stringify(text).slice(1, -1);
  if (quote !== '"') body = body.replaceAll('\\"', '"').replaceAll(quote, '\\' + quote);
  if (quote === '`') body = text.replaceAll('\\', '\\\\').replaceAll('`', '\\`')
    .replaceAll('${', '\\${').replaceAll('\r', '\\r');
  return quote + body + quote;
}

export function inlineTemplates(source, transform) {
  const file = parse(source);
  const decorators = new Set();
  const external = [];
  const queries = /\b(?:ViewChild|ViewChildren|viewChild|viewChildren)\b/.test(source);
  const matches = [], skipped = [], applied = [], edits = [];
  function report(node, reason) {
    const pos = file.getLineAndCharacterOfPosition(node.getStart(file));
    matches.push({pattern_id: 'inline_review', classification: 'ambiguous', complexity: 'ambiguous',
      line: pos.line + 1, column: pos.character + 1, reason, snippet: node.getText(file).slice(0, 120)});
    skipped.push('inline_review');
  }

  for (const stmt of file.statements) {
    if (!ts.isImportDeclaration(stmt) || stmt.moduleSpecifier.text !== '@angular/core') continue;
    const names = stmt.importClause?.namedBindings;
    if (!names || stmt.importClause.isTypeOnly) continue;
    if (ts.isNamespaceImport(names)) decorators.add(names.name.text + '.Component');
    else for (const spec of names.elements) {
      if (!spec.isTypeOnly && (spec.propertyName ?? spec.name).text === 'Component')
        decorators.add(spec.name.text);
    }
  }

  for (const stmt of file.statements) {
    if (!ts.isClassDeclaration(stmt)) continue;
    for (const {expression} of ts.getDecorators(stmt) ?? []) {
      if (!ts.isCallExpression(expression) || !decorators.has(expression.expression.getText(file))) continue;
      const meta = expression.arguments[0];
      if (!meta || !ts.isObjectLiteralExpression(meta)) continue;
      for (const prop of meta.properties) {
        if (prop.name?.text === 'templateUrl' && prop.initializer && ts.isStringLiteralLike(prop.initializer))
          external.push({url: prop.initializer.text, queries});
      }
      const props = meta.properties.filter(p => p.name?.text === 'template');
      if (!props.length) continue;
      const value = props[0].initializer;
      if (props.length !== 1 || !value || !ts.isStringLiteralLike(value) ||
          meta.properties.some(p => ts.isSpreadAssignment(p) || p.name?.text === 'templateUrl' ||
            p.name?.text === 'interpolation' || (p.name && ts.isComputedPropertyName(p.name)))) {
        report(props[0], 'Dynamic or ambiguous component template');
        continue;
      }
      const result = transform(value.text);
      const start = value.getStart(file);
      const loc = file.getLineAndCharacterOfPosition(start);
      for (const match of result.matches) {
        // The raw token can contain escapes spanning multiple source characters.
        const offset = source.indexOf(match.snippet, start);
        const pos = offset >= start && offset < value.end
          ? file.getLineAndCharacterOfPosition(offset) : loc;
        matches.push({...match, line: pos.line + 1, column: pos.character + 1,
          pattern_id: match.pattern_id === 'ngif_async_pipe' ? 'inline_review' : match.pattern_id});
      }
      skipped.push(...result.skipped);
      if (!result.applied.length) continue;
      if (result.applied.includes('ngif_else') && queries) {
        report(value, 'Check component queries before removing a template reference');
        continue;
      }
      const replacement = literal(result.output, source[start]);
      const check = parse('const t = ' + replacement);
      const init = check.statements[0]?.declarationList?.declarations[0]?.initializer;
      if (!init || !ts.isStringLiteralLike(init) || init.text !== result.output || check.parseDiagnostics.length) {
        report(value, 'Cannot safely encode migrated inline template');
        continue;
      }
      applied.push(...result.applied);
      edits.push([start, value.end, replacement]);
    }
  }
  let output = source;
  if (edits.length && !skipped.length) {
    for (const [start, end, replacement] of edits.reverse())
      output = output.slice(0, start) + replacement + output.slice(end);
    if (file.parseDiagnostics.length || parse(output).parseDiagnostics.length)
      report(file, 'TypeScript parse error');
  }
  return {matches, skipped, external, applied: skipped.length ? [] : applied, output: skipped.length ? source : output};
}
