from automigrate.analysis.graph import build_graph, impact
from automigrate.analysis.index import build_index


def test_jsx_graph(tmp_path):
    (tmp_path / "Child.jsx").write_text("export default function Child(){ return <div/> }")
    (tmp_path / "Page.tsx").write_text(
        "import Widget from './Child';\nexport const Page = () => <><Widget/><Unknown/></>;"
    )
    data = build_graph(tmp_path)
    render = [e for e in data["edges"] if e["kind"] == "RENDERS"]
    assert [(e["owner"], e["target"], e["line"]) for e in render] == [("Page", "Child.jsx", 2)]
    assert any(u["reference"] == "Unknown" for u in data["unresolved"])
    assert impact(data, "Child.jsx")["affected"] == ["Child.jsx", "Page.tsx"]
    index = build_index(tmp_path, persist=True)
    assert index.files["Page.tsx"].components[0]["name"] == "Page"
    assert index.files["Child.jsx"].components[0]["name"] == "Child"


def test_vue_graph(tmp_path):
    (tmp_path / "Card.vue").write_text("<template><section>Test</section></template>")
    (tmp_path / "Page.vue").write_text(
        '<script setup lang="ts">\nimport MyCard from "./Card.vue";\n</script>\n'
        "<template>\n  <my-card/><Missing/>\n</template>"
    )
    (tmp_path / "main.ts").write_text("import Page from './Page.vue';")
    data = build_graph(tmp_path)
    assert not data["diagnostics"]
    assert [u["reference"] for u in data["unresolved"]] == ["Missing"]
    render = [e for e in data["edges"] if e["kind"] == "RENDERS"]
    assert [(e["source"], e["target"], e["symbol"], e["line"]) for e in render] == [
        ("Page.vue", "Card.vue", "Card", 5)
    ]
    assert impact(data, "Card.vue")["affected"] == ["Card.vue", "Page.vue", "main.ts"]
    index = build_index(tmp_path, persist=True)
    assert index.reused == 3
    assert index.files["Page.vue"].imports[0]["line"] == 2
    (tmp_path / "Page.vue").write_text("<template><div/></template>")
    assert build_index(tmp_path, persist=True).reused == 2
    assert impact(build_graph(tmp_path), "Card.vue")["affected"] == ["Card.vue"]


def test_vue_options_and_diagnostics(tmp_path):
    (tmp_path / "Card.vue").write_text("<template><p/></template>")
    (tmp_path / "Host.vue").write_text(
        "<template><Tile/><Card/></template>\n"
        "<script>import Card from './Card.vue';\n"
        "export default { components: { Tile: Card } };</script>"
    )
    (tmp_path / "Broken.vue").write_text("<template><section></template>")
    data = build_graph(tmp_path)
    assert any("Broken.vue" in message for message in data["diagnostics"])
    assert [u["reference"] for u in data["unresolved"]] == ["Card"]
    assert [e["target"] for e in data["edges"] if e["kind"] == "RENDERS"] == ["Card.vue"]
