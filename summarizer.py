from __future__ import annotations

from book_types import Book, Chapter
from codex_cli import CodexCLI
from progress import ProgressStore, sha256_text
from prompts import chunk_prompt, merge_prompt, short_prompt
from text_processing import FAILURE_SUMMARY, split_text


class BookSummarizer:
    def __init__(self, runner: CodexCLI, store: ProgressStore, chunk_size: int = 12000, min_content_chars: int = 80):
        self.runner = runner
        self.store = store
        self.chunk_size = chunk_size
        self.min_content_chars = min_content_chars

    def summarize_chapter(self, chapter: Chapter) -> str:
        record = self.store.chapter(chapter.index)
        if record.get("status") == "completed" and record.get("final_summary"):
            print(f"[{chapter.index}] {chapter.title}：使用有效缓存")
            return record["final_summary"]
        if len(chapter.text.strip()) < self.min_content_chars:
            record.update(status="completed", final_summary=FAILURE_SUMMARY, error="正文为空或内容不足", chunks=[])
            self.store.save()
            print(f"[{chapter.index}] {chapter.title}：正文不足，已写入可靠性提示")
            return FAILURE_SUMMARY
        chunks = split_text(chapter.text, self.chunk_size)
        try:
            if len(chunks) == 1:
                print(f"[{chapter.index}] {chapter.title}：调用 Codex 总结")
                summary = self.runner.summarize(short_prompt(chapter.title, chunks[0]))
                record.update(status="completed", final_summary=summary, error=None, chunks=[])
                self.store.save()
                return summary
            self._prepare_chunks(record, chunks)
            summaries: list[str] = []
            for i, text in enumerate(chunks, 1):
                chunk_record = record["chunks"][i - 1]
                if chunk_record.get("status") == "completed" and chunk_record.get("summary"):
                    print(f"[{chapter.index}] {chapter.title}：分块 {i}/{len(chunks)} 使用缓存")
                else:
                    print(f"[{chapter.index}] {chapter.title}：调用 Codex 总结分块 {i}/{len(chunks)}")
                    try:
                        chunk_record["summary"] = self.runner.summarize(chunk_prompt(chapter.title, text, i, len(chunks)))
                        chunk_record.update(status="completed", error=None)
                    except Exception as exc:
                        chunk_record.update(status="error", error=str(exc))
                        record.update(status="error", error=str(exc), final_summary=None)
                        self.store.save()
                        raise
                    self.store.save()
                summaries.append(chunk_record["summary"])
            print(f"[{chapter.index}] {chapter.title}：调用 Codex 合并 {len(chunks)} 个分块摘要")
            final = self.runner.summarize(merge_prompt(chapter.title, summaries))
            record.update(status="completed", final_summary=final, error=None)
            self.store.save()
            return final
        except Exception as exc:
            record.update(status="error", error=str(exc), final_summary=None)
            self.store.save()
            raise

    def _prepare_chunks(self, record: dict, chunks: list[str]) -> None:
        old = record.get("chunks", [])
        reconciled = []
        for i, text in enumerate(chunks, 1):
            digest = sha256_text(text)
            prior = old[i - 1] if i <= len(old) else None
            if prior and prior.get("text_hash") == digest:
                reconciled.append(prior)
            else:
                reconciled.append({"index": i, "text_hash": digest, "status": "pending", "summary": None, "error": None})
        record["chunks"] = reconciled
        record.update(status="in_progress", final_summary=None, error=None)
        self.store.save()

    def run(self, book: Book, selected: set[int]) -> list[tuple[str, str]]:
        result = []
        for chapter in book.chapters:
            if chapter.index in selected:
                result.append((chapter.title, self.summarize_chapter(chapter)))
        return result
