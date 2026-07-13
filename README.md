# Codex Chapter Summarizer / Codex 书籍按章节总结器

[中文](#中文说明) · [English](#english)

一个仅依赖 Python 标准库、通过本机已登录的 Codex CLI 总结本地 EPUB/TXT 书籍的命令行工具。它读取真实正文、自动识别章节、逐章生成中文总结，并支持长章节分块、断点续传以及 EPUB 3/TXT 输出。

A standard-library-only Python CLI that reads local EPUB/TXT books and uses your locally authenticated Codex CLI to produce chapter-by-chapter summaries in Chinese. It supports chapter detection, long-chapter chunking, resumable progress, and EPUB 3/TXT output.

> 本项目不包含书籍文件。请只处理你有权使用的内容。书籍正文会发送给你本机 Codex CLI 当前登录账户所使用的服务。
>
> This repository does not include book files. Only process content you are authorized to use. Book text is sent through the service used by your locally authenticated Codex CLI session.

## 中文说明

### 核心特性

- 支持本地 EPUB 和 TXT 输入，默认输出标准 EPUB 3，也可输出 UTF-8 TXT。
- 从文件中提取实际正文；提示词严格禁止依据网络资料、模型记忆、作者、书名或其他章节补充内容。
- EPUB 按 manifest、spine 和目录顺序读取；若可靠识别到从 `01` 开始的连续编号正文序列，则自动排除赞誉、推荐序、分部页、小结、附录和参考文献等非正文章节。
- TXT 支持 UTF-8、UTF-8-SIG、UTF-16、GB18030 和 GBK，并识别“第一章”“第1章”“卷一”“Chapter 1”“Part I”“前言”“后记”等独占一行的标题。
- 无法可靠识别 TXT 章节时，按自然段组成较大的逻辑块，不丢弃文本，并在终端给出警告。
- 每章单独处理。长章节先按自然段分块，逐块生成中间摘要，再按顺序合并，尽量避免截断句子或遗漏结尾。
- 每完成一个分块或章节即原子保存 JSON 进度；中断后可继续，不重复消耗已完成部分的 Codex Usage。
- 缓存根据输入文件、章节正文、提示词版本和关键参数的哈希自动失效。切换 EPUB/TXT 输出不会重新总结。
- EPUB 3 输出包含元数据、可跳转目录、正确 spine 和独立章节页面；写入后会重新打开验证。
- 运行和测试只使用 Python 标准库，不依赖 OpenAI Python SDK 或其他第三方 Python 包。

### 数据与安全边界

本程序通过 `subprocess` 调用本机 Codex CLI 的非交互模式，当前已验证的方式是 `codex exec --ephemeral ... -o FILE -`。它：

- 不调用 OpenAI API 或任何 HTTP API；
- 不读取、不索取 API key；
- 不使用 OpenAI Python SDK；
- 不启用网络搜索，也不根据书名查找外部摘要；
- 在 Codex CLI 缺失、未登录或无法非交互运行时明确报错，不回退到 API。

Codex CLI 本身仍需连接其服务完成模型推理，正文会通过你当前登录的 Codex 账户处理，并消耗相应 Codex Usage。

### 环境要求

- Python 3.10 或更高版本；
- 已安装且已登录的 Codex CLI；
- 你有权处理的 EPUB 或 TXT 文件。

项目没有第三方 Python 依赖：

```bash
python3 --version
python3 -m pip install -r requirements.txt
```

检查 Codex CLI 的实际版本、非交互能力和登录状态：

```bash
codex --version
codex --help
codex exec --help
codex login status
```

如果尚未登录：

```bash
codex login
```

某些系统使用 `python` 而不是 `python3`，请按本机环境替换命令。

### 快速开始

EPUB 和 TXT 输入默认都输出 EPUB：

```bash
python3 summarize_book.py book.epub
python3 summarize_book.py book.txt
```

默认文件名：

```text
book_按章节总结.epub
book_按章节总结.progress.json
```

输出 TXT：

```bash
python3 summarize_book.py book.epub --format txt
```

先查看识别到的章节，再只处理指定范围：

```bash
python3 summarize_book.py book.epub --list-chapters
python3 summarize_book.py book.epub --chapters 28-77
python3 summarize_book.py book.epub --chapters 1-3,7,10-12
```

自定义输出路径和长章节分块大小：

```bash
python3 summarize_book.py book.epub --output summaries.epub --chunk-size 10000
```

其他选项：

```text
--model MODEL                 使用指定 Codex 模型；默认沿用本机配置
--timeout SECONDS             单次 Codex 调用超时
--min-content-chars N         可可靠总结所需的最少正文字符数
--fallback-size N             TXT 无标题时的逻辑块大小
--progress PATH               自定义进度文件路径
--clear-cache                 清除缓存后重新处理
```

运行 `python3 summarize_book.py --help` 可查看完整说明。

### 断点续传与缓存

进度文件保存输入文件哈希、提示词版本、关键参数，以及每章的序号、标题、正文哈希、分块状态、中间摘要、最终摘要和错误信息。任务中断后，原样重跑命令即可从未完成处继续：

```bash
python3 summarize_book.py book.epub --chapters 28-77
```

输入文件、章节正文、提示词版本、模型、分块大小、TXT 回退块大小或最少正文字数发生变化时，缓存会自动失效。仅切换输出格式不会失效。

手动清除缓存：

```bash
python3 summarize_book.py book.epub --clear-cache
```

也可以删除对应的 `*.progress.json` 文件。

### 输出格式

EPUB 输出符合 EPUB 3 基本结构，包含：

- 总结书名和原书作者元数据；
- 可跳转目录；
- 与章节顺序一致的 spine；
- 每章一个 XHTML 页面；
- 无外部字体、网络资源或 JavaScript 的简单 CSS。

TXT 输出使用 UTF-8，依次写入书名、作者、章节标题和最终总结。

### 测试

自动测试使用假的总结器，不会调用真实 Codex，也不会消耗 Codex Usage：

```bash
python3 -m unittest discover -s tests -v
```

测试覆盖 TXT 编码与章节识别、无标题回退、正文章节筛选、长文本分块、分块级断点恢复、缓存复用、TXT 输出，以及 EPUB 3 的 TOC、spine、章节页面和重新打开验证。

### 项目结构

```text
summarize_book.py   命令行入口
epub_io.py          EPUB 读取、生成和验证
text_processing.py TXT 解码、章节识别和文本分块
codex_cli.py        本机 Codex CLI 非交互调用
summarizer.py       逐章/逐块总结流程
progress.py         JSON 进度与缓存失效
output_writer.py    EPUB/TXT 输出入口
prompts.py          集中的提示词模板和版本
book_types.py       Book/Chapter 数据结构
tests/              不消耗 Codex Usage 的单元测试
```

### 公开发布提示

`test_books/`、进度文件和 Python 缓存已被 `.gitignore` 排除。公开仓库前请确认没有误提交受版权保护的书籍或生成内容，并根据需要选择合适的开源许可证。

---

## English

### Features

- Reads local EPUB and TXT files. The default output is a standards-compatible EPUB 3 file; UTF-8 TXT is also available.
- Extracts the actual book text. Every Codex prompt explicitly forbids using web sources, model memory, author information, title-based guesses, other chapters, or facts absent from the supplied text.
- Reads EPUB content in manifest/spine/TOC order. When it reliably finds a gapless numbered sequence beginning with `01`, it keeps only that main chapter sequence and excludes praise, forewords, part dividers, part summaries, appendices, and references.
- Supports UTF-8, UTF-8-SIG, UTF-16, GB18030, and GBK TXT files, with conservative recognition of standalone headings such as `Chapter 1`, `Part I`, `Preface`, `Introduction`, `第一章`, and `后记`.
- Falls back to larger paragraph-based logical sections when TXT headings cannot be detected reliably, without dropping text.
- Processes one chapter at a time. Long chapters are split on paragraph boundaries, summarized chunk by chunk, and then merged in order.
- Atomically saves JSON progress after every completed chunk or chapter, so interrupted runs can resume without repeating valid work.
- Invalidates cache entries when the input, chapter text, prompt version, model, or critical parameters change. Switching output formats reuses completed summaries.
- Writes EPUB 3 metadata, a navigable TOC, a correct spine, and one page per chapter, then reopens the file to verify its structure.
- Uses only the Python standard library at runtime and in tests.

### Data and security boundaries

The program launches the locally installed Codex CLI through `subprocess`, using its non-interactive `codex exec` workflow. It does not:

- call the OpenAI API or another HTTP API directly;
- request or read an API key;
- use the OpenAI Python SDK;
- enable web search or look up summaries by book title;
- fall back to an API when Codex CLI is missing, logged out, or unavailable.

Codex CLI itself still connects to its service for model inference. Supplied chapter text is processed through your currently authenticated Codex account and consumes the associated Codex Usage.

### Requirements

- Python 3.10+;
- an installed and authenticated Codex CLI;
- an EPUB or TXT file you are authorized to process.

There are no third-party Python dependencies:

```bash
python3 --version
python3 -m pip install -r requirements.txt
```

Verify the locally available Codex commands and authentication:

```bash
codex --version
codex --help
codex exec --help
codex login status
```

Log in if needed:

```bash
codex login
```

Use `python` instead of `python3` if that is the command provided by your system.

### Quick start

Both input types produce EPUB by default:

```bash
python3 summarize_book.py book.epub
python3 summarize_book.py book.txt
```

Default output and progress files:

```text
book_按章节总结.epub
book_按章节总结.progress.json
```

Write UTF-8 TXT instead:

```bash
python3 summarize_book.py book.epub --format txt
```

Inspect detected chapters and process only a range:

```bash
python3 summarize_book.py book.epub --list-chapters
python3 summarize_book.py book.epub --chapters 28-77
python3 summarize_book.py book.epub --chapters 1-3,7,10-12
```

Customize output and chunk size:

```bash
python3 summarize_book.py book.epub --output summaries.epub --chunk-size 10000
```

Additional options:

```text
--model MODEL                 use a specific Codex model; default: local configuration
--timeout SECONDS             timeout for each Codex invocation
--min-content-chars N         minimum chapter text required for a reliable summary
--fallback-size N             logical section size when TXT headings are unavailable
--progress PATH               custom JSON progress path
--clear-cache                 clear cached progress before processing
```

Run `python3 summarize_book.py --help` for the complete CLI reference.

### Resume and cache behavior

The progress file records the input hash, prompt version, critical parameters, and each chapter's index, title, body hash, chunk states, intermediate summaries, final summary, and error. Rerun the same command after an interruption:

```bash
python3 summarize_book.py book.epub --chapters 28-77
```

Valid completed chunks and chapters are reused. Cache entries are invalidated when the source file, extracted chapter body, prompt version, model, chunk size, TXT fallback size, or minimum-content threshold changes. Changing only the output format does not invalidate summaries.

Clear the cache with:

```bash
python3 summarize_book.py book.epub --clear-cache
```

You may also delete the matching `*.progress.json` file.

### Output formats

EPUB output includes:

- summary title and original author metadata;
- a navigable table of contents;
- a spine matching chapter order;
- one XHTML page per chapter;
- simple CSS with no external fonts, network resources, or JavaScript.

TXT output is UTF-8 and contains the title, authors, chapter headings, and final summaries.

### Tests

Tests use a fake summarizer, never invoke Codex, and consume no Codex Usage:

```bash
python3 -m unittest discover -s tests -v
```

Coverage includes TXT encodings and heading detection, fallback splitting, main-chapter filtering, long-text chunking, chunk-level resume behavior, cache reuse, TXT output, and EPUB 3 TOC/spine/page verification.

### Project layout

```text
summarize_book.py   CLI entry point
epub_io.py          EPUB reading, writing, and validation
text_processing.py TXT decoding, chapter detection, and chunking
codex_cli.py        local non-interactive Codex CLI integration
summarizer.py       chapter/chunk summarization workflow
progress.py         JSON progress and cache invalidation
output_writer.py    EPUB/TXT output dispatch
prompts.py          centralized prompt templates and version
book_types.py       Book/Chapter data types
tests/              unit tests that consume no Codex Usage
```

### Before publishing

The `.gitignore` excludes `test_books/`, progress files, and Python caches. Before publishing, verify that no copyrighted books or generated content are staged, and choose an open-source license appropriate for your intended distribution.
