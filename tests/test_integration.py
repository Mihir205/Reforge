from automigrate.adapters.registry import get_adapter
from automigrate.mcp_server.tools.apply_ast_transform import apply_ast_transform
from automigrate.rules.workflow import planning


def test_router_example(tmp_path):
    registry = get_adapter("react").get_rule_registry("router_v5_to_v6")
    source = ('import { Redirect } from "react-router-dom";\n'
              'export default function Home() { return <Redirect to="/home" />; }')
    path = tmp_path / "Home.jsx"
    path.write_text(source)
    assert registry.classify(source)[0]["classification"] == "deterministic"
    result = apply_ast_transform(str(path), rule_registry=registry)
    assert result.transformed_content == source.replace("Redirect", "Navigate").replace(
        "<Navigate", "<Navigate replace")
    assert not registry.classify(result.transformed_content)
    assert not registry.classify(source.replace("to=", "push to="))
    assert not registry.classify(source.replace("/home", "//example.com"))


def test_unknown_version(tmp_path, monkeypatch):
    monkeypatch.setattr("automigrate.rules.workflow.build_graph",
                        lambda root: dict(diagnostics=[], unresolved=[]))
    result = planning.invoke(dict(root=tmp_path))
    assert result["unsupported"] and not result["proposals"]
