import json

from tests.release.real_world import EXTRA, HERE, PROJECTS, REPORT, classify


def test_baseline_preserves_every_original_file():
    original = json.loads((HERE / "upstream-results.json").read_text(encoding="utf8"))
    report = json.loads(REPORT.read_text(encoding="utf8"))
    assert sum(p["matched"] for p in report["baseline"].values()) == 131
    for framework, (_, _, digest) in PROJECTS.items():
        old = original[framework]
        summary = report["baseline"][framework]
        assert summary["sha256"] == digest == old["sha256"]
        files = summary["files"]
        assert set(files) == set(old["changed"] + old["unchanged"])
        assert summary["matched"] == sum(summary["counts"].values()) == len(files)
        for name, row in files.items():
            assert row["reason"] and row["edited"] == (name in old["changed"])
            assert row["status"] in {"changed", "review", "unsupported", "excluded"}
    extra = report["expansion"]["react"]
    assert extra["sha256"] == EXTRA[2]
    assert extra["matched"] > 0


def test_template_classification():
    result = classify(
        "angular",
        {
            "active.html": '<section><div *ngIf="user">One</div><p *ngIf="ok">Two</p></section>',
            "comment.html": '<!-- <div *ngIf="x"></div> -->',
            "demo/src/public/releases/1.x/sample.html": '<div *ngIf="x"></div>',
            "invalid.html": '<div *ngIf="a +">broken</div>',
        },
        set(),
    )
    assert len(result["active.html"]["sites"]) == 2
    assert "nested conditional" in result["active.html"]["reason"]
    assert result["comment.html"]["status"] == "excluded"
    assert "archived" in result["demo/src/public/releases/1.x/sample.html"]["reason"]
    assert result["invalid.html"]["status"] == "review"


def test_import_classification():
    result = classify(
        "vue",
        {
            "mixed.ts": "import Vue, { provide } from '@vue/composition-api';",
            "legacy.js": "const api = require('@vue/composition-api');",
            "types.d.ts": "import { ref } from '@vue/composition-api';",
            "ok.ts": "import { ref } from '@vue/composition-api';",
            "comment.js": "// require('@vue/composition-api')",
        },
        {"ok.ts"},
    )
    assert "default binding" in result["mixed.ts"]["reason"]
    assert "untrained binding" in result["mixed.ts"]["reason"]
    assert "CommonJS" in result["legacy.js"]["reason"]
    assert result["types.d.ts"]["status"] == "review"
    assert result["ok.ts"]["status"] == "changed"
    assert result["comment.js"]["status"] == "excluded"
