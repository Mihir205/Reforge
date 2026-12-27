"""Read-only syntax comparison. Findings are observations, never executable rules."""

from collections import defaultdict
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path

import tree_sitter_html
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Parser

from .graph import build_graph, impact
from .index import SUFFIXES, inventory

GRAMMARS = {
    "javascript": tree_sitter_javascript.language,
    "typescript": tree_sitter_typescript.language_typescript,
    "tsx": tree_sitter_typescript.language_tsx,
    "python": tree_sitter_python.language,
    "html": tree_sitter_html.language,
}
LANGUAGES = {
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs"), "javascript"),
    **dict.fromkeys((".ts", ".mts", ".cts"), "typescript"),
    ".tsx": "tsx",
    ".py": "python",
    ".html": "html",
    ".vue": "html",
}
IDENTIFIERS = {
    "identifier",
    "property_identifier",
    "type_identifier",
    "shorthand_property_identifier",
}


@cache
def grammar(name):
    return Language(GRAMMARS[name]())


def children(node):
    return [c for c in node.children if c.type != "comment"]


def site(node):
    if node is None:
        return None
    line, col = node.start_point
    return dict(kind=node.type, line=line + 1, column=col + 1, text=node.text.decode("utf8"))


def call_context(node):
    """Keep argument expressions separate from a changed callee."""
    current = node
    while current.parent and current.parent.type in {"member_expression", "attribute"}:
        current = current.parent
    call = current.parent
    if (
        call
        and call.type in {"call_expression", "call"}
        and call.child_by_field_name("function") == current
    ):
        args = call.child_by_field_name("arguments")
        if args:
            return [site(child) for child in args.named_children if child.type != "comment"]
    return None


def differences(old, new, language):
    changes = []

    @cache
    def key(node):
        parts = children(node)
        return node.type, tuple(key(c) for c in parts) if parts else (
            node.text if not node.child_count else b""
        )

    def anchor(node):
        if node.type == "expression_statement" and node.named_child_count:
            node = node.named_child(0)
        if node.type in {"call_expression", "call"}:
            arguments = node.child_by_field_name("arguments")
            if arguments:
                return node.type, key(arguments)
        return node.type

    def embedded(node):
        tag = node.parent.children[0].text.lower()
        dialect = "javascript"
        if b"tsx" in tag:
            dialect = "tsx"
        elif b"lang=" in tag and b"ts" in tag:
            dialect = "typescript"
        line, column = node.start_point
        padded = b"\n" * line + b" " * column + node.text
        return Parser(grammar(dialect)).parse(padded).root_node

    def record(kind, left, right, ambiguous=False):
        change = dict(operation=kind, before=site(left), after=site(right), ambiguous=ambiguous)
        if left and right:
            first, second = call_context(left), call_context(right)
            if first is not None and second is not None:
                change["arguments"] = dict(before=first, after=second)
        changes.append(change)

    def visit(left, right):
        if key(left) == key(right):
            return
        if (
            language == "html"
            and left.type == right.type == "raw_text"
            and (left.parent.type == right.parent.type == "script_element")
        ):
            script_a, script_b = embedded(left), embedded(right)
            if script_a.has_error or script_b.has_error:
                record("edit", left, right, True)
            else:
                visit(script_a, script_b)
            return
        a, b = children(left), children(right)
        if left.type != right.type or not a or not b:
            rename = left.type == right.type and left.type in IDENTIFIERS
            record("rename" if rename else "edit", left, right)
            return
        matcher = SequenceMatcher(None, [key(c) for c in a], [key(c) for c in b], autojunk=False)
        start = len(changes)
        for op, i, j, k, end in matcher.get_opcodes():
            if op == "equal":
                continue
            removed, added = a[i:j], b[k:end]
            if not removed or not added:
                for c in removed:
                    record("delete", c, None)
                for c in added:
                    record("add", None, c)
            elif len(removed) == len(added) == 1:
                visit(removed[0], added[0])
            elif [anchor(n) for n in removed] == [anchor(n) for n in added] and len(
                {anchor(n) for n in removed}
            ) == len(removed):
                for x, y in zip(removed, added, strict=True):
                    visit(x, y)
            else:
                # Multiple plausible alignments must not teach a false rename.
                del changes[start:]
                record("edit", left, right, True)
                return

    try:
        visit(old, new)
    finally:
        key.cache_clear()
    return changes


