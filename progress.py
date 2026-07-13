"""可原子写入、按哈希失效的 JSON 进度缓存。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from book_types import Book, Chapter


SCHEMA_VERSION = 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class ProgressStore:
    def __init__(self, path: Path, input_path: Path, input_hash: str, prompt_version: str, params: dict[str, Any], book: Book):
        self.path = path
        identity = {
            "schema_version": SCHEMA_VERSION,
            "input_path": str(input_path.resolve()),
            "input_hash": input_hash,
            "prompt_version": prompt_version,
            "critical_params": params,
        }
        loaded = self._load()
        valid = loaded and all(loaded.get(k) == v for k, v in identity.items() if k != "input_path")
        if valid:
            self.data = loaded
            self.data["input_path"] = identity["input_path"]
            self.data["book"] = {"title": book.title, "authors": book.authors}
        else:
            self.data = {**identity, "book": {"title": book.title, "authors": book.authors}, "chapters": []}
        self._reconcile(book.chapters)
        self.save()

    def _load(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None

    def _reconcile(self, chapters: list[Chapter]) -> None:
        existing = {c.get("index"): c for c in self.data.get("chapters", []) if isinstance(c, dict)}
        result = []
        for chapter in chapters:
            body_hash = sha256_text(chapter.text)
            record = existing.get(chapter.index)
            if not record or record.get("title") != chapter.title or record.get("body_hash") != body_hash:
                record = {
                    "index": chapter.index,
                    "title": chapter.title,
                    "body_hash": body_hash,
                    "status": "pending",
                    "chunks": [],
                    "final_summary": None,
                    "error": None,
                    "prompt_version": self.data["prompt_version"],
                }
            result.append(record)
        self.data["chapters"] = result

    def chapter(self, index: int) -> dict:
        return self.data["chapters"][index - 1]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + ".tmp")
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)
