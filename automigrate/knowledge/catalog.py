"""Reviewed upstream paths. Fetch source text only, never import downloaded code."""

from dataclasses import dataclass

RAW = "https://raw.githubusercontent.com/"
REACT = RAW + "reactjs/react.dev/3d9862bce9612a3aefb110d6e1f623e907e8bce2/"
VUE = RAW + "vuejs/v3-migration-guide/0deb64017c39bcc50787b25596783b9825e956a4/"
REACT_MOD = RAW + "reactjs/react-codemod/5207d594fad6f8b39c51fd7edd2bcb51047dc872/transforms/"
VUE_MOD = RAW + "vuejs/vue-codemod/7d2361474bf95de65e524d8d5696eb34484fcdaa/transformations/"


@dataclass(frozen=True)
class Source:
    kind: str
    url: str
    migration: str = "general"


@dataclass(frozen=True)
class Collection:
    source: str
    target: str
    sources: tuple[Source, ...]


CATALOG = {
    "react": Collection(
        "18.3.1",
        "19.2.4",
        (
            Source("guide", REACT + "src/content/blog/2024/04/25/react-19-upgrade-guide.md"),
            Source("deprecation", REACT + "src/content/warnings/react-dom-test-utils.md"),
            Source("codemod", REACT_MOD + "replace-act-import.ts", "move_import"),
            *(
                Source(
                    "example",
                    REACT_MOD + "__testfixtures__/replace-act-import/" + f"{case}.{side}.js",
                    "move_import",
                )
                for case in ("named-import", "named-import-2")
                for side in ("input", "output")
            ),
            Source("release", "https://api.github.com/repositories/10270250/releases/tags/v19.2.4"),
        ),
    ),
    "vue": Collection(
        "2.7.16",
        "3.5.22",
        (
            Source("guide", VUE + "src/breaking-changes/global-api.md", "createApp"),
            Source("guide", VUE + "src/breaking-changes/index.md"),
            Source("codemod", VUE_MOD + "new-vue-to-create-app.ts", "createApp"),
            Source("example", VUE_MOD + "__tests__/new-vue-to-create-app.spec.ts", "createApp"),
            Source("release", "https://api.github.com/repos/vuejs/core/releases/tags/v3.5.22"),
        ),
    ),
}


def download(client, item, version):
    response = client.get(item.url).raise_for_status()
    if item.kind == "release":
        release = response.json()
        if not isinstance(release, dict) or release.get("tag_name") != "v" + version:
            raise ValueError(f"Unexpected release for {item.url}")
        text = release.get("body")
    else:
        text = response.content.decode("utf-8-sig")
    if (
        not isinstance(text, str)
        or not text.strip()
        or text.lstrip().lower().startswith(("<!doctype html", "<html"))
    ):
        raise ValueError(f"Invalid migration source: {item.url}")
    return text
