"""Index current synthetic documents and retrieve their most relevant paragraphs."""

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass

STOP_WORDS = set("a an and are at can do does for have how i in is it of or that the there to was what when where with you your".split())


def terms(text):
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP_WORDS]


@dataclass(frozen=True)
class Chunk:
    id: str
    title: str
    text: str

    def as_evidence(self):
        return asdict(self)


class RagIndex:
    def __init__(self, documents):
        self.chunks = {}
        seen = set()
        for doc in documents:
            doc_id = doc["id"]
            if not re.fullmatch(r"[a-z][a-z0-9-]*", doc_id) or doc_id in seen:
                raise ValueError("invalid or duplicate document ID")
            seen.add(doc_id)
            if doc["status"] == "archived":
                continue
            if doc["status"] != "current":
                raise ValueError("document status must be current or archived")
            paragraphs = [p.strip() for p in doc["text"].split("\n\n") if p.strip()]
            if not paragraphs:
                raise ValueError("current document has no content")
            for number, text in enumerate(paragraphs, 1):
                chunk = Chunk(f"{doc_id}#{number}", doc["title"], text)
                self.chunks[chunk.id] = chunk
        if not self.chunks:
            raise ValueError("no current chunks to index")

        self._tf = {ref: Counter(terms(f"{chunk.title} {chunk.text}")) for ref, chunk in self.chunks.items()}
        self._lengths = {ref: sum(counts.values()) for ref, counts in self._tf.items()}
        self._average = sum(self._lengths.values()) / len(self.chunks) or 1
        self._df = Counter(term for counts in self._tf.values() for term in counts)

    def retrieve(self, question, *, top_k=3):
        if not 1 <= top_k <= 10:
            raise ValueError("top_k must be between 1 and 10")
        wanted = sorted(set(terms(question)))
        scored = []
        size = len(self.chunks)
        for ref, counts in self._tf.items():
            score = 0.0
            norm = 1.2 * (0.25 + 0.75 * self._lengths[ref] / self._average)
            for term in wanted:
                tf = counts[term]
                if tf:
                    df = self._df[term]
                    idf = math.log1p((size - df + 0.5) / (df + 0.5))
                    score += idf * tf * 2.2 / (tf + norm)
            if score > 0:
                scored.append((-score, ref))
        return [self.chunks[ref] for _, ref in sorted(scored)[:top_k]]
