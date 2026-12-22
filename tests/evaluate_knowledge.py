"""Run with python -m tests.evaluate_knowledge after caching the retrieval models."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from automigrate.knowledge.search import MODES, search
from automigrate.knowledge.store import bundled, database

# Freeze relevance labels before scoring. Each label is a bundled heading fragment.
QUESTIONS = [
    ("angular", "How do I replace ngIf with a fallback?", "@if"),
    ("angular", "How can I keep item identity in a loop with trackBy?", "@for"),
    ("angular", "What replaces ngSwitchCase and ngSwitchDefault?", "@switch"),
    ("angular", "How do I bootstrapApplication with providers?", "Bootstrapping"),
    ("angular", "How can I lazy load a route?", "Routing"),
    ("angular", "How do I remove declarations from NgModule?", "Making a Component"),
    ("react", "How do I initialize this.state?", "State"),
    ("react", "Which hook handles componentWillUnmount cleanup?", "Lifecycle"),
    ("react", "How do I replace createRef?", "Refs"),
    ("react", "What replaces a pure component for memoization?", "PureComponent"),
]


def evaluate(db, mode, backend):
    started = perf_counter()
    ranks = []
    for framework, question, expected in QUESTIONS:
        results = search(db, question, framework, mode=mode, backend=backend,
                         target="20.3.0" if framework == "angular" else "18.2.0")
        ranks.append(next((pos for pos, row in enumerate(results, 1)
                           if expected in row["heading"]), 0))
    print(mode, backend, "top1", ranks.count(1), "top3", sum(map(bool, ranks)),
          "of", len(ranks), "seconds", round(perf_counter() - started, 2), flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as temp, database(Path(temp) / "bench.sqlite3") as db:
        for framework in ("angular", "react"):
            bundled(db, framework)
        for mode in MODES:
            evaluate(db, mode, "sqlite")
        evaluate(db, "hybrid", "chroma")
