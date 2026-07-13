import json
from pathlib import Path
import tempfile
import unittest
import warnings

from book_types import Book, Chapter
from epub_io import load_epub, select_main_numbered_chapters, validate_epub, write_epub
from output_writer import write_txt
from progress import ProgressStore, file_hash
from prompts import SOURCE_ONLY_RULE, chunk_prompt, merge_prompt, short_prompt
from summarizer import BookSummarizer
from text_processing import decode_txt, detect_txt_chapters, normalize_text, split_text


class FakeRunner:
    def __init__(self):
        self.calls = 0

    def summarize(self, prompt):
        self.calls += 1
        return "这是严格依据所给正文生成的测试总结。"


class FailOnMergeRunner(FakeRunner):
    def summarize(self, prompt):
        self.calls += 1
        if "分块摘要开始" in prompt:
            raise RuntimeError("模拟合并中断")
        return f"分块摘要{self.calls}。"


class TxtChapterTests(unittest.TestCase):
    def test_supported_txt_encodings(self):
        sample = "第一章\n中文正文"
        cases = [
            (sample.encode("utf-8"), "utf-8"),
            (sample.encode("utf-8-sig"), "utf-8-sig"),
            (sample.encode("utf-16"), "utf-16"),
            (sample.encode("utf-16-le"), "utf-16-le"),
            (sample.encode("gb18030"), "gb18030"),
            (sample.encode("gbk"), "gb18030"),
        ]
        for raw, expected in cases:
            decoded, encoding = decode_txt(raw)
            self.assertEqual(decoded, sample)
            self.assertEqual(encoding, expected)

    def test_chinese_and_english_headings(self):
        text = "第一章 开始\n" + "甲" * 100 + "\n\nChapter 2: Next\n" + "乙" * 120 + "\n\n后记\n" + "丙" * 90
        chapters, reliable = detect_txt_chapters(text)
        self.assertTrue(reliable)
        self.assertEqual([c.title for c in chapters], ["第一章 开始", "Chapter 2: Next", "后记"])
        self.assertIn("乙", chapters[1].text)

    def test_unreliable_falls_back_without_losing_text(self):
        text = "普通开头。\n\n" + "正文内容。" * 100
        with warnings.catch_warnings(record=True) as caught:
            chapters, reliable = detect_txt_chapters(text, fallback_size=200)
        self.assertFalse(reliable)
        self.assertTrue(caught)
        joined = "".join(c.text.replace("\n", "") for c in chapters)
        self.assertEqual(joined, normalize_text(text).replace("\n", ""))


class ChunkTests(unittest.TestCase):
    def test_long_text_chunking_preserves_tail(self):
        paragraphs = [f"第{i}段。" + chr(0x4E00 + i) * 180 for i in range(12)]
        source = "\n\n".join(paragraphs)
        chunks = split_text(source, 420)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 420 for c in chunks))
        self.assertTrue(chunks[-1].endswith(paragraphs[-1][-20:]))
        self.assertEqual(
            "".join(chunks).replace("\n", ""), normalize_text(source).replace("\n", "")
        )

    def test_every_codex_prompt_contains_source_only_rule(self):
        prompts = [
            short_prompt("标题", "正文"),
            chunk_prompt("标题", "正文", 1, 2),
            merge_prompt("标题", ["摘要一", "摘要二"]),
        ]
        self.assertTrue(all(SOURCE_ONLY_RULE in prompt for prompt in prompts))


class ProgressTests(unittest.TestCase):
    def test_completed_chapter_is_reused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "book.txt"
            source.write_text("正文", encoding="utf-8")
            book = Book("测试书", ["作者"], [Chapter(1, "第一章", "正文内容。" * 50)])
            progress = root / "book_按章节总结.progress.json"
            params = {"chunk_size": 1000, "fallback_size": 1000, "min_content_chars": 10, "model": None}
            runner = FakeRunner()
            store1 = ProgressStore(progress, source, file_hash(source), "test-v1", params, book)
            first = BookSummarizer(runner, store1, 1000, 10).run(book, {1})
            self.assertEqual(runner.calls, 1)
            store2 = ProgressStore(progress, source, file_hash(source), "test-v1", params, book)
            second = BookSummarizer(runner, store2, 1000, 10).run(book, {1})
            self.assertEqual(runner.calls, 1)
            self.assertEqual(first, second)
            data = json.loads(progress.read_text(encoding="utf-8"))
            self.assertEqual(data["chapters"][0]["status"], "completed")
            self.assertIn("body_hash", data["chapters"][0])

    def test_resume_after_chunks_before_failed_merge(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "book.txt"
            source.write_text("正文", encoding="utf-8")
            body = "\n\n".join("段落内容。" * 30 for _ in range(3))
            book = Book("测试书", [], [Chapter(1, "第一章", body)])
            progress = root / "progress.json"
            params = {"chunk_size": 200, "fallback_size": 1000, "min_content_chars": 10, "model": None}
            first_runner = FailOnMergeRunner()
            store1 = ProgressStore(progress, source, file_hash(source), "test-v1", params, book)
            with self.assertRaises(RuntimeError):
                BookSummarizer(first_runner, store1, 200, 10).run(book, {1})
            saved = json.loads(progress.read_text(encoding="utf-8"))["chapters"][0]
            self.assertTrue(all(c["status"] == "completed" for c in saved["chunks"]))
            chunk_count = len(saved["chunks"])
            self.assertEqual(first_runner.calls, chunk_count + 1)

            second_runner = FakeRunner()
            store2 = ProgressStore(progress, source, file_hash(source), "test-v1", params, book)
            BookSummarizer(second_runner, store2, 200, 10).run(book, {1})
            self.assertEqual(second_runner.calls, 1, "恢复时应只重试合并，不应重做已完成分块")


class OutputTests(unittest.TestCase):
    def test_epub_main_numbered_chapter_filter(self):
        source = [Chapter(1, "赞誉", "非正文")]
        source.extend(Chapter(i + 1, f"{i:02d} 正文标题{i}", f"正文{i}") for i in range(1, 6))
        source.extend([Chapter(7, "第五部分小结", "小结"), Chapter(8, "附录一", "附录")])
        selected = select_main_numbered_chapters(source)
        self.assertEqual(len(selected), 5)
        self.assertEqual([c.index for c in selected], [1, 2, 3, 4, 5])
        self.assertEqual(selected[0].title, "01 正文标题1")
        self.assertEqual(selected[-1].title, "05 正文标题5")

    def test_txt_output_is_utf8_and_structured(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "out.txt"
            write_txt(path, "原书", ["甲", "乙"], [("第一章", "总结一。"), ("第二章", "总结二。")])
            raw = path.read_bytes()
            text = raw.decode("utf-8")
            self.assertTrue(text.startswith("《原书》按章节总结\n作者：甲；乙"))
            self.assertIn("第一章\n\n总结一。\n\n\n第二章", text)

    def test_epub3_output_toc_spine_and_reopen(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "out.epub"
            chapters = [("第一章", "第一段总结。\n第二段总结。"), ("第二章", "另一章总结。")]
            write_epub(path, "《原书》按章节总结", ["作者"], chapters)
            validate_epub(path, 2)
            reopened = load_epub(path)
            self.assertEqual(reopened.title, "《原书》按章节总结")
            self.assertEqual(len(reopened.chapters), 2)
            self.assertIn("第一段总结", reopened.chapters[0].text)


if __name__ == "__main__":
    unittest.main()
