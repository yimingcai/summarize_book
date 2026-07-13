"""集中管理所有发送给 Codex CLI 的提示词。"""

PROMPT_VERSION = "2026-07-12-v1"

SOURCE_ONLY_RULE = (
    "你只能根据下面提供的章节原文总结，不得使用网络资料、模型记忆、背景知识、"
    "作者信息、书名推测、其他章节内容或任何未出现在原文中的信息。原文没有提到的内容"
    "不得补充，无法确认的细节请省略。"
)

STYLE_RULE = (
    "请让没有刚读过原文的人也能理解，保留核心观点、关键论证、重要例子和结论，删除重复、"
    "铺垫、修辞和次要细节。使用清晰自然的中文和少量连贯段落，不要频繁换行，不要写成"
    "关键词列表，不要使用 Markdown 标题、表格或代码块，不要加入个人评价、现实意义或原文"
    "之外的背景知识。普通章节约 300—700 个中文字符；短章节可以更短；信息密集章节最多约"
    "1500 个中文字符；不要机械凑字数。只输出总结正文。"
)

SHORT_CHAPTER_PROMPT = """{source_rule}

{style_rule}

章节标题（仅用于标识，不可据此补充内容）：{title}

章节原文开始：
<chapter_source>
{text}
</chapter_source>
章节原文结束。"""

LONG_CHUNK_PROMPT = """{source_rule}

下面只是章节“{title}”的第 {chunk_index}/{chunk_count} 部分。只总结当前提供的这一部分，
不得猜测、补写或引用该章其他部分。提炼本部分的核心观点、关键论证、重要例子和结论，
保持原有逻辑顺序，删除重复和次要细节。使用清晰自然的中文连贯表述，不使用 Markdown
标题、表格、代码块或关键词列表。只输出本部分的中间摘要。

当前部分原文开始：
<chunk_source>
{text}
</chunk_source>
当前部分原文结束。"""

MERGE_CHUNKS_PROMPT = """{source_rule}

本次合并没有再次提供章节原文，只提供由该章原文产生的分块摘要。因此你只能使用下面按顺序
提供的分块摘要进行合并，不得添加任何未出现在分块摘要中的新事实、例子、论点或结论。

请将同一章节“{title}”的分块摘要合并为最终中文总结：保持原文推进的逻辑顺序，删除重复，
保留核心观点、关键论证、重要例子和结论。让没有读过原文的人也能理解。使用少量连贯段落，
不写关键词列表，不使用 Markdown 标题、表格或代码块，不加入个人评价或现实意义。普通章节
约 300—700 个中文字符，信息密集时最多约 1500 个中文字符，不机械凑字数。只输出最终总结正文。

分块摘要开始：
<chunk_summaries>
{summaries}
</chunk_summaries>
分块摘要结束。"""


def short_prompt(title: str, text: str) -> str:
    return SHORT_CHAPTER_PROMPT.format(
        source_rule=SOURCE_ONLY_RULE, style_rule=STYLE_RULE, title=title, text=text
    )


def chunk_prompt(title: str, text: str, chunk_index: int, chunk_count: int) -> str:
    return LONG_CHUNK_PROMPT.format(
        source_rule=SOURCE_ONLY_RULE,
        title=title,
        text=text,
        chunk_index=chunk_index,
        chunk_count=chunk_count,
    )


def merge_prompt(title: str, summaries: list[str]) -> str:
    numbered = "\n\n".join(f"【第 {i} 部分摘要】\n{s}" for i, s in enumerate(summaries, 1))
    return MERGE_CHUNKS_PROMPT.format(source_rule=SOURCE_ONLY_RULE, title=title, summaries=numbered)
