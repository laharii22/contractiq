"""In-memory clause retrieval. Embeddings are computed locally and cached per index."""
import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from contractiq.clauses import Clause

Embedder = Callable[[str], list[float]]


@dataclass(frozen=True)
class Hit:
    clause: Clause
    score: float


def _tokens(text: str):
    return re.findall(r"\w+", text.casefold())


def _unit(vector):
    norm = math.hypot(*vector)
    if not math.isfinite(norm) or not norm:
        raise ValueError("Expected a finite, nonzero embedding.")
    return [x / norm for x in vector]


class ClauseIndex:
    def __init__(self, clauses: list[Clause], embed: Embedder | None = None):
        self.clauses = tuple(clauses)
        self.counts = [Counter(_tokens(c.text)) for c in clauses]
        self.df = Counter(token for counts in self.counts for token in counts)
        self.lengths = [counts.total() for counts in self.counts]
        self.average = sum(self.lengths) / max(len(clauses), 1)
        self.embed = embed
        self.vectors = None

    def _bm25(self, query):
        n = len(self.clauses)
        weights = {
            t: math.log1p((n - self.df[t] + 0.5) / (self.df[t] + 0.5))
            for t in dict.fromkeys(_tokens(query)) if self.df[t]
        }
        for counts, length in zip(self.counts, self.lengths):
            # BM25 k1=1.5, b=0.75
            penalty = 1.5 * (0.25 + 0.75 * length / (self.average or 1))
            yield sum(w * counts[t] * 2.5 / (counts[t] + penalty) for t, w in weights.items())

    def _cosine(self, query):
        if self.embed is None:
            raise ValueError("Semantic and hybrid searches require an embedder.")
        if self.vectors is None:
            self.vectors = [_unit(self.embed(c.text)) for c in self.clauses]
        target = _unit(self.embed(query))
        return [math.sumprod(target, vector) for vector in self.vectors]

    def search(self, query: str, *, mode: str = "hybrid", k: int = 5) -> list[Hit]:
        if not query.strip() or k < 1 or mode not in {"keyword", "semantic", "hybrid"}:
            raise ValueError("Expected a question, positive k and valid retrieval mode.")
        if not self.clauses:
            return []
        scores = Counter()
        for method, scorer in (("keyword", self._bm25), ("semantic", self._cosine)):
            if mode not in (method, "hybrid"):
                continue
            ranked = sorted(enumerate(scorer(query)), key=lambda pair: -pair[1])
            for rank, (index, score) in enumerate(ranked, 1):
                if score > 0:
                    scores[index] += 1 / (60 + rank) if mode == "hybrid" else score
        order = sorted(scores, key=lambda i: (-scores[i], i))
        return [Hit(self.clauses[i], scores[i]) for i in order[:k]]
