from automigrate.adapters.angular.dependencies import dependency_graph, target_versions


def test_peer_edges_and_targets():
    pkg = {"dependencies": {"@angular/core": "^16", "zone.js": "~0.13.0"}}
    lock = {
        "packages": {
            "node_modules/lib": {"peerDependencies": {"@angular/core": "^17"}},
            "node_modules/@angular/core": {"version": "16.2.12"},
        }
    }
    edges = dependency_graph(pkg, lock)
    assert next(e for e in edges if e["kind"] == "peer")["compatible"] is False
    assert target_versions(pkg, 20) == {"@angular/core": "20.3.0", "zone.js": "0.15.1"}
