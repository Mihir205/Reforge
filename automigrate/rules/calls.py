"""Infer and replay a consistent, binding-preserving named import rename."""

import difflib
import json
from hashlib import sha256

from tree_sitter import Parser

from automigrate.analysis.compare import LANGUAGES, differences, grammar
from automigrate.analysis.index import inventory

from .call_schema import Argument, CallCandidate, CallExample
from .schema import Evidence

SCRIPT = {"typescript", "tsx", "javascript"}


def nodes(root):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def tree(source, language):
    root = Parser(grammar(language)).parse(source.encode()).root_node
    if root.has_error:
        raise ValueError("Invalid syntax. Review manually.")
    return root


def imports(root, host=None):
    for stmt in root.named_children:
        if stmt.type != "import_statement":
            continue
        source = stmt.child_by_field_name("source")
        if not source:
            continue
        package = source.text.decode()[1:-1]
        if host is None or host == package:
            yield stmt, package


def binding(stmt):
    specs = [n for n in nodes(stmt) if n.type == "import_specifier"]
    if len(specs) != 1 or any(
        n.type in {"type", "namespace_import", "import_attribute"} for n in nodes(stmt)
    ):
        return None
    spec = specs[0]
    if spec.child_by_field_name("alias") or len(spec.parent.parent.named_children) != 1:
        return None
    return spec.child_by_field_name("name")


def rewrite(source, language, host, symbol, replacement, arity=None):
    root = tree(source, language)
    matches = list(imports(root, host))
    if not matches:
        return source, []
    name = binding(matches[0][0])
    if len(matches) != 1 or not name or name.text.decode() != symbol:
        if any(n.text.decode() == symbol for stmt, _ in matches for n in nodes(stmt)):
            raise ValueError("Ambiguous import")
        return source, []
    offsets = [name]
    arguments = []
    previous_call_end = -1
    for node in nodes(root):
        if (
            node.type
            not in {
                "identifier",
                "type_identifier",
                "shorthand_property_identifier",
                "shorthand_property_identifier_pattern",
            }
            or node == name
        ):
            continue
        text = node.text.decode()
        if "\\" in text or text == replacement:
            raise ValueError("Escaped identifier or target name collision")
        if text != symbol:
            continue
        call = node.parent
        if call.type != "call_expression" or call.child_by_field_name("function") != node:
            raise ValueError("Shadowed or indirect binding")
        args = call.child_by_field_name("arguments")
        if (
            not args
            or args.type != "arguments"
            or any(c.type in {"optional_chain", "type_arguments"} for c in call.children)
        ):
            raise ValueError("Unsupported call form")
        values = [c for c in args.named_children if c.type != "comment"]
        if any(c.type == "spread_element" for c in values) or (
            arity is not None and len(values) != arity
        ):
            raise ValueError("Unexpected argument shape")
        # Preorder traversal encounters the outer call before its arguments.
        if node.start_byte < previous_call_end:
            raise ValueError("Nested calls require review")
        previous_call_end = call.end_byte
        arguments.append([(v.type, v.text) for v in values])
        offsets.append(node)
    if not arguments:
        raise ValueError("No direct calls")
    data = source.encode()
    for node in sorted(offsets, key=lambda n: n.start_byte, reverse=True):
        data = data[: node.start_byte] + replacement.encode() + data[node.end_byte :]
    output = data.decode()
    tree(output, language)
    return output, arguments


def infer(examples):
    scope = None
    observed = []
    for pair in examples:
        old, new = tree(pair.before, pair.language), tree(pair.after, pair.language)
        edits = differences(old, new, pair.language)
        if not edits or any(e["operation"] != "rename" or e["ambiguous"] for e in edits):
            raise ValueError("Only unambiguous identifier renames are supported")
        names = {(e["before"]["text"], e["after"]["text"]) for e in edits}
        if len(names) != 1:
            raise ValueError("Conflicting renames")
        symbol, replacement = names.pop()
        hosts = [
            host
            for stmt, host in imports(old)
            if (n := binding(stmt)) and n.text.decode() == symbol
        ]
        if len(hosts) != 1 or (scope and scope != (hosts[0], symbol, replacement)):
            raise ValueError("Expected one consistent named package import")
        scope = hosts[0], symbol, replacement
        output, args = rewrite(pair.before, pair.language, *scope)
        if output != pair.after:
            raise ValueError("Examples must preserve arguments and unrelated code")
        observed.extend(args)
    if not scope or len(observed) < 2 or len({tuple(row) for row in observed}) < 2:
        raise ValueError("Provide two calls with distinct argument expressions")
    if len({len(row) for row in observed}) != 1:
        raise ValueError("Inconsistent arity")
    slots = [
        Argument(slot=i, observed_types=sorted({row[i][0] for row in observed}))
        for i in range(len(observed[0]))
    ]
    distinct = len({tuple(row) for row in observed})
    score = round(0.5 + 0.1 * min(distinct, 4) + (0.05 if len(examples) > 1 else 0), 2)
    return dict(
        host=scope[0],
        symbol=scope[1],
        replacement=scope[2],
        arguments=slots,
        occurrences=len(observed),
        confidence=score,
    )


