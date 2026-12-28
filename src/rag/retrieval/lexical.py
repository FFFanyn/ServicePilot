"""Lexical tokens and overlap."""

from __future__ import annotations

import re
import math
from collections import Counter

from langchain_core.documents import Document


def _search_units(text: str) -> set[str]:
    """Create Chinese character n-grams and ASCII tokens for lexical recall."""
    normalized = re.sub(r"\s+", "", text.lower())
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", normalized))
    units = {chinese[index : index + 2] for index in range(max(0, len(chinese) - 1))}
    units.update(re.findall(r"[a-z0-9]+", normalized))
    return {unit for unit in units if unit}


def _bm25_tokens(text: str) -> list[str]:
    """Tokenize Chinese character bigrams and ASCII words, retaining term frequency."""
    normalized = re.sub(r"\s+", "", text.lower())
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", normalized))
    tokens = [chinese[index : index + 2] for index in range(max(0, len(chinese) - 1))]
    tokens.extend(re.findall(r"[a-z0-9]+", text.lower()))
    return tokens


def _lexical_overlap(query: str, document: Document) -> float:
    """Keep the existing relevance gate separate from unbounded BM25 scores."""
    query_units = _search_units(query)
    if not query_units:
        return 0.0
    document_units = _search_units(f"{document.metadata.get('title', '')}{document.page_content}")
    overlap = query_units & document_units
    return len(overlap) / len(query_units)


class BM25Index:
    """Cache corpus statistics and rank policy chunks with BM25."""

    def __init__(self, documents: list[Document]) -> None:
        self.documents = documents
        self.term_counts = [
            Counter(_bm25_tokens(f"{document.metadata.get('title', '')}{document.page_content}"))
            for document in documents
        ]
        self.document_frequency = Counter(token for counts in self.term_counts for token in counts)
        self.average_length = (
            sum(sum(counts.values()) for counts in self.term_counts) / len(documents)
            if documents
            else 0.0
        )

    def rank(self, query: str) -> list[tuple[Document, float]]:
        query_tokens = set(_bm25_tokens(query))
        document_count = len(self.documents)
        k1, b = 1.5, 0.75
        scored = []
        for document, counts in zip(self.documents, self.term_counts, strict=True):
            document_length = sum(counts.values())
            score = 0.0
            for token in query_tokens:
                frequency = counts[token]
                if not frequency:
                    continue
                document_frequency = self.document_frequency[token]
                idf = math.log1p(
                    (document_count - document_frequency + 0.5) / (document_frequency + 0.5)
                )
                length_ratio = document_length / self.average_length if self.average_length else 0.0
                score += idf * frequency * (k1 + 1) / (frequency + k1 * (1 - b + b * length_ratio))
            scored.append((document, score))
        return sorted(scored, key=lambda item: item[1], reverse=True)
