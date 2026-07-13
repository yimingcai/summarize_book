#!/usr/bin/env python3
"""读取本地 EPUB/TXT，并通过本机 Codex CLI 生成按章节中文总结。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from codex_cli import CodexCLI, CodexError
from epub_io import load_epub
from output_writer import write_output
from progress import ProgressStore, file_hash
from prompts import PROMPT_VERSION
from summarizer import BookSummarizer
from text_processing import load_txt


def parse_chapter_spec(spec: str | None, count: int) -> set[int]:
    if not spec:
        return set(range(1, count + 1))
    selected: set[int] = set()
    try:
        for raw in spec.split(","):
            part = raw.strip()
            if not part:
                continue
            if "-" in part:
                left, right = part.split("-", 1)
                start, end = int(left), int(right)
                if start > end:
                    raise ValueError
                selected.update(range(start, end + 1))
            else:
                selected.add(int(part))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("章节范围格式应类似 1-3,5,8-10") from exc
    invalid = sorted(i for i in selected if i < 1 or i > count)
    if invalid or not selected:
        raise argparse.ArgumentTypeError(f"章节序号超出 1—{count}：{invalid or spec}")
    return selected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="用本机已登录的 Codex CLI 按章节总结 EPUB 或 TXT（不使用 API）")
    parser.add_argument("input", type=Path, help="本地 .epub 或 .txt 文件")
    parser.add_argument("--format", choices=("epub", "txt"), default="epub", help="输出格式，默认 epub")
    parser.add_argument("--output", type=Path, help="自定义输出路径")
    parser.add_argument("--chapters", help="只处理部分章节，例如 1-3,7,10-12")
    parser.add_argument("--chunk-size", type=int, default=12000, help="长章节分块字符数，默认 12000")
    parser.add_argument("--fallback-size", type=int, default=12000, help="TXT 无可靠标题时逻辑块字符数")
    parser.add_argument("--min-content-chars", type=int, default=80, help="可靠总结所需的最少正文字符数")
    parser.add_argument("--model", help="可选 Codex 模型；默认使用本机 Codex 配置")
    parser.add_argument("--timeout", type=int, default=600, help="单次 Codex 调用超时秒数")
    parser.add_argument("--codex-command", default="codex", help=argparse.SUPPRESS)
    parser.add_argument("--progress", type=Path, help="自定义进度 JSON 路径")
    parser.add_argument("--clear-cache", action="store_true", help="运行前删除本书进度缓存")
    parser.add_argument("--list-chapters", action="store_true", help="只列出识别到的章节，不调用 Codex")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    input_path = args.input.expanduser()
    if not input_path.is_file():
        parser.error(f"输入文件不存在：{input_path}")
    suffix = input_path.suffix.lower()
    if suffix not in {".epub", ".txt"}:
        parser.error("输入只支持 .epub 和 .txt")
    if args.chunk_size < 100 or args.fallback_size < 100:
        parser.error("--chunk-size 和 --fallback-size 必须至少为 100")
    try:
        book = load_epub(input_path) if suffix == ".epub" else load_txt(input_path, args.fallback_size)
        selected = parse_chapter_spec(args.chapters, len(book.chapters))
    except (ValueError, OSError, argparse.ArgumentTypeError) as exc:
        parser.error(str(exc))
    print(f"已读取：《{book.title}》；作者：{'；'.join(book.authors) or '未提供'}；识别到 {len(book.chapters)} 章/部分")
    if args.list_chapters:
        for chapter in book.chapters:
            print(f"{chapter.index:>3}  {chapter.title}（{len(chapter.text)} 字符）")
        return 0
    progress_path = args.progress or input_path.with_name(f"{input_path.stem}_按章节总结.progress.json")
    if args.clear_cache and progress_path.exists():
        progress_path.unlink()
        print(f"已清除缓存：{progress_path}")
    critical_params = {
        "chunk_size": args.chunk_size,
        "fallback_size": args.fallback_size,
        "min_content_chars": args.min_content_chars,
        "model": args.model,
    }
    store = ProgressStore(progress_path, input_path, file_hash(input_path), PROMPT_VERSION, critical_params, book)
    runner = CodexCLI(args.codex_command, args.model, args.timeout, Path.cwd())
    summarizer = BookSummarizer(runner, store, args.chunk_size, args.min_content_chars)
    try:
        summaries = summarizer.run(book, selected)
    except (CodexError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        print(f"进度已保存到：{progress_path}；修复问题后重新运行即可继续。", file=sys.stderr)
        return 1
    output_path = args.output or input_path.with_name(f"{input_path.stem}_按章节总结.{args.format}")
    try:
        write_output(output_path, args.format, book.title, book.authors, summaries)
    except (OSError, ValueError) as exc:
        print(f"生成输出失败：{exc}", file=sys.stderr)
        return 1
    print(f"完成：{output_path}")
    print(f"进度缓存：{progress_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