def derive(before, after, framework, source, target, rule_id):
    def files(root):
        if root.is_file():
            return {"": root}
        return {p.relative_to(root).as_posix(): p for p in inventory(root)}

    old, new = files(before), files(after)
    if old.keys() != new.keys():
        raise ValueError("Before and after paths must match")
    examples, evidence = [], []
    for name in sorted(old):
        paths = old[name], new[name]
        left, right = [p.read_bytes() for p in paths]
        if left == right:
            continue
        lang = LANGUAGES.get(paths[0].suffix.lower())
        if lang not in SCRIPT or LANGUAGES.get(paths[1].suffix.lower()) != lang:
            raise ValueError("Expected paired JavaScript or TypeScript files")
        examples.append(
            CallExample(
                path=name or paths[0].name,
                language=lang,
                before=left.decode(),
                after=right.decode(),
            )
        )
        for p, data in zip(paths, (left, right), strict=True):
            evidence.append(
                Evidence(origin=str(p.resolve()), digest=sha256(data).hexdigest(), line=1)
            )
    facts = infer(examples)
    return CallCandidate(
        id=rule_id,
        version=1,
        framework=framework,
        source_version=source,
        target_version=target,
        selector=f"{framework}:{source}:{target}:{facts['symbol']}",
        examples=examples,
        evidence=evidence,
        **facts,
    )


def validate(rule):
    if any(getattr(rule, k) != v for k, v in infer(rule.examples).items()):
        raise ValueError("Candidate does not reproduce its evidence")
    digests = [sha256(s.encode()).hexdigest() for e in rule.examples for s in (e.before, e.after)]
    if digests != [e.digest for e in rule.evidence]:
        raise ValueError("Evidence digest mismatch")
    return dict(schema=True, examples=len(rule.examples), occurrences=rule.occurrences)


def transform(rule, source, lang):
    return rewrite(source, lang, rule.host, rule.symbol, rule.replacement, len(rule.arguments))[0]


def exercise(rule, checks):
    old, new = rule.symbol, rule.replacement
    args = ", ".join(f"heldOut.value{i}" for i in range(len(rule.arguments)))

    def sample(name):
        return f"import {{ {name} }} from '{rule.host}';\n{name}({args});"

    held = sample(old)
    if any(e.before == held for e in rule.examples):
        raise ValueError("Held-out example overlaps training data")
    for text, lang in [(held, "typescript"), *((e.before, e.language) for e in rule.examples)]:
        result = transform(rule, text, lang)
        if (text == held and result != sample(new)) or transform(rule, result, lang) != result:
            raise ValueError("Held-out example or second pass failed")
    cases = [
        held + f"\nconst {new}=1;",
        held + f"\nuse({old});",
        held + f"\n{old}(...items);",
        held.replace("import {", "import type {"),
        held.replace(rule.host, "./unrelated"),
    ]
    for negative in cases:
        try:
            out = transform(rule, negative, "typescript")
        except ValueError:
            continue
        if out != negative:
            raise ValueError("Negative case changed")
    return dict(checks, negatives=len(cases), held_out=True, idempotence=True)


def preview(rule, project):
    manifest = project / "node_modules" / rule.host / "package.json"
    if json.loads(manifest.read_text(encoding="utf8")).get("version") != rule.source_version:
        raise ValueError("Installed package differs from the source version")
    changes, review = {}, []
    for path in inventory(project):
        lang = LANGUAGES.get(path.suffix.lower())
        if lang not in SCRIPT:
            continue
        name = path.relative_to(project).as_posix()
        try:
            text = path.read_bytes().decode()
            if rule.host not in text:
                continue
            output = transform(rule, text, lang)
        except ValueError as exc:
            review.append(dict(file=name, reason=str(exc)))
            continue
        if output != text:
            changes[name] = "".join(
                difflib.unified_diff(
                    text.splitlines(True), output.splitlines(True), fromfile=name, tofile=name
                )
            )
    return dict(changes={} if review else changes, review=review, blocked=bool(review))