def parse(path, language):
    source = path.read_bytes().decode("utf-8-sig").encode("utf8")
    return Parser(grammar(language)).parse(source).root_node


def snapshot(root):
    if root.is_file():
        if root.suffix.lower() not in LANGUAGES:
            raise ValueError(f"Unsupported source file: {root.name}")
        return {"": root}, None
    files = {
        p.relative_to(root).as_posix(): p
        for p in inventory(root)
        if p.suffix.lower() in LANGUAGES and not p.name.endswith((".min.js", ".generated.ts"))
    }
    graph = (
        build_graph(root, persist=False)
        if any(p.suffix.lower() in SUFFIXES for p in files.values())
        else None
    )
    return files, graph


def compare(before: Path, after: Path):
    if before.is_file() != after.is_file():
        raise ValueError("Supply two files or two directories")
    old, prior = snapshot(before)
    new, current = snapshot(after)
    changes, review = [], []
    patterns = defaultdict(list)
    for side, graph in (("before", prior), ("after", current)):
        if graph:
            review.extend(dict(side=side, **item) for item in graph["unresolved"])
            review.extend(dict(side=side, reason=message) for message in graph["diagnostics"])
    for name in sorted(old.keys() | new.keys()):
        left, right = old.get(name), new.get(name)
        path = left or right
        label = name or path.name
        language = LANGUAGES[path.suffix.lower()]
        if right and LANGUAGES[right.suffix.lower()] != language:
            raise ValueError("File pairs must use the same grammar")
        a = parse(left, language) if left else None
        b = parse(right, language) if right else None
        invalid = False
        for side, node in (("before", a), ("after", b)):
            if node is None or not node.has_error:
                continue
            invalid = True
            while not node.is_error and not node.is_missing:
                child = next((c for c in node.children if c.has_error), None)
                if child is None:
                    break
                node = child
            line, column = node.start_point
            review.append(
                dict(
                    file=label,
                    side=side,
                    line=line + 1,
                    column=column + 1,
                    reason="Syntax error. Structural matching skipped.",
                )
            )
        if invalid:
            continue
        if a is None or b is None:
            edits = [
                dict(
                    operation="add" if b else "delete",
                    before=site(a),
                    after=site(b),
                    ambiguous=False,
                )
            ]
        else:
            edits = differences(a, b, language)
        if not edits:
            continue
        affected = {label}
        for graph in (prior, current):
            if graph and name in graph["files"]:
                affected.update(impact(graph, name)["affected"])
        for edit in edits:
            if edit["ambiguous"]:
                review.append(
                    dict(
                        file=label, reason="Ambiguous sibling changes", line=edit["before"]["line"]
                    )
                )
            elif edit["operation"] == "rename":
                key = (
                    language,
                    edit["before"]["kind"],
                    edit["before"]["text"],
                    edit["after"]["text"],
                )
                patterns[key].append(
                    dict(
                        file=label,
                        line=edit["before"]["line"],
                        column=edit["before"]["column"],
                        arguments=edit.get("arguments"),
                    )
                )
        changes.append(
            dict(
                file=label,
                after_file=(name or right.name) if right else None,
                language=language,
                affected=sorted(affected),
                edits=edits,
            )
        )
    repeated = [
        dict(language=k[0], kind=k[1], before=k[2], after=k[3], occurrences=v)
        for k, v in sorted(patterns.items())
        if len(v) > 1
    ]
    return dict(changes=changes, patterns=repeated, review=review)
