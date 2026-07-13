from pathlib import Path

from epub_io import write_epub


def summary_title(original_title: str) -> str:
    return f"《{original_title}》按章节总结"


def write_txt(path: Path, original_title: str, authors: list[str], chapters: list[tuple[str, str]]) -> None:
    lines = [summary_title(original_title)]
    if authors:
        lines.append("作者：" + "；".join(authors))
    lines.append("")
    for title, summary in chapters:
        lines.extend([title, "", summary, "", ""])
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_output(path: Path, fmt: str, original_title: str, authors: list[str], chapters: list[tuple[str, str]]) -> None:
    if fmt == "txt":
        write_txt(path, original_title, authors, chapters)
    else:
        write_epub(path, summary_title(original_title), authors, chapters)
