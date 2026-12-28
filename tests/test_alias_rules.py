import os

import pytest

from automigrate.adapters.registry import get_adapter
from automigrate.rules.browser import compare_browser
from automigrate.rules.learn import DEFAULTS, learn
from automigrate.rules.promotion import eligible
from automigrate.rules.registry import registry
from automigrate.rules.validation import exercise
from tests.release.learning_benchmark import alias_rule


def test_alias_scope_and_guards():
    alias = alias_rule()
    transform = get_adapter("angular").apply_candidate
    source = '  <div class="card"\n *ngIf="account?.owner as owner">{{owner.name}}</div>\n'
    result = transform(alias, source)
    assert result == '  @if (account?.owner; as owner) { <div class="card">{{owner.name}}</div> }\n'
    assert transform(alias, result) == result
    plain = learn("plain", DEFAULTS, alias.evidence)
    assert transform(plain, source) == source
    for text in (
        DEFAULTS[0].before,
        '<div *ngIf="data | async as item">{{item}}</div>',
        '<div *ngIf="data as item; else waiting">{{item}}</div>',
        '<div *ngIf="data as item" #item>{{item}}</div>',
        '<p *ngIf="data as item">{{item}}</p>',
    ):
        assert transform(alias, text) == text
    with pytest.raises(ValueError, match="Manual review"):
        eligible(alias)
    with pytest.raises(ValueError, match="separately"):
        learn("mixed", [alias.examples[0], DEFAULTS[0]], alias.evidence)
    altered = alias.examples[0].model_copy(
        update={"after": alias.examples[0].after.replace("as p)", "as other)")}
    )
    with pytest.raises(ValueError, match="preserving"):
        learn("renamed", [altered, alias.examples[1]], alias.evidence)


def test_alias_compiles_and_renders(tmp_path):
    rule = alias_rule()
    with registry(tmp_path / "rules.db") as db:
        assert exercise(db, rule)["render_states"] == 2
    if os.getenv("REFORGE_BROWSER_TESTS") == "1":
        assert compare_browser(rule)["browser_states"] == 3
