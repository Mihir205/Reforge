// Only inspect TypeScript data. Never load the target project's packages or plugins.
import {createRequire} from 'node:module';
import {readFileSync, realpathSync} from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths: [process.argv[2]]}));
const {root, packageName, destination, host, symbols, grouped, verify} =
  JSON.parse(readFileSync(0, 'utf8'));
const key = ts.createGetCanonicalFileName(ts.sys.useCaseSensitiveFileNames);
const relative = file => path.relative(root, file).split(path.sep).join('/');
const config = path.join(root, 'tsconfig.json');
const read = ts.readConfigFile(config, ts.sys.readFile);
function check(errors) {
  if (errors.length) throw Error(errors.slice(0, 5).map(d =>
    (d.file ? relative(d.file.fileName) + ': ' : '') +
    ts.flattenDiagnosticMessageText(d.messageText, ' ')).join('\n'));
}
if (read.error) check([read.error]);
const parsed = ts.parseJsonConfigFileContent(read.config, ts.sys, root, {
  noEmit:true, checkJs:true, allowJs:true, noCheck:false
}, config);
check(parsed.errors);
if (parsed.projectReferences?.length) throw Error('Project references require separate review');
const compiler = ts.createCompilerHost(parsed.options);
const readSource = compiler.readFile;
const edits = {}, overlay = new Map(), review = [];
const names = new Set(parsed.fileNames.map(key));
const target = realpathSync(path.join(root, 'node_modules', packageName));
const inside = (dir,file) => {
  const rel = path.relative(dir,file);
  return !path.isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + path.sep);
};

function plan(file, text) {
  const ast = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const matches = [];
  let duplicate = false, ambiguous = false;
  function visit(n) {
    if (ts.isStringLiteralLike(n)) {
      const decl = n.parent;
      const direct = (ts.isImportDeclaration(decl) || ts.isExportDeclaration(decl))
        && decl.moduleSpecifier === n;
      if (n.text === destination && direct) duplicate = true;
      if (n.text === host) {
        if (direct) matches.push(decl);
        else if (ts.isCallExpression(decl) || ts.isExternalModuleReference(decl)
                 || ts.isLiteralTypeNode(decl)) ambiguous = true;
      }
    }
    ts.forEachChild(n, visit);
  }
  visit(ast);
  const name = relative(file);
  if (!matches.length && !ambiguous) return;
  if (ambiguous || duplicate || matches.length !== 1 || ast.isDeclarationFile ||
      /@ts-(?:ignore|nocheck|expect-error)\b/.test(text) ||
      !names.has(key(file)) || !inside(root,realpathSync(file))) return review.push(name);
  const stmt = matches[0], spec = stmt.moduleSpecifier;
  const clause = ts.isImportDeclaration(stmt) ? stmt.importClause : stmt;
  const list = ts.isImportDeclaration(stmt) ? clause?.namedBindings : stmt.exportClause;
  if (!clause || clause.name || clause.isTypeOnly || stmt.attributes || stmt.modifiers ||
      !list || !(ts.isNamedImports(list) || ts.isNamedExports(list)) ||
      !list.elements.length || grouped !== (list.elements.length > 1) ||
      list.elements.some(e => e.isTypeOnly || !symbols.includes((e.propertyName ?? e.name).text)))
    return review.push(name);
  const old = ts.resolveModuleName(host, file, parsed.options, compiler).resolvedModule;
  if (old && !old.isExternalLibraryImport) return review.push(name);
  const resolution = ts.resolveModuleName(destination, file, parsed.options, compiler).resolvedModule;
  if (!resolution || !inside(target, realpathSync(resolution.resolvedFileName)))
    throw Error('Destination must resolve to installed package declarations in ' + name);
  const output = text.slice(0,spec.getStart()+1) + destination + text.slice(spec.end-1);
  overlay.set(key(file),output);
  edits[name] = {before:text, after:output, kind:ts.isExportDeclaration(stmt)?'reexport':'import'};
}

const original = ts.createProgram(parsed.fileNames, parsed.options, compiler);
for (const f of original.getSourceFiles()) {
  if (!inside(root,f.fileName) || relative(f.fileName).includes('node_modules/')) continue;
  plan(f.fileName, f.text);
}
if (verify && overlay.size) throw Error('Unapplied moves remain');
if (!review.length && (overlay.size || verify)) {
  compiler.readFile = file => overlay.get(key(file)) ?? readSource(file);
  const program = ts.createProgram(parsed.fileNames, parsed.options, compiler);
  check(ts.getPreEmitDiagnostics(program));
  const checker = program.getTypeChecker();
  for (const file of program.getSourceFiles()) {
    if (!overlay.has(key(file.fileName))) continue;
    for (const stmt of file.statements) {
      if (stmt.moduleSpecifier?.text !== destination) continue;
      const bindings = stmt.importClause?.namedBindings ?? stmt.exportClause;
      for (const entry of bindings.elements) {
        const symbol = checker.getSymbolAtLocation(entry.name);
        const actual = symbol?.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
        if (!(actual?.flags & ts.SymbolFlags.Value) || !actual.declarations?.length)
          throw Error('Unverified destination value: ' + entry.name.text);
      }
    }
  }
}
process.stdout.write(JSON.stringify({edits,review}));
