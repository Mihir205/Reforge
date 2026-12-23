import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from automigrate.adapters.npm_upgrade import NpmUpgrade
from automigrate.adapters.registry import upgrade_plugins
from automigrate.cli import main


@pytest.mark.parametrize(
    ("framework", "source", "expected"),
    [
        (
            "react",
            "import DOM from 'react-dom';\r\nDOM.render(<App/>, el);",
            "import { createRoot } from 'react-dom/client';\r\ncreateRoot(el).render(<App/>);",
        ),
        (
            "vue",
            "import Vue from 'vue';\r\nnew Vue({ render: h => h(App) }).$mount('#app');",
            "import { createApp } from 'vue';\r\ncreateApp(App).mount('#app');",
        ),
    ],
)
def test_upgrade_plugin(tmp_path, monkeypatch, framework, source, expected):
    plugin = upgrade_plugins()[framework]()
    current, target = plugin.packages
    app = tmp_path / "app"
    out = tmp_path / "out"
    (app / "src").mkdir(parents=True)
    entry = app / "src/main.jsx"
    entry.write_bytes(source.encode())
    versions = plugin.packages[current]
    manifest = app / "package.json"
    manifest.write_text(
        json.dumps({"scripts": {"build": "build", "test": "test"}, "dependencies": versions})
    )
    (app / "package-lock.json").write_text(
        json.dumps({"packages": {"node_modules/" + k: {"version": v} for k, v in versions.items()}})
    )
    commands = []

    def fake_npm(self, folder, env, *args):
        commands.append(args[:2])
        if args[0] in ("install", "ci"):
            for name, ver in json.loads((folder / "package.json").read_bytes())[
                "dependencies"
            ].items():
                dep = folder / "node_modules" / name
                dep.mkdir(parents=True)
                (dep / "package.json").write_text(json.dumps({"version": ver}))

    monkeypatch.setattr(NpmUpgrade, "npm", fake_npm)
    args = [
        "upgrade",
        str(app),
        "--framework",
        framework,
        "--target",
        str(target),
        "--output",
        str(out),
    ]
    runner = CliRunner()
    preview = runner.invoke(main, [*args, "--dry-run"])
    assert preview.exit_code == 0, preview.output
    assert plugin.operation in json.loads(preview.output)["diff"]
    assert not out.exists() and not commands
    result = runner.invoke(main, args)
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert rows[-1]["libraries"] == plugin.packages[target]
    assert (Path(rows[-1]["path"]) / "src/main.jsx").read_bytes() == expected.encode()
    assert entry.read_bytes() == source.encode()
    assert [cmd for cmd in commands if cmd[0] == "run"] == [("run", "build"), ("run", "test")] * 2
    assert runner.invoke(main, [*args, "--resume"]).exit_code == 0
    assert len(commands) == 6
    (app / "package-lock.json").write_text("{}")
    assert "locked" in runner.invoke(main, [*args, "--dry-run"]).output


@pytest.mark.parametrize(
    ("framework", "source"),
    [
        ("react", "import DOM from 'react-dom'; DOM.render(<A/>, el, callback);"),
        ("react", "import DOM from 'react-dom'; DOM.render(<A/>, el); DOM.flushSync(fn);"),
        ("vue", "import Vue from 'vue'; new Vue({ router, render:h=>h(App) }).$mount('#app');"),
        (
            "vue",
            "import Vue from 'vue'; const createApp = 1; "
            "new Vue({render:h=>h(App)}).$mount('#app');",
        ),
    ],
)
def test_ambiguous_mount(tmp_path, framework, source):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.jsx").write_text(source)
    with pytest.raises(ValueError, match="ambiguous"):
        upgrade_plugins()[framework]().edit(tmp_path)
