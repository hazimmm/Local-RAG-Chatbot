import math
import re
from collections import Counter

# A token is letters/digits, optionally joined by . , : - between them,
# so "0.58", "2,000", "7:30am" and "wi-fi" each stay in one piece.
TOKEN = re.compile(r"[a-z0-9]+(?:[.,:-][a-z0-9]+)*")


# Question words and glue words that match FAQ headings without carrying meaning.
STOPWORDS = frozenset(
    "a an and are as at be by can do does for from how i if in is it my of on "
    "or should that the this to was we what when where which who why will with "
    "you your".split()
)


def tokenize(text: str, drop_stopwords: bool = False) -> list[str]:
    tokens = TOKEN.findall(text.lower())
    if drop_stopwords:
        tokens = [t for t in tokens if t not in STOPWORDS]
    return tokens


class BM25:
    """Okapi BM25 over a fixed list of texts. Rebuilt whenever the corpus changes."""

    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75,
                 drop_stopwords: bool = False):
        self.k1, self.b = k1, b
        self.drop_stopwords = drop_stopwords
        self.docs = [tokenize(t, drop_stopwords) for t in texts]
        self.avg_len = sum(len(d) for d in self.docs) / len(self.docs)
        # document frequency: in how many chunks does each term appear?
        self.df: dict[str, int] = {}
        for d in self.docs:
            for term in set(d):
                self.df[term] = self.df.get(term, 0) + 1

    def idf(self, term: str) -> float:
        n, df = len(self.docs), self.df.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def score(self, query: str) -> list[float]:
        terms = tokenize(query, self.drop_stopwords)
        scores = []
        for doc in self.docs:
            tf = Counter(doc)
            s = 0.0
            for term in terms:
                f = tf.get(term, 0)
                if f == 0:
                    continue
                norm = 1 - self.b + self.b * len(doc) / self.avg_len
                s += self.idf(term) * f * (self.k1 + 1) / (f + self.k1 * norm)
            scores.append(s)
        return scores


# Switches the experiments flip; the index is rebuilt when they change.
CONFIG = {"heading": False, "stopwords": True}
_index: tuple[tuple, BM25, list[dict]] | None = None


def _get_index() -> tuple[BM25, list[dict]]:
    """Build BM25 over every chunk in Chroma; rebuild if the chunk count changed."""
    global _index
    from app.rag.vectorstore import _collection

    key = (_collection.count(), CONFIG["heading"], CONFIG["stopwords"])
    if _index is None or _index[0] != key:
        data = _collection.get()
        chunks = [
            {"text": t, "heading": m["heading"], "doc_id": m["doc_id"]}
            for t, m in zip(data["documents"], data["metadatas"])
        ]
        texts = [(c["heading"] + "\n" if CONFIG["heading"] else "") + c["text"]
                 for c in chunks]
        bm25 = BM25(texts, drop_stopwords=CONFIG["stopwords"])
        _index = (key, bm25, chunks)
    return _index[1], _index[2]


def bm25_search(query: str, k: int = 3) -> list[dict]:
    bm25, chunks = _get_index()
    scores = bm25.score(query)
    top = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:k]
    return [{**chunks[i], "score": scores[i]} for i in top]
