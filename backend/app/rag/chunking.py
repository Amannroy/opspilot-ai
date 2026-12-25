"""Split runbooks into small, citable chunks.

Strategy: one chunk per markdown "## " section (Symptoms, Common causes, ...), which
keeps each chunk about one topic. A section longer than MAX_CHUNK_CHARS is split on
blank lines / list items. Every chunk text starts with the runbook ID, title and
section name, so the embedding knows what the text is about even when the section is
short ("Restart the job." means little on its own).

Chunk IDs are stable and human-readable: "RB-001#2" = runbook RB-001, chunk 2. The
Knowledge Agent cites these IDs, and the content hash lets re-ingestion skip chunks
that did not change.
"""

import hashlib
from dataclasses import dataclass

from app.fixtures import Runbook

MAX_CHUNK_CHARS = 1000


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # "RB-001#2"
    runbook_id: str
    title: str
    section: str
    text: str  # what is embedded and shown to the LLM
    source_file: str
    content_hash: str


def _sections(body: str) -> list[tuple[str, str]]:
    """Return (section heading, section text) pairs. Skips the H1 title and the note line."""
    sections: list[tuple[str, list[str]]] = [("Overview", [])]
    for line in body.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif line.startswith("# ") or line.startswith("> "):
            continue  # title is repeated in every chunk; the fictional-data note is stored as metadata
        else:
            sections[-1][1].append(line)
    return [(name, "\n".join(lines).strip()) for name, lines in sections if "\n".join(lines).strip()]


def _split_long(text: str) -> list[str]:
    """Split on blank lines or list items, packing pieces up to MAX_CHUNK_CHARS."""
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    pieces: list[str] = []
    current = ""
    for line in text.splitlines():
        starts_item = line.lstrip().startswith(("- ", "* ")) or line[:3].rstrip(".").isdigit() or not line.strip()
        if current and starts_item and len(current) + len(line) + 1 > MAX_CHUNK_CHARS:
            pieces.append(current.strip())
            current = ""
        current += line + "\n"
        while len(current) > MAX_CHUNK_CHARS:  # a single huge line: hard split
            pieces.append(current[:MAX_CHUNK_CHARS].strip())
            current = current[MAX_CHUNK_CHARS:]
    if current.strip():
        pieces.append(current.strip())
    return pieces


def chunk_runbook(runbook: Runbook) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section, text in _sections(runbook.content):
        for piece in _split_long(text):
            full = f"{runbook.id} {runbook.title} - {section}\n{piece}"
            chunks.append(
                Chunk(
                    chunk_id=f"{runbook.id}#{len(chunks) + 1}",
                    runbook_id=runbook.id,
                    title=runbook.title,
                    section=section,
                    text=full,
                    source_file=runbook.source_file,
                    content_hash=hashlib.sha256(full.encode("utf-8")).hexdigest(),
                )
            )
    return chunks
