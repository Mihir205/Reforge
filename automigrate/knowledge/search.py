"""Filter before scoring. Model-backed modes use only locally installed weights."""

from array import array
from collections import Counter
from functools import lru_cache
import math
import re

from .store import passages

EMBEDDER = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER = "BAAI/bge-reranker-v2-m3"
MODES = ("baseline", "bm25", "hybrid", "rerank")


def tokens(text):
    return Counter(re.findall(r"[\w]+", text.casefold()))


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(EMBEDDER, device="cpu", local_files_only=True)


@lru_cache(maxsize=1)
def cross_encoder():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANKER, device="cpu", local_files_only=True, max_length=256)


def vectors(db, rows):
    cached = {key: array("f", blob) for key, blob in db.execute(
        "SELECT id,embedding FROM passages WHERE model=?", (EMBEDDER,))}
    missing = [r for r in rows if r["passage_id"] not in cached]
    if missing:
        matrix = encoder().encode([r["body"] for r in missing], normalize_embeddings=True)
        for row, vector in zip(missing, matrix, strict=True):
            key = row["passage_id"]
            cached[key] = array("f", vector)
            db.execute("UPDATE passages SET embedding=?,model=? WHERE id=?",
                       (cached[key].tobytes(), EMBEDDER, key))
    return [cached[r["passage_id"]] for r in rows]


def lexical(query, rows, baseline):
    words = tokens(query)
    docs = [tokens(row["body"]) for row in rows]
    frequency = Counter(word for doc in docs for word in doc.keys())
    average = max(1, sum(doc.total() for doc in docs) / len(docs))
    for doc in docs:
        score = 0
        for word in words.keys() & doc.keys():
            df = frequency[word]
            idf = math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
            norm = 1.2 * (0.25 + 0.75 * doc.total() / average)
            score += 1 if baseline else idf * doc[word] * 2.2 / (doc[word] + norm)
        yield score


def search(db, query, framework="angular", *, migration=None, source=None, target=None,
           mode="bm25", limit=3, backend="sqlite"):
    if mode not in MODES or not tokens(query) or limit < 1:
        raise ValueError("Provide a search phrase, supported mode and positive result count")
    rows = list(passages(db, framework, migration, source, target))
    if not rows:
        return []
    scores = list(lexical(query, rows, mode == "baseline"))
    ranked = sorted((i for i, s in enumerate(scores) if s), key=lambda i: -scores[i])
    if mode in ("hybrid", "rerank"):
        matrix = vectors(db, rows)
        vector = encoder().encode(query, normalize_embeddings=True)
        if backend == "chroma":
            dense = chroma_ranking(matrix, vector)
        else:
            # Both vectors are normalized, so their dot product is cosine similarity.
            dense = sorted(range(len(matrix)), key=lambda i: -sum(
                a * float(b) for a, b in zip(matrix[i], vector, strict=True)))
        # Reciprocal rank fusion keeps the two scoring scales independent.
        scores = [0.0] * len(rows)
        for order in (ranked, dense):
            for rank, index in enumerate(order, 1):
                scores[index] += 1 / (60 + rank)
        ranked = sorted(range(len(rows)), key=lambda i: -scores[i])
        if mode == "rerank":
            candidates = ranked[:max(10, limit)]
            pairs = [(query, rows[i]["body"]) for i in candidates]
            for i, value in zip(candidates, cross_encoder().predict(pairs), strict=True):
                scores[i] = float(value)
            ranked = sorted(candidates, key=lambda i: -scores[i])
    return [dict(rows[i], score=round(scores[i], 6)) for i in ranked[:limit]]


def chroma_ranking(matrix, vector):
    import chromadb
    from chromadb.config import Settings
    from uuid import uuid4

    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    collection = client.create_collection("passages-" + uuid4().hex, embedding_function=None)
    try:
        collection.add(ids=[str(i) for i in range(len(matrix))],
                       embeddings=[v.tolist() for v in matrix])
        result = collection.query(query_embeddings=[vector.tolist()], n_results=len(matrix))
        return [int(key) for key in result["ids"][0]]
    finally:
        client.delete_collection(collection.name)
