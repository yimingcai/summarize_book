"""TXT 解码、章节识别和按自然段分块。"""

from __future__ import annotations

import re
import warnings

from book_types import Book, Chapter


FAILURE_SUMMARY = "本章内容未能成功提取或处理，无法可靠总结。"

_CN_NUM = "零〇一二两三四五六七八九十百千万0-9０-９"
_TITLE_PATTERNS = [
    re.compile(rf"^第\s*[{_CN_NUM}]+\s*(?:章|节|部分|部|卷)(?:\s*[：:、.．-]?\s*.{{0,40}})?$", re.I),
    re.compile(rf"^卷\s*[{_CN_NUM}]+(?:\s*[：:、.．-]?\s*.{{0,40}})?$", re.I),
    re.compile(r"^(?:chapter|part)\s+(?:[0-9]+|[ivxlcdm]+)(?:\s*[.:：、-]?\s*.{0,50})?$", re.I),
    re.compile(r"^(?:preface|introduction|prologue|epilogue|appendix)(?:\s+.{0,45})?$", re.I),
    re.compile(r"^(?:序言|前言|引言|导言|绪论|结语|结论|尾声|后记|跋|附录|致谢)(?:\s*[一二三四五六七八九十0-9]{0,3})?(?:\s*[：:、-]?\s*.{0,30})?$"),
]


def decode_txt(data: bytes) -> tuple[str, str]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    # 兼容少数没有 BOM 的 UTF-16 文件；NUL 字节在奇/偶位的集中分布是可靠信号。
    if len(data) >= 4 and len(data) % 2 == 0 and b"\x00" in data:
        even_nuls = data[0::2].count(0)
        odd_nuls = data[1::2].count(0)
        encoding = "utf-16-be" if even_nuls > odd_nuls else "utf-16-le"
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8", "gb18030", "gbk"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            pass
    raise ValueError("无法解码 TXT；支持 UTF-8、UTF-8-SIG、UTF-16、GB18030 和 GBK")


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u3000", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def is_chapter_title(line: str) -> bool:
    line = line.strip()
    if not line or len(line) > 70 or line[-1:] in "。！？!?；;":
        return False
    return any(pattern.fullmatch(line) for pattern in _TITLE_PATTERNS)


def _fallback_parts(text: str, target_size: int) -> list[tuple[str, str]]:
    chunks = split_text(text, target_size)
    return [(f"第 {i} 部分", chunk) for i, chunk in enumerate(chunks, 1)]


def detect_txt_chapters(text: str, fallback_size: int = 12000) -> tuple[list[Chapter], bool]:
    text = normalize_text(text)
    lines = text.split("\n")
    headings = [i for i, line in enumerate(lines) if is_chapter_title(line)]
    # 单个疑似标题的证据通常不够，除非它就是首行且后面有正文。
    reliable = len(headings) >= 2 or (len(headings) == 1 and headings[0] <= 2)
    pairs: list[tuple[str, str]] = []
    if reliable:
        first = headings[0]
        preamble = normalize_text("\n".join(lines[:first]))
        if len(preamble) >= 80:
            pairs.append(("正文前内容", preamble))
        for pos, start in enumerate(headings):
            end = headings[pos + 1] if pos + 1 < len(headings) else len(lines)
            body = normalize_text("\n".join(lines[start + 1 : end]))
            pairs.append((lines[start].strip(), body))
    else:
        warnings.warn("未能可靠识别 TXT 章节，已按自然段拆分为逻辑块，未丢弃文本。", UserWarning)
        pairs = _fallback_parts(text, fallback_size)
    return [Chapter(i, title, body) for i, (title, body) in enumerate(pairs, 1)], reliable


def load_txt(path, fallback_size: int = 12000) -> Book:
    text, _encoding = decode_txt(path.read_bytes())
    chapters, _ = detect_txt_chapters(text, fallback_size)
    return Book(path.stem, [], chapters)


def _split_oversized_paragraph(paragraph: str, max_chars: int) -> list[str]:
    sentences = re.split(r"(?<=[。！？!?；;])", paragraph)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        if not sentence:
            continue
        if len(current) + len(sentence) <= max_chars:
            current += sentence
        else:
            if current:
                pieces.append(current)
            while len(sentence) > max_chars:
                pieces.append(sentence[:max_chars])
                sentence = sentence[max_chars:]
            current = sentence
    if current:
        pieces.append(current)
    return pieces


def split_text(text: str, max_chars: int) -> list[str]:
    if max_chars < 100:
        raise ValueError("分块大小必须至少为 100 个字符")
    text = normalize_text(text)
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    units: list[str] = []
    for paragraph in paragraphs:
        units.extend(
            [paragraph] if len(paragraph) <= max_chars else _split_oversized_paragraph(paragraph, max_chars)
        )
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for unit in units:
        extra = len(unit) + (2 if current else 0)
        if current and size + extra > max_chars:
            chunks.append("\n\n".join(current))
            current, size = [], 0
        current.append(unit)
        size += len(unit) + (2 if len(current) > 1 else 0)
    if current:
        chunks.append("\n\n".join(current))
    return chunks
