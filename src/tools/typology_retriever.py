"""
AML typology retriever — Chroma RAG over the typology corpus.

The typology library lives as markdown in `data/typologies/`. We split each
typology file into sections (description, indicators, red flags, references)
and index them in a single in-memory Chroma collection. Queries return the
most-relevant typology chunks so the agent can decide which typology a given
piece of evidence supports.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import chromadb

from ..config import TYPOLOGIES_DIR


_HEADING_SPLIT = re.compile(r"^(#{2,3} .+?)$", re.MULTILINE)


def _split(text: str) -> list[tuple[str, str]]:
    parts = _HEADING_SPLIT.split(text)
    out: list[tuple[str, str]] = []
    if parts and parts[0].strip():
        out.append(("preamble", parts[0].strip()))
    for i in range(1, len(parts), 2):
        heading = parts[i].lstrip("#").strip()
        body = parts[i + 1].strip() if i + 1 < len(parts) else ""
        out.append((heading, f"{heading}\n\n{body}"))
    return out


def _extract_typology_id(markdown: str) -> Optional[str]:
    """Pull the **Typology ID:** line out of the markdown front matter."""
    m = re.search(r"\*\*Typology ID:\*\*\s+([A-Z_]+)", markdown)
    return m.group(1) if m else None


@dataclass(frozen=True)
class TypologyMatch:
    typology_id: str
    chunk_id: str
    text: str
    similarity: float


class TypologyRetriever:
    """In-memory Chroma corpus over the typology library."""

    def __init__(self, typologies_dir: Path | None = None) -> None:
        self.dir = typologies_dir or TYPOLOGIES_DIR
        self._client = chromadb.EphemeralClient()
        self._collection = self._client.create_collection(
            name="aml_typologies",
            metadata={"hnsw:space": "cosine"},
        )
        self._typologies: dict[str, str] = {}
        self._seed()

    def _seed(self) -> None:
        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict] = []
        for path in sorted(self.dir.glob("*.md")):
            markdown = path.read_text(encoding="utf-8")
            typology_id = _extract_typology_id(markdown) or path.stem.upper()
            self._typologies[typology_id] = markdown
            for idx, (label, chunk) in enumerate(_split(markdown)):
                cid = f"{typology_id}::chunk-{idx:03d}"
                ids.append(cid)
                docs.append(chunk)
                metas.append({"typology_id": typology_id, "label": label})
        if ids:
            self._collection.add(ids=ids, documents=docs, metadatas=metas)

    def search(self, query: str, top_k: int = 5) -> list[TypologyMatch]:
        if not query.strip():
            return []
        result = self._collection.query(query_texts=[query], n_results=top_k)
        ids = (result.get("ids") or [[]])[0]
        dists = (result.get("distances") or [[]])[0]
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        out: list[TypologyMatch] = []
        for cid, dist, doc, meta in zip(ids, dists, docs, metas):
            similarity = max(0.0, 1.0 - dist)
            out.append(TypologyMatch(
                typology_id=meta.get("typology_id", "?"),
                chunk_id=cid,
                text=doc,
                similarity=round(similarity, 3),
            ))
        return out

    def get_full(self, typology_id: str) -> Optional[str]:
        """Return the full markdown of a typology by ID."""
        return self._typologies.get(typology_id)

    def list_typology_ids(self) -> list[str]:
        return sorted(self._typologies.keys())
