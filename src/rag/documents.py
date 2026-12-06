"""Policy document loading and chunking."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from langchain_core.documents import Document

POLICY_PATH = Path("data/policies/customer_service_policy.md")

# 保存单个政策章节的 title、content、source
@dataclass(frozen=True)
class PolicySection:
    """One ``##`` section parsed from the policy Markdown file."""

    title: str
    content: str
    source: str


def load_policy_sections(path: Path = POLICY_PATH) -> list[PolicySection]:
    """Parse a Markdown policy file into independently retrievable sections."""
    content = path.read_text(encoding="utf-8")
    sections: list[PolicySection] = []
    title = ""
    lines: list[str] = []
    for line in content.splitlines():
        if line.startswith("## "):
            if title:
                sections.append(
                    PolicySection(
                        title=title,
                        content="\n".join(lines).strip(),
                        source=path.as_posix(),
                    )
                )
            title = line.removeprefix("## ").strip()
            lines = []
        elif title:
            lines.append(line)
    if title:
        sections.append(
            PolicySection(
                title=title,
                content="\n".join(lines).strip(),
                source=path.as_posix(),
            )
        )
    return sections


def split_section(
    section: PolicySection,
    chunk_size: int = 220,
    overlap: int = 40,
) -> list[Document]:
    """Split one section into overlapping character windows with metadata."""
    if chunk_size <= overlap:
        raise ValueError("chunk_size must be greater than overlap")

    text = section.content.strip()
    documents: list[Document] = []
    start = 0
    chunk_index = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            sentence_end = max(
                text.rfind(mark, start + chunk_size // 2, end)
                for mark in ("。", "！", "？", "；", "\n")
            )
            if sentence_end > start:
                end = sentence_end + 1

        chunk_text = text[start:end].strip()
        chunk_id = hashlib.sha1(
            f"{section.source}:{section.title}:{chunk_index}:{chunk_text}".encode()
        ).hexdigest()[:16]
        documents.append(
            Document(
                page_content=chunk_text,
                metadata={
                    "chunk_id": chunk_id,
                    "title": section.title,
                    "source": section.source,
                    "chunk_index": chunk_index,
                },
            )
        )
        if end == len(text):
            break
        start = end - overlap
        chunk_index += 1
    return documents


def load_policy_chunks(path: Path = POLICY_PATH) -> list[Document]:
    """Load every policy section and apply the chunking strategy."""
    return [
        document for section in load_policy_sections(path) for document in split_section(section)
    ]


