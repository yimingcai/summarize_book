"""仅用标准库读取 EPUB，并生成、验证 EPUB 3。"""

from __future__ import annotations

import html
from html.parser import HTMLParser
import posixpath
from pathlib import Path
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile

from book_types import Book, Chapter
from text_processing import normalize_text


CONTAINER_PATH = "META-INF/container.xml"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class _TextExtractor(HTMLParser):
    BLOCKS = {"p", "div", "section", "article", "aside", "blockquote", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr"}
    SKIP = {"script", "style", "svg", "math", "nav"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.heading_depth = 0
        self.heading_parts: list[str] = []
        self.heading_done = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth += 1
        if not self.skip_depth and tag in self.BLOCKS:
            self.parts.append("\n")
        if not self.skip_depth and not self.heading_done and tag in {"h1", "h2", "h3"}:
            self.heading_depth += 1

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
            return
        if not self.skip_depth and tag in self.BLOCKS:
            self.parts.append("\n")
        if not self.skip_depth and tag in {"h1", "h2", "h3"} and self.heading_depth:
            self.heading_depth -= 1
            if self.heading_depth == 0:
                self.heading_done = True

    def handle_data(self, data):
        if self.skip_depth:
            return
        self.parts.append(data)
        if self.heading_depth:
            self.heading_parts.append(data)

    @property
    def text(self) -> str:
        return normalize_text("".join(self.parts))

    @property
    def heading(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.heading_parts)).strip()


def _parse_xhtml(data: bytes) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(data.decode("utf-8", errors="replace"))
    return parser.heading, parser.text


_ARABIC_CHAPTER = re.compile(r"^\s*0*([1-9]\d{0,2})(?:\s+|[、.．:：])")


def select_main_numbered_chapters(chapters: list[Chapter]) -> list[Chapter]:
    """可靠时仅保留从 1 连续编号的正文章节，否则保持原列表。

    许多商业 EPUB 把版权、赞誉、推荐序、分部页、附录等全部塞进 spine，
    而真正正文用 ``01 标题`` 到 ``77 标题`` 这样的连续编号标识。只有找到
    至少三个、从 1 开始且无缺号的序列时才启用筛选，避免误删无编号书籍。
    """
    numbered: dict[int, Chapter] = {}
    for chapter in chapters:
        match = _ARABIC_CHAPTER.match(chapter.title)
        if match:
            number = int(match.group(1))
            numbered.setdefault(number, chapter)
    if len(numbered) < 3 or 1 not in numbered:
        return chapters
    last = 1
    while last + 1 in numbered:
        last += 1
    # 若编号中间断裂，不把断点后的正文悄悄丢掉；此时视为识别不可靠。
    if last != max(numbered) or last < 3:
        return chapters
    return [Chapter(i, numbered[i].title, numbered[i].text) for i in range(1, last + 1)]


def _rootfile(zf: zipfile.ZipFile) -> str:
    try:
        root = ET.fromstring(zf.read(CONTAINER_PATH))
    except (KeyError, ET.ParseError) as exc:
        raise ValueError("EPUB 缺少有效的 META-INF/container.xml") from exc
    for elem in root.iter():
        if _local(elem.tag) == "rootfile" and elem.get("full-path"):
            return elem.get("full-path")
    raise ValueError("EPUB container.xml 未声明 OPF 文件")


def _metadata(root: ET.Element) -> tuple[str, list[str]]:
    title = "未知书名"
    authors: list[str] = []
    for elem in root.iter():
        name = _local(elem.tag)
        value = "".join(elem.itertext()).strip()
        if name == "title" and value and title == "未知书名":
            title = value
        elif name == "creator" and value:
            authors.append(value)
    return title, authors


def _toc_labels(zf: zipfile.ZipFile, root: ET.Element, opf_dir: str, manifest: dict[str, dict]) -> dict[str, str]:
    labels: dict[str, str] = {}
    candidates = [v for v in manifest.values() if v.get("media-type") == "application/x-dtbncx+xml" or "nav" in v.get("properties", "").split()]
    for item in candidates:
        path = posixpath.normpath(posixpath.join(opf_dir, item["href"]))
        try:
            doc = ET.fromstring(zf.read(path))
        except (KeyError, ET.ParseError):
            continue
        base = posixpath.dirname(path)
        if item.get("media-type") == "application/x-dtbncx+xml":
            for point in doc.iter():
                if _local(point.tag) != "navPoint":
                    continue
                label = next(("".join(x.itertext()).strip() for x in point.iter() if _local(x.tag) == "navLabel"), "")
                src = next((x.get("src", "") for x in point.iter() if _local(x.tag) == "content"), "")
                if label and src:
                    labels[posixpath.normpath(posixpath.join(base, src.split("#", 1)[0]))] = label
        else:
            for anchor in doc.iter():
                if _local(anchor.tag) == "a" and anchor.get("href"):
                    label = "".join(anchor.itertext()).strip()
                    href = anchor.get("href", "").split("#", 1)[0]
                    if label and href:
                        labels[posixpath.normpath(posixpath.join(base, href))] = label
    return labels


def load_epub(path: Path) -> Book:
    if not zipfile.is_zipfile(path):
        raise ValueError(f"不是有效的 EPUB/ZIP 文件：{path}")
    with zipfile.ZipFile(path) as zf:
        opf_path = _rootfile(zf)
        try:
            root = ET.fromstring(zf.read(opf_path))
        except (KeyError, ET.ParseError) as exc:
            raise ValueError("EPUB 的 OPF 文件缺失或损坏") from exc
        opf_dir = posixpath.dirname(opf_path)
        title, authors = _metadata(root)
        manifest: dict[str, dict] = {}
        for elem in root.iter():
            if _local(elem.tag) == "item" and elem.get("id") and elem.get("href"):
                manifest[elem.get("id")] = dict(elem.attrib)
        labels = _toc_labels(zf, root, opf_dir, manifest)
        spine_ids = [elem.get("idref") for elem in root.iter() if _local(elem.tag) == "itemref"]
        chapters: list[Chapter] = []
        for item_id in spine_ids:
            item = manifest.get(item_id or "")
            if not item or item.get("media-type") not in {"application/xhtml+xml", "text/html"}:
                continue
            properties = item.get("properties", "").split()
            href_lower = item["href"].lower()
            if "nav" in properties or any(word in posixpath.basename(href_lower) for word in ("titlepage", "cover", "copyright", "toc")):
                continue
            item_path = posixpath.normpath(posixpath.join(opf_dir, item["href"]))
            try:
                heading, text = _parse_xhtml(zf.read(item_path))
            except KeyError:
                heading, text = "", ""
            chapter_title = labels.get(item_path) or heading or f"第 {len(chapters) + 1} 章"
            # 标题一般也出现在正文开头；仅去掉完全相同的第一行，避免重复提交。
            lines = text.split("\n")
            if lines and re.sub(r"\s+", "", lines[0]) == re.sub(r"\s+", "", chapter_title):
                text = normalize_text("\n".join(lines[1:]))
            chapters.append(Chapter(len(chapters) + 1, chapter_title, text))
    if not chapters:
        raise ValueError("EPUB 的 spine 中没有可读取的正文页面")
    chapters = select_main_numbered_chapters(chapters)
    return Book(title, authors, chapters)


def _xhtml_page(title: str, paragraphs: list[str]) -> str:
    body = "\n".join(f"<p>{html.escape(p)}</p>" for p in paragraphs if p.strip())
    return f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN" lang="zh-CN">
<head><meta charset="utf-8"/><title>{html.escape(title)}</title><link rel="stylesheet" href="style.css"/></head>
<body><h1>{html.escape(title)}</h1>{body}</body></html>'''


def write_epub(path: Path, title: str, authors: list[str], chapters: list[tuple[str, str]]) -> None:
    book_id = f"urn:uuid:{uuid.uuid4()}"
    creator_xml = "".join(f"<dc:creator>{html.escape(a)}</dc:creator>" for a in authors)
    manifest_chapters = "\n".join(f'<item id="c{i}" href="chapter-{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(1, len(chapters) + 1))
    spine = "\n".join(f'<itemref idref="c{i}"/>' for i in range(1, len(chapters) + 1))
    nav_items = "\n".join(f'<li><a href="chapter-{i}.xhtml">{html.escape(t)}</a></li>' for i, (t, _) in enumerate(chapters, 1))
    opf = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bookid">{book_id}</dc:identifier><dc:title>{html.escape(title)}</dc:title>{creator_xml}<dc:language>zh-CN</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata>
<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="css" href="style.css" media-type="text/css"/>{manifest_chapters}</manifest>
<spine>{spine}</spine></package>'''
    nav = f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>目录</title></head><body><nav epub:type="toc" id="toc"><h1>目录</h1><ol>{nav_items}</ol></nav></body></html>'''
    container = '''<?xml version="1.0" encoding="utf-8"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''
    css = "body{font-family:serif;line-height:1.75;margin:5%;}h1{font-size:1.5em;margin:0 0 1.5em;}p{text-indent:2em;margin:.7em 0;}"
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr(CONTAINER_PATH, container, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/style.css", css, compress_type=zipfile.ZIP_DEFLATED)
        for i, (chapter_title, summary) in enumerate(chapters, 1):
            paras = [p.strip() for p in re.split(r"\n+", summary) if p.strip()]
            zf.writestr(f"EPUB/chapter-{i}.xhtml", _xhtml_page(chapter_title, paras), compress_type=zipfile.ZIP_DEFLATED)
    validate_epub(path, len(chapters))


def validate_epub(path: Path, expected_chapters: int) -> None:
    with zipfile.ZipFile(path) as zf:
        if zf.infolist()[0].filename != "mimetype" or zf.infolist()[0].compress_type != zipfile.ZIP_STORED:
            raise ValueError("EPUB 验证失败：mimetype 必须是首个且未压缩的文件")
        if zf.read("mimetype") != b"application/epub+zip":
            raise ValueError("EPUB 验证失败：mimetype 不正确")
        root = ET.fromstring(zf.read("EPUB/content.opf"))
        spine_count = sum(1 for e in root.iter() if _local(e.tag) == "itemref")
        nav = ET.fromstring(zf.read("EPUB/nav.xhtml"))
        toc_count = sum(1 for e in nav.iter() if _local(e.tag) == "a")
        pages = sum(1 for n in zf.namelist() if re.fullmatch(r"EPUB/chapter-\d+\.xhtml", n))
        if (pages, toc_count, spine_count) != (expected_chapters,) * 3:
            raise ValueError(f"EPUB 验证失败：页面/TOC/spine 数量为 {pages}/{toc_count}/{spine_count}，预期 {expected_chapters}")
