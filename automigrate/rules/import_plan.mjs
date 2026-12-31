// Source-only planning. The target project is never loaded as executable code.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require = createRequire(import.meta.url);
const ts = require(require.resolve('typescript', {paths:[process.argv[2]]}));
const {profile,files} = JSON.parse(readFileSync(0,'utf8'));
const {host,destination,values,types,allow_default} = profile;

function scan(name,source) {
  const review = reason => ({reason});
  const declaration=/\.d\.[cm]?ts$/i.test(name);
  if (declaration && !profile.declarationRule) return review('declaration file');
  const ast = ts.createSourceFile(name,source,ts.ScriptTarget.Latest,true);
  if (ast.parseDiagnostics.length) return review('parse error');
  const nodes = [];
  function walk(node) { nodes.push(node); ts.forEachChild(node,walk); }
  walk(ast);
  const isRequire = n => ts.isIdentifier(n) && n.text==='require';
  const isLoader = n => ts.isCallExpression(n) &&
    (isRequire(n.expression) || n.expression.kind===ts.SyntaxKind.ImportKeyword);
  const refs = nodes.filter(n=>ts.isStringLiteralLike(n) &&
    (n.parent.moduleSpecifier===n || isLoader(n.parent) ||
     ts.isExternalModuleReference(n.parent) || ts.isLiteralTypeNode(n.parent)));
  const hits = refs.filter(n=>n.text===host);
  if (!hits.length) return {};
  const existing = refs.filter(n=>n.text===destination);
  if (hits.length!==1 || existing.length>1)
    return review('duplicate source or existing destination');
  const spec=hits[0], decl=spec.parent;
  if (!ts.isStringLiteral(spec) || spec.getText().includes('\\'))
    return review('nonliteral or escaped specifier');
  const options={noLib:true,noResolve:true,allowJs:true,checkJs:true,noEmit:true};
  const compiler=ts.createCompilerHost(options);
  compiler.getSourceFile=file=>file===name ? ast : undefined;
  compiler.fileExists=file=>file===name;
  compiler.readFile=file=>file===name ? source : undefined;
  const program=ts.createProgram([name],options,compiler);
  const checker=program.getTypeChecker();
  const locals=new Set();
  function bind(id) {
    if (!id) return true;
    if (id.elements) return id.elements.every(item=>bind(item.name));
    if (!ts.isIdentifier(id)) return true;
    if (locals.has(id.text)) return false;
    locals.add(id.text);
    return true;
  }
  const overloads = new Set();
  for (const stmt of ast.statements) {
    if (declaration && ts.isFunctionDeclaration(stmt) && !stmt.body && stmt.name) {
      if (overloads.has(stmt.name.text)) continue;
      overloads.add(stmt.name.text);
    }
    if (ts.isImportDeclaration(stmt)) {
      const clause=stmt.importClause, list=clause?.namedBindings;
      if (!bind(clause?.name) || !bind(list?.name ?? list)) return review('binding collision');
    } else if (ts.isVariableStatement(stmt)) {
      if (!stmt.declarationList.declarations.every(d=>bind(d.name))) return review('binding collision');
    } else if (!bind(stmt.name)) return review('binding collision');
  }
  if (program.getSemanticDiagnostics(ast).some(d=>[2300,2440,2451,2395,6200].includes(d.code)))
    return review('binding collision');
  if (host==='preact-compat' && nodes.some(n=>ts.isPropertyAccessExpression(n) &&
      ['attributes','nodeName','children'].includes(n.name.text)))
    return review('legacy element shape');
  const edits = [[spec.getStart()+1,spec.end-1,destination]];
  const symbols = new Set();
  function writable(member) {
    let expr=member;
    while (ts.isParenthesizedExpression(expr.parent)) expr=expr.parent;
    const parent=expr.parent;
    return ts.isDeleteExpression(parent) || ts.isPostfixUnaryExpression(parent) ||
      ts.isPrefixUnaryExpression(parent) ||
      (ts.isBinaryExpression(parent) && parent.left===expr &&
       parent.operatorToken.kind>=ts.SyntaxKind.FirstAssignment &&
       parent.operatorToken.kind<=ts.SyntaxKind.LastAssignment);
  }
  function accept(value) {
    if (!values.includes(value)) return false;
    symbols.add(value);
    return true;
  }
  function uses(id) {
    const symbol=checker.getSymbolAtLocation(id);
    if (!symbol) return [];
    return nodes.filter(n=>n!==id && ts.isIdentifier(n) && n.text===id.text &&
      (checker.getSymbolAtLocation(n)===symbol ||
       (ts.isShorthandPropertyAssignment(n.parent) &&
         checker.getShorthandAssignmentValueSymbol(n.parent)===symbol)));
  }
  function namespace(id) {
    const refs=uses(id);
    if (nodes.some(n=>ts.isExportSpecifier(n) && (n.propertyName ?? n.name).text===id.text))
      return false;
    return refs.length>0 && refs.every(n=>{
      const p=n.parent;
      if (host==='preact-compat' && ts.isElementAccessExpression(p) && p.expression===n &&
          ts.isStringLiteral(p.argumentExpression) && !p.questionDotToken &&
          ts.isCallExpression(p.parent) && p.parent.expression===p)
        return accept(p.argumentExpression.text);
      return ts.isPropertyAccessExpression(p) && p.expression===n &&
        accept(p.name.text) && !writable(p);
    });
  }
  function destructure(binding) {
    if (ts.isIdentifier(binding)) return namespace(binding);
    return ts.isObjectBindingPattern(binding) && binding.elements.length>0 &&
      binding.elements.every(e=>!e.dotDotDotToken && !e.initializer && ts.isIdentifier(e.name) &&
        ts.isIdentifier(e.propertyName ?? e.name) && accept((e.propertyName ?? e.name).text));
  }
  let kind;
  if (profile.namedSymbols) {
    const clause=decl.importClause, bindings=clause?.namedBindings;
    if (!ts.isImportDeclaration(decl) || decl.parent!==ast || !bindings ||
        !ts.isNamedImports(bindings) || clause.isTypeOnly || clause.name ||
        !bindings.elements.every(e=>!e.isTypeOnly && ts.isIdentifier(e.propertyName ?? e.name) &&
          values.includes((e.propertyName ?? e.name).text)) ||
        !bindings.elements.some(e=>profile.namedSymbols.includes((e.propertyName ?? e.name).text)))
      return review('outside named value scope');
    const old=existing[0]?.parent;
    if (destination==='react') {
      if (!old || !ts.isImportDeclaration(old) || old.parent!==ast || old.attributes ||
          !old.importClause?.name || old.importClause.isTypeOnly || old.importClause.namedBindings)
        return review('expected one default React import');
    } else if (old) return review('existing destination requires review');
  } else if (declaration) {
    const clause=decl.importClause, list=clause?.namedBindings;
    if (!ts.isImportDeclaration(decl) || decl.parent!==ast || clause?.name ||
        clause?.isTypeOnly || !list || !ts.isNamedImports(list) || list.elements.length!==1 ||
        nodes.some(n=>ts.isModuleDeclaration(n) || ts.isExportAssignment(n)))
      return review('ambiguous declaration');
    const entry=list.elements[0], id=entry.name;
    if (entry.isTypeOnly || (entry.propertyName ?? id).text!=='act' ||
        !ts.isIdentifier(entry.propertyName ?? id)) return review('unsupported declaration API');
    const refs=uses(id);
    if (!refs.length || refs.some(n=>!ts.isTypeQueryNode(n.parent) || n.parent.exprName!==n) ||
        nodes.some(n=>ts.isIdentifier(n) && n.text===id.text && n!==id &&
          n!==entry.propertyName && !refs.includes(n)))
      return review('expected only typeof references');
  } else if (existing.length && !alongsideNamespace() && !alongsideReact()) {
    const old = existing[0].parent;
    const id = old.importClause?.name;
    const bindings = decl.importClause?.namedBindings;
    if (destination!=='vue' || !id || old.importClause.isTypeOnly || old.attributes ||
        old.importClause.namedBindings || decl.importClause?.name || !bindings ||
        !ts.isNamedImports(bindings) || decl.importClause.isTypeOnly ||
        nodes.some(n=>ts.isIdentifier(n) && n.text==='nextTick' &&
          !(ts.isPropertyAccessExpression(n.parent) && n.parent.name===n)) ||
        /\/\*|\/\//.test(old.getText())) return review('existing destination import');
    const references=uses(id);
    if (!references.length || !references.every(n=>{
      const member=n.parent;
      return ts.isPropertyAccessExpression(member) && member.expression===n &&
        !member.questionDotToken && member.name.text==='nextTick' &&
        ts.isCallExpression(member.parent) && member.parent.expression===member &&
        member.getText()===id.text+'.nextTick';
    })) return review('Vue default API requires review');
    for (const n of references) edits.push([n.getStart(),n.parent.end,'nextTick']);
    edits.push([old.getStart(),old.end,'']);
    edits.push([bindings.getStart()+1,bindings.getStart()+1,' nextTick,']);
    symbols.add('nextTick');
  }
  // Keep both declarations intact. Only the verified act module path changes.
  function alongsideReact() {
    if (destination!=='react' || !ts.isImportDeclaration(decl) || decl.parent!==ast)
      return false;
    const old=existing[0].parent, prior=old.importClause, incoming=decl.importClause;
    if (!ts.isImportDeclaration(old) || old.parent!==ast || old.attributes || old.modifiers ||
        !prior || prior.isTypeOnly || !incoming || incoming.isTypeOnly || incoming.name ||
        !incoming.namedBindings || !ts.isNamedImports(incoming.namedBindings) ||
        incoming.namedBindings.elements.length!==1) return false;
    const entry=incoming.namedBindings.elements[0], imported=entry.propertyName ?? entry.name;
    if (entry.isTypeOnly || !ts.isIdentifier(imported) || imported.text!=='act') return false;
    const list=prior.namedBindings;
    if (!list) return !!prior.name;
    return ts.isNamedImports(list) && list.elements.length>0 &&
      list.elements.every(e=>!e.isTypeOnly && (e.propertyName ?? e.name).text!=='act');
  }
  // Named bindings can coexist with a namespace import without rewriting its uses.
  function alongsideNamespace() {
    const old=existing[0].parent, ns=old.importClause, incoming=decl.importClause;
    return ts.isImportDeclaration(old) && old.parent===ast && !old.attributes &&
      ns && !ns.isTypeOnly && !ns.name && ns.namedBindings &&
      ts.isNamespaceImport(ns.namedBindings) && ts.isImportDeclaration(decl) &&
      decl.parent===ast && incoming && !incoming.name && !incoming.isTypeOnly &&
      incoming.namedBindings && ts.isNamedImports(incoming.namedBindings) &&
      incoming.namedBindings.elements.every(e=>!e.isTypeOnly &&
        values.includes((e.propertyName ?? e.name).text));
  }
  if (ts.isImportDeclaration(decl)) {
    const clause=decl.importClause;
    if (!clause || decl.attributes || decl.modifiers) return review('side effect or attributes');
    if (clause.name && (!allow_default || clause.isTypeOnly || !namespace(clause.name)))
      return review('default export requires API or plugin migration');
    const bindings=clause.namedBindings;
    kind=clause.name ? (bindings?'mixed':'default') : 'named';
    if (bindings && ts.isNamespaceImport(bindings)) {
      if (clause.isTypeOnly || !namespace(bindings.name)) return review('unverified namespace use');
      kind='namespace';
    } else if (bindings) {
      for (const entry of bindings.elements) {
        const imported=(entry.propertyName ?? entry.name).text;
        if (types.includes(imported)) {
          if (!/\.[cm]?tsx?$/i.test(name) ||
              !uses(entry.name).every(n=>ts.isTypeReferenceNode(n.parent) && n.parent.typeName===n))
            return review('unverified type use');
          if (!entry.isTypeOnly && !clause.isTypeOnly)
            edits.push([entry.getStart(),entry.getStart(),'type ']);
          symbols.add(imported);
        } else if (!accept(imported)) return review('unverified named export');
      }
    }
  } else if (ts.isExportDeclaration(decl)) {
    const entries=decl.exportClause;
    if (decl.isTypeOnly || decl.attributes || !entries || !ts.isNamedExports(entries) ||
        !entries.elements.every(e=>!e.isTypeOnly && ts.isIdentifier(e.propertyName ?? e.name) &&
          accept((e.propertyName ?? e.name).text))) return review('unverified re-export');
    kind='reexport';
  } else if (isLoader(decl)) {
    const common=isRequire(decl.expression);
    kind=common?'require':'dynamic';
    if (decl.arguments.length!==1 || decl.arguments[0]!==spec || decl.questionDotToken ||
        (common && checker.getSymbolAtLocation(decl.expression)?.declarations?.length))
      return review('shadowed loader or extra arguments');
    let expr=decl;
    if (!common) {
      if (!ts.isAwaitExpression(expr.parent)) return review('dynamic import must be awaited');
      expr=expr.parent;
    }
    while (ts.isParenthesizedExpression(expr.parent)) expr=expr.parent;
    const parent=expr.parent;
    if (ts.isPropertyAccessExpression(parent) && parent.expression===expr) {
      if (writable(parent)) return review('module member write');
      if (!accept(parent.name.text)) return review('unverified member export');
    } else if (!ts.isVariableDeclaration(parent) || parent.initializer!==expr ||
               !(parent.parent.flags & ts.NodeFlags.Const) || !destructure(parent.name)) {
      return review('unverified module binding');
    }
  } else return review('unsupported reference');
  if (!symbols.size) return review('no verified exports');
  let output=source;
  for (const [start,end,text] of edits.sort((a,b)=>b[0]-a[0]))
    output=output.slice(0,start)+text+output.slice(end);
  if (ts.createSourceFile(name,output,ts.ScriptTarget.Latest,true).parseDiagnostics.length)
    return review('invalid output');
  return {kind,symbols:[...symbols].sort(),output};
}

const results={};
for (const [name,source] of Object.entries(files)) {
  const result=scan(name,source);
  if (result.output && scan(name,result.output).output) throw Error('Unstable import edit');
  results[name]=result;
}
process.stdout.write(JSON.stringify(results));
