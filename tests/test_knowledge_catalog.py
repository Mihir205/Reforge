import json

import httpx
from click.testing import CliRunner

from automigrate.cli import main


def test_sync_across_frameworks(tmp_path, monkeypatch):
    runner = CliRunner()
    base = ["docs", "--db", str(tmp_path / "cache")]
    calls = []
    broken = False

    def fetch(self, url):
        calls.append(url)
        if "/releases/tags/" in url:
            tag = url.rsplit("/", 1)[1]
            if broken and tag == "v3.5.22":
                tag = "v0.0.0"
            text = json.dumps({"tag_name": tag, "body": "release details"})
        elif url.endswith("CHANGELOG.md"):
            text = "# 20.3.0\ncurrent\n# 20.2.4\nolder"
        else:
            text = "changed" if broken else "createApp migration evidence"
        return httpx.Response(200, text=text, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "get", fetch)
    sync = [*base, "sync", "--framework", "all"]
    for _ in range(2):
        result = runner.invoke(main, sync)
        assert result.exit_code == 0, result.output
    records = json.loads(runner.invoke(main, [*base, "list"]).output)
    assert len(records) == len(set(calls))
    assert {row["framework"] for row in records} == {"angular", "react", "vue"}
    assert all(row["digest"] and row["retrieved"] for row in records)
    broken = True
    failed = runner.invoke(main, sync)
    assert failed.exit_code and "Unexpected release" in failed.output
    assert json.loads(runner.invoke(main, [*base, "list"]).output) == records

    calls.clear()
    for name, source, target in [("react", "18.3.1", "19.2.4"), ("vue", "2.7.16", "3.5.22")]:
        query = [
            *base,
            "search",
            "evidence",
            "--framework",
            name,
            "--from-version",
            source,
            "--to-version",
            target,
        ]
        hits = json.loads(runner.invoke(main, query).output)
        assert hits and all(row["framework"] == name for row in hits)
        for position in (-1, -3):
            invalid = query.copy()
            invalid[position] = "1.0.0"
            assert json.loads(runner.invoke(main, invalid).output) == []
    assert not calls
