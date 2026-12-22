import json
from unittest.mock import Mock

import httpx
import pytest
from click.testing import CliRunner

from automigrate.cli import main
from automigrate.knowledge import search as ranking
from automigrate.knowledge.store import OFFICIAL, bundled, database, ingest, sync


def test_cli_versions_provenance_and_refresh(tmp_path, monkeypatch):
    runner = CliRunner()
    def cli(*args):
        result = runner.invoke(main, ["docs", "--db", str(tmp_path / "docs.db"), *args])
        assert result.exit_code == 0, result.exception
        return result.output

    source = tmp_path / "migration.md"
    source.write_text("# Overview\n\n## Loop\nReplace oldloop with a tracked block.")
    args = ["ingest", str(source), "--kind", "example", "--source-range", ">=16,<18",
            "--target-range", ">=19,<21", "--migration", "custom"]
    cli(*args)
    cli(*args)
    monkeypatch.setattr(httpx.Client, "get", Mock(side_effect=AssertionError("network")))
    metadata, = json.loads(cli("list"))
    assert len(metadata["digest"]) == 64 and metadata["retrieved"]
    result, = json.loads(cli("search", "oldloop", "--from-version", "17", "--to-version", "20"))
    assert result["heading"] == "Loop" and result["line"] == 3
    assert result["origin"] == str(source.resolve())
    for flag, value in [("--framework", "react"), ("--from-version", "18"),
                        ("--to-version", "21"), ("--migration", "other")]:
        assert json.loads(cli("search", "oldloop", flag, value)) == []
    source.write_text("# New\nnewloop")
    cli(*args)
    assert json.loads(cli("search", "oldloop")) == []
    assert json.loads(cli("search", "newloop"))[0]["digest"] != metadata["digest"]


def test_official_refresh_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "cache"
    def response(self, url):
        text = "# 20.3.0\ncurrent\n# 20.2.4\nolder" if url.endswith("CHANGELOG.md") else "# guide"
        return httpx.Response(200, text=text, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.Client, "get", response)
    with database(path) as db:
        sync(db)
        assert db.execute("SELECT count(*) FROM sources").fetchone()[0] == len(OFFICIAL)
        assert not ranking.search(db, "older")
        assert not ranking.search(db, "current", target="19")
        assert ranking.search(db, "current", target="20.3.0")
    monkeypatch.setattr(httpx.Client, "get", Mock(side_effect=[
        response(None, "https://example.org/CHANGELOG.md"), httpx.TimeoutException("offline")]))
    with pytest.raises(httpx.TimeoutException), database(path) as db:
        sync(db)
    with database(path) as db:
        assert len(ranking.search(db, "current", limit=10)) == 1


def test_cached_embeddings_and_reranking(tmp_path, monkeypatch):
    model = Mock()
    model.encode.side_effect = lambda value, **kw: (
        [[1.0, 0.0] for _ in value] if isinstance(value, list) else [1.0, 0.0])
    monkeypatch.setattr(ranking, "encoder", lambda: model)
    reranker = Mock()
    reranker.predict.side_effect = lambda pairs: [float("trackBy" in text) for _, text in pairs]
    monkeypatch.setattr(ranking, "cross_encoder", lambda: reranker)
    with database(tmp_path / "cache") as db:
        bundled(db, "angular")
        bundled(db, "react")
        ranking.search(db, "loop", mode="hybrid")
        top = ranking.search(db, "loop", mode="rerank")[0]
        assert "trackBy" in top["body"]
        assert model.encode.call_count == 3
        assert len(reranker.predict.call_args.args[0][0]) <= 10
